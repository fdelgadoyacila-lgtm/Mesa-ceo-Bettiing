"""Lee resultados públicos de ESPN (JSON, sin clave) para completar selecciones.

No apuesta ni envía órdenes. Si el equipo no está, el mercado no se reconoce
o la red falla, devuelve None y la mesa sigue con SIN DATOS SUFICIENTES.
"""

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from config import MIN_PARTIDOS_MUESTRA, TIMEOUT_ESPN, TIEMPO_MAX_ESPN, ULTIMOS_PARTIDOS
from utilidades import deporte_canonico, normalizar

# La mesa usa los tramos de ULTIMOS_PARTIDOS; el mayor es 15.
TOPE_RESULTADOS = max(ULTIMOS_PARTIDOS) if ULTIMOS_PARTIDOS else 15
# La pausa entre llamadas se quitó: las ligas y las selecciones van en paralelo
# y el tope de toda la carga es TIEMPO_MAX_ESPN (menos de 20 s).
PAUSA_SEGUNDOS = 0
TIMEOUT_SEGUNDOS = TIMEOUT_ESPN
_AGENTE = "Mozilla/5.0 (compatible; MesaCEOBetting/1.0; simulacion)"
_BASE = "https://site.api.espn.com/apis/site/v2/sports"

# Orden de preferencia: ligas domésticas antes que las copas UEFA.
LIGAS_FUTBOL = (
    "eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "ned.1", "por.1",
    "tur.1", "den.1", "gre.1", "uefa.champions", "uefa.europa", "uefa.europa.conf",
)
LIGAS_BALONCESTO = ("nba", "mens-college-basketball")
LIGAS_TENIS = ("atp", "wta")
MESES_TENIS = 12
_BUSCADOR = "https://site.api.espn.com/apis/common/v3/search"

# Palabras de club que no distinguen al equipo ("FC Porto" y "Porto").
_PALABRAS_CLUB = {
    "afc", "fc", "cf", "sc", "ac", "as", "sl", "cd", "rcd", "rc", "ud",
    "fk", "sk", "sv", "bsc", "vfb", "tsg",
}

_cache_equipos = {}
_cache_lock = threading.Lock()
_limite_monotonic = None


def completar_desde_espn(selecciones, datos, presupuesto=None):
    """Rellena `datos` solo en las selecciones que todavía no tienen ficha.

    Las selecciones se consultan a la vez. Si el plazo se acaba, el resto
    sigue sin ficha.
    """
    if not isinstance(selecciones, list) or not isinstance(datos, dict):
        return

    pendientes = [
        (i, sel) for i, sel in enumerate(selecciones)
        if i not in datos and isinstance(sel, dict)
    ]
    if not pendientes:
        return

    global _limite_monotonic
    anterior = _limite_monotonic
    fin = time.monotonic() + TIEMPO_MAX_ESPN
    if presupuesto is not None:
        fin = min(fin, presupuesto._fin)
    _limite_monotonic = fin
    try:
        _prefetch_ligas(pendientes, fin)
        _consultar_selecciones(pendientes, datos, fin)
    finally:
        _limite_monotonic = anterior


def _esperar_hilos(hilos, fin):
    """Espera solo hasta fin. Los hilos son daemon: no se bloquea al salir."""
    for hilo in hilos:
        queda = fin - time.monotonic()
        if queda <= 0:
            break
        hilo.join(queda)


def _consultar_selecciones(pendientes, datos, fin):
    cajas = []
    hilos = []
    for i, sel in pendientes:
        caja = {"listo": False, "ficha": None, "motivo": None, "error": None}
        cajas.append((i, sel, caja))

        def trabajo(sel=sel, caja=caja):
            try:
                ficha, motivo = _ficha_segura(sel)
            except Exception as exc:
                caja["error"] = exc
            else:
                caja["ficha"] = ficha
                caja["motivo"] = motivo
            caja["listo"] = True

        hilo = threading.Thread(target=trabajo, daemon=True)
        hilo.start()
        hilos.append(hilo)
    _esperar_hilos(hilos, fin)
    for i, sel, caja in cajas:
        if not caja["listo"]:
            print(f"ESPN: {_etiqueta(sel)}: tiempo agotado")
            continue
        if caja["error"] is not None:
            print(f"ESPN: {_etiqueta(sel)}: error inesperado ({caja['error']}).")
            continue
        ficha, motivo = caja["ficha"], caja["motivo"]
        if ficha:
            datos[i] = ficha
            n_h2h = len(ficha.get("enfrentamientos") or [])
            if n_h2h == 1:
                texto_h2h = "1 enfrentamiento directo"
            else:
                texto_h2h = f"{n_h2h} enfrentamientos directos"
            print(f"ESPN: {_etiqueta(sel)}: {len(ficha['aciertos'])} partidos, {texto_h2h}.")
        elif motivo:
            print(f"ESPN: {_etiqueta(sel)}: {motivo}")


def _ficha_segura(sel):
    try:
        return ficha_seleccion(sel)
    except Exception as exc:
        return None, f"error inesperado ({exc})"


def _prefetch_ligas(pendientes, fin):
    urls = []
    vistos = set()
    for _, sel in pendientes:
        deporte = deporte_canonico(sel.get("deporte"))
        if deporte == "futbol":
            pares = [(liga, f"{_BASE}/soccer/{liga}/teams?limit=500") for liga in LIGAS_FUTBOL]
        elif deporte == "baloncesto":
            pares = [(liga, f"{_BASE}/basketball/{liga}/teams?limit=500") for liga in LIGAS_BALONCESTO]
        else:
            continue
        for _, url in pares:
            if url not in vistos:
                vistos.add(url)
                urls.append(url)
    if not urls:
        return
    hilos = [threading.Thread(target=cargar_equipos, args=(url,), daemon=True) for url in urls]
    for hilo in hilos:
        hilo.start()
    _esperar_hilos(hilos, fin)


def ficha_seleccion(sel):
    """Devuelve (ficha, motivo). Motivo vacío si el deporte no se consulta en ESPN."""
    deporte = deporte_canonico(sel.get("deporte"))
    if deporte == "tenis":
        return ficha_tenis(sel)
    if deporte not in {"futbol", "baloncesto"}:
        return None, None

    tipo = tipo_mercado(sel.get("mercado"))
    if tipo is None:
        return None, "mercado no reconocido; sin datos."

    nombre = _nombre_equipo(sel)
    if not nombre:
        return None, "falta el nombre del equipo."

    if deporte == "futbol":
        pares = [(liga, f"{_BASE}/soccer/{liga}/teams?limit=500") for liga in LIGAS_FUTBOL]
    else:
        pares = [(liga, f"{_BASE}/basketball/{liga}/teams?limit=500") for liga in LIGAS_BALONCESTO]

    liga, equipo, estado = resolver_equipo(pares, nombre)
    if estado == "red":
        return None, "sin respuesta de ESPN."
    if estado == "ambiguo":
        return None, "hay varios equipos con ese nombre; no se elige ninguno."
    if equipo is None:
        return None, "equipo no encontrado."

    team_id = _id_seguro(equipo.get("id"))
    if not team_id:
        return None, "identificador de ESPN inválido."

    if deporte == "futbol":
        fuente = f"{_BASE}/soccer/all/teams/{team_id}/schedule"
    else:
        fuente = f"{_BASE}/basketball/{liga}/teams/{team_id}/schedule"

    calendario = obtener_json(fuente)
    if calendario is None:
        return None, "no se pudo leer el calendario."

    filas = filas_completadas(_extraer_eventos(calendario), team_id, tipo)
    if len(filas) < MIN_PARTIDOS_MUESTRA:
        return None, f"solo {len(filas)} partidos completos; hacen falta {MIN_PARTIDOS_MUESTRA}."

    aciertos = [cumplio for _, cumplio, _ in filas[:TOPE_RESULTADOS]]
    rival = rival_proximo(fuente, calendario, team_id)
    if rival:
        enfrentamientos = [cumplio for _, cumplio, rid in filas if rid == rival]
    else:
        enfrentamientos = []

    return {
        "evento": sel.get("evento"),
        "seleccion": sel.get("seleccion"),
        "fuente": fuente,
        "aciertos": aciertos,
        "enfrentamientos": enfrentamientos,
        "origen": "espn",
    }, None


def ficha_tenis(sel):
    """Últimos individuales del jugador en la ATP o la WTA. None si no hay muestra."""
    tipo = tipo_mercado(sel.get("mercado"))
    if tipo != "win":
        return None, "mercado no reconocido; sin datos."

    nombre = _nombre_equipo(sel)
    if not nombre:
        return None, "falta el nombre del jugador."

    jugador, liga, estado = resolver_jugador(nombre)
    if estado == "red":
        return None, "sin respuesta de ESPN."
    if estado == "ambiguo":
        return None, "hay varios jugadores con ese nombre; no se elige ninguno."
    if jugador is None or liga not in LIGAS_TENIS:
        return None, "jugador no encontrado."

    player_id = _id_seguro(jugador.get("id"))
    if not player_id:
        return None, "identificador de ESPN inválido."

    filas, programados, meses, estado_cal = calendario_tenis(liga, player_id, jugador.get("displayName") or nombre)
    if estado_cal == "red":
        return None, "sin respuesta de ESPN."
    if len(filas) < MIN_PARTIDOS_MUESTRA:
        return None, f"solo {len(filas)} partidos completos; hacen falta {MIN_PARTIDOS_MUESTRA}."

    aciertos = [cumplio for _, cumplio, _ in filas[:TOPE_RESULTADOS]]
    rival = _elegir_programado(programados)
    if rival:
        enfrentamientos = [cumplio for _, cumplio, rid in filas if rid == rival]
    else:
        enfrentamientos = []

    fuente = f"{_BASE}/tennis/{liga}/scoreboard?dates=" + ",".join(meses)
    return {
        "evento": sel.get("evento"),
        "seleccion": sel.get("seleccion"),
        "fuente": fuente,
        "aciertos": aciertos,
        "enfrentamientos": enfrentamientos,
        "origen": "espn",
    }, None


def resolver_jugador(nombre):
    """Devuelve (jugador, liga atp|wta, estado). Prefiere el circuito ATP o WTA."""
    consulta = urllib.parse.urlencode({"query": nombre, "type": "player"})
    payload = obtener_json(f"{_BUSCADOR}?{consulta}")
    if payload is None:
        return None, None, "red"
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return None, None, "no-encontrado"

    candidatos = []
    for item in items:
        if not isinstance(item, dict):
            continue
        liga = _liga_tenis(item)
        if liga not in LIGAS_TENIS:
            continue
        puntaje = _puntaje_jugador(item, nombre)
        if puntaje:
            candidatos.append((puntaje, liga, item))

    if not candidatos:
        return None, None, "no-encontrado"
    mejor = max(c[0] for c in candidatos)
    mejores = [c for c in candidatos if c[0] == mejor]
    ids = {str(c[2].get("id")) for c in mejores}
    if len(ids) != 1:
        return None, None, "ambiguo"
    _, liga, item = mejores[0]
    return item, liga, "ok"


def calendario_tenis(liga, player_id, nombre):
    """Partidos jugados (más reciente primero) y cruces aún programados."""
    vistos = set()
    filas = []
    programados = []
    meses = []
    respuestas = 0
    fallos = 0
    anio, mes = _mes_actual()

    for _ in range(MESES_TENIS):
        ym = f"{anio:04d}{mes:02d}"
        anio, mes = _mes_anterior(anio, mes)
        meses.append(ym)

    descargas = [None] * len(meses)

    def bajar(indice, ym):
        descargas[indice] = obtener_json(f"{_BASE}/tennis/{liga}/scoreboard?dates={ym}")

    hilos = []
    for indice, ym in enumerate(meses):
        hilo = threading.Thread(target=bajar, args=(indice, ym), daemon=True)
        hilo.start()
        hilos.append(hilo)
    _esperar_hilos(hilos, _limite_monotonic or (time.monotonic() + TIEMPO_MAX_ESPN))

    for ym, payload in zip(meses, descargas):
        if payload is None:
            fallos += 1
            continue
        respuestas += 1
        for fecha, cumplio, rival, clave, es_programado in _partidos_mes(payload, player_id, nombre):
            if clave in vistos:
                continue
            vistos.add(clave)
            if es_programado:
                if rival:
                    programados.append((fecha, rival))
            elif cumplio is not None:
                filas.append((fecha, cumplio, rival))
        if len(filas) >= TOPE_RESULTADOS:
            break

    filas.sort(key=lambda fila: fila[0], reverse=True)
    if respuestas == 0 and fallos:
        return [], [], meses, "red"
    return filas, programados, meses, "ok"


def _liga_tenis(item):
    for campo in (item.get("league"), item.get("defaultLeagueSlug")):
        slug = normalizar(campo)
        if slug in LIGAS_TENIS:
            return slug
    for rel in item.get("leagueRelationships") or []:
        if not isinstance(rel, dict):
            continue
        core = rel.get("core") if isinstance(rel.get("core"), dict) else {}
        slug = normalizar(core.get("slug") or "")
        if slug in LIGAS_TENIS:
            return slug
    return None


def _puntaje_jugador(item, consulta):
    display = _compactar(item.get("displayName"))
    corto = _compactar(item.get("shortName"))
    mejor = 0
    for clave in _claves_consulta(consulta):
        if not clave:
            continue
        if clave == display:
            mejor = max(mejor, 100)
        elif clave == corto:
            mejor = max(mejor, 80)
        elif display and clave == display.split()[-1] and len(clave) >= 3:
            mejor = max(mejor, 70)
    return mejor


def _partidos_mes(payload, player_id, nombre):
    if not isinstance(payload, dict):
        return
    buscado = str(player_id)
    for evento in payload.get("events") or []:
        if not isinstance(evento, dict):
            continue
        for grupo in evento.get("groupings") or []:
            if not isinstance(grupo, dict):
                continue
            for comp in grupo.get("competitions") or []:
                if not isinstance(comp, dict) or not _es_individual(grupo, comp):
                    continue
                rival = _rival_tenis(comp, buscado)
                if rival is None:
                    continue
                clave = str(comp.get("id") or "") or f"{comp.get('date')}|{buscado}|{rival}"
                fecha = str(comp.get("date") or evento.get("date") or "")
                estado = _estado_tenis(comp)
                if "scheduled" in estado:
                    yield fecha, None, rival, clave, True
                    continue
                if not _partido_jugado(estado) or _es_walkover_o_bye(comp, estado):
                    continue
                gano = _gano_partido(comp, buscado, nombre)
                if gano is None:
                    continue
                yield fecha, bool(gano), rival, clave, False


def _es_individual(grupo, comp):
    piezas = []
    agrupacion = grupo.get("grouping") if isinstance(grupo.get("grouping"), dict) else {}
    piezas.append(normalizar(agrupacion.get("slug")))
    piezas.append(normalizar(agrupacion.get("displayName")))
    tipo = comp.get("type") if isinstance(comp.get("type"), dict) else {}
    piezas.append(normalizar(tipo.get("slug")))
    piezas.append(normalizar(tipo.get("text")))
    texto = " ".join(p for p in piezas if p)
    if "double" in texto or "dobles" in texto or "mixed" in texto:
        return False
    return "single" in texto or "individual" in texto


def _estado_tenis(comp):
    estado = comp.get("status") if isinstance(comp.get("status"), dict) else {}
    tipo = estado.get("type") if isinstance(estado.get("type"), dict) else {}
    return normalizar(tipo.get("name"))


def _partido_jugado(estado):
    return estado in {"status_final", "status_retired"} or "retired" in estado


def _es_walkover_o_bye(comp, estado):
    if "walkover" in estado or "bye" in estado:
        return True
    textos = []
    for nota in comp.get("notes") or []:
        if isinstance(nota, dict):
            textos.append(normalizar(nota.get("text")))
        elif isinstance(nota, str):
            textos.append(normalizar(nota))
    texto = " ".join(t for t in textos if t)
    if "walkover" in texto or re.search(r"\bw/?o\b", texto) or re.search(r"\bbye\b", texto):
        return True
    return False


def _rival_tenis(comp, player_id):
    """Id del rival, o None si el jugador no está en el cruce."""
    encontrado = False
    rival = ""
    for c in comp.get("competitors") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "")
        if cid == player_id:
            encontrado = True
        elif cid:
            rival = cid
    if not encontrado or not rival:
        return None
    return rival


def _gano_partido(comp, player_id, nombre):
    propio = None
    rival_gano = False
    for c in comp.get("competitors") or []:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "")
        gano = c.get("winner")
        if cid == player_id:
            if isinstance(gano, bool):
                propio = gano
        elif gano is True:
            rival_gano = True
    if propio is True:
        return True
    if propio is False and rival_gano:
        return False
    por_nota = _gano_por_nota(comp, nombre)
    if por_nota is not None:
        return por_nota
    return propio


def _gano_por_nota(comp, nombre):
    """Lee 'X bt Y 6-2 7-6'. True si el jugador es X."""
    clave = _compactar(nombre)
    if not clave:
        return None
    apellido = clave.split()[-1]
    for nota in comp.get("notes") or []:
        texto = nota.get("text") if isinstance(nota, dict) else nota
        plano = _compactar(texto)
        if " bt " not in plano:
            continue
        izquierda, derecha = plano.split(" bt ", 1)
        if clave in izquierda or (len(apellido) >= 4 and f" {apellido} " in f" {izquierda} "):
            return True
        if clave in derecha or (len(apellido) >= 4 and f" {apellido} " in f" {derecha} "):
            return False
    return None


def _mes_actual():
    ahora = datetime.now(timezone.utc)
    return ahora.year, ahora.month


def _mes_anterior(anio, mes):
    if mes == 1:
        return anio - 1, 12
    return anio, mes - 1


def _elegir_programado(programados):
    if not programados:
        return None
    umbral = (datetime.now(timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
    vigentes = [p for p in programados if p[0] >= umbral]
    grupo = vigentes or programados
    grupo.sort()
    return grupo[0][1]


def tipo_mercado(mercado):
    """win, 1x, h+1, h+2, o None si este programa no sabe contar ese mercado."""
    texto = normalizar(mercado or "")
    texto = texto.replace("–", "-").replace("—", "-")
    texto = re.sub(r"\s+", " ", texto).strip()
    if not texto:
        return None

    mas_1 = _linea_positiva(texto, 1)
    mas_2 = _linea_positiva(texto, 2)
    if mas_1 and mas_2:
        return None
    if mas_2:
        return "h+2"
    if mas_1:
        return "h+1"

    if re.search(r"\b(handicap|hcp|spread|ah|asian)\b", texto) and re.search(r"-\s*\d", texto):
        return None

    compacto = texto.replace(" ", "").replace("-", "")
    if (compacto in {"1x", "x1"} or "winordraw" in compacto or "dobleoportunidad" in compacto
            or "empateovictoria" in compacto or "empateogana" in compacto or "ganadoroempate" in compacto):
        return "1x"

    if (compacto in {"1x2", "ml", "moneyline", "win", "ganador", "victoria", "gana", "1"}
            or texto in {"money line", "ganador del partido"}
            or texto.startswith("ganador")
            or "money line" in texto
            or "moneyline" in compacto
            or re.search(r"\bml\b", texto)):
        return "win"
    return None


def resolver_equipo(pares, nombre):
    """Devuelve (liga, equipo, estado). Estado: ok, ambiguo, no-encontrado o red."""
    candidatos = []
    listas_ok = 0
    listas_fallidas = 0
    listas = _bajar_ligas(pares)

    for orden, ((liga, _), equipos) in enumerate(zip(pares, listas)):
        if equipos is None:
            listas_fallidas += 1
            continue
        listas_ok += 1
        exactos = []
        for team in equipos:
            puntaje = puntaje_nombre(team, nombre)
            if not puntaje:
                continue
            candidatos.append((puntaje, -orden, liga, team))
            if puntaje >= 100:
                exactos.append(team)
        ids = {str(t.get("id")) for t in exactos}
        if len(ids) == 1:
            return liga, exactos[0], "ok"
        if len(ids) > 1:
            return None, None, "ambiguo"

    if not candidatos:
        if listas_ok == 0 and listas_fallidas:
            return None, None, "red"
        return None, None, "no-encontrado"

    mejor = max(c[0] for c in candidatos)
    mejores = [c for c in candidatos if c[0] == mejor]
    ids = {str(c[3].get("id")) for c in mejores}
    if len(ids) != 1:
        return None, None, "ambiguo"
    mejores.sort(key=lambda c: c[1], reverse=True)
    return mejores[0][2], mejores[0][3], "ok"


def _bajar_ligas(pares):
    if len(pares) <= 1:
        return [cargar_equipos(url) for _, url in pares]
    listas = [None] * len(pares)

    def bajar(indice, url):
        listas[indice] = cargar_equipos(url)

    hilos = []
    for indice, (_, url) in enumerate(pares):
        hilo = threading.Thread(target=bajar, args=(indice, url), daemon=True)
        hilo.start()
        hilos.append(hilo)
    _esperar_hilos(hilos, _limite_monotonic or (time.monotonic() + TIEMPO_MAX_ESPN))
    return listas


def cargar_equipos(url):
    """Lista de equipos de una liga, cacheada durante esta ejecución. None si la red falla."""
    with _cache_lock:
        if url in _cache_equipos:
            return _cache_equipos[url]
    payload = obtener_json(url)
    if payload is None:
        with _cache_lock:
            _cache_equipos.setdefault(url, None)
            return _cache_equipos[url]
    equipos = _extraer_equipos(payload)
    with _cache_lock:
        _cache_equipos.setdefault(url, equipos)
        return _cache_equipos[url]


def obtener_json(url):
    """GET con tiempo límite. None ante cualquier fallo; no lanza."""
    timeout = TIMEOUT_SEGUNDOS
    if _limite_monotonic is not None:
        queda = _limite_monotonic - time.monotonic()
        if queda <= 0.2:
            return None
        timeout = min(timeout, queda)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _AGENTE, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            crudo = resp.read()
        return json.loads(crudo.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeError, OSError, ValueError):
        return None
    except Exception:
        return None


def filas_completadas(eventos, team_id, tipo):
    """(fecha, cumplió, id del rival), del partido más reciente al más antiguo."""
    completados = [e for e in eventos if _completado(e) is True]
    completados.sort(key=lambda e: str(e.get("date") or ""), reverse=True)
    vistos = set()
    filas = []
    for evento in completados:
        eid = str(evento.get("id") or "")
        if eid and eid in vistos:
            continue
        if eid:
            vistos.add(eid)
        lados = _lados(evento, team_id)
        if lados is None:
            continue
        propio, rival_pts, rival_id = lados
        cumplio = _se_cumple(propio, rival_pts, tipo)
        if cumplio is None:
            continue
        filas.append((str(evento.get("date") or ""), bool(cumplio), rival_id))
    return filas


def rival_proximo(fuente, calendario, team_id):
    """Id del próximo rival, primero en ?fixture=true y si no en el calendario ya leído."""
    payload = obtener_json(fuente + "?fixture=true")
    eventos = _extraer_eventos(payload) if isinstance(payload, dict) else []
    rival = _elegir_rival(eventos, team_id)
    if rival:
        return rival
    return _elegir_rival(_extraer_eventos(calendario), team_id)


def puntaje_nombre(team, consulta):
    """100 si el nombre visible coincide; menos si solo cuadra el nombre corto o sin prefijo."""
    if not isinstance(team, dict):
        return 0
    formas = _formas_equipo(team)
    mejor = 0
    for clave in _claves_consulta(consulta):
        if clave in formas:
            mejor = max(mejor, formas[clave])
    return mejor


def _etiqueta(sel):
    return _nombre_equipo(sel) or "selección"


def _nombre_equipo(sel):
    equipo = sel.get("equipo")
    if isinstance(equipo, str) and equipo.strip():
        return equipo.strip()
    seleccion = sel.get("seleccion")
    if isinstance(seleccion, str) and seleccion.strip():
        return seleccion.strip()
    return ""


def _id_seguro(valor):
    texto = str(valor or "").strip()
    if texto and texto.isalnum():
        return texto
    return None


def _linea_positiva(texto, numero):
    return re.search(rf"(?<![\d.])\+\s*{numero}(?![\d.])", texto) is not None


def _compactar(texto):
    if texto is None:
        return ""
    limpio = normalizar(texto).replace(".", " ").replace("-", " ").replace("'", " ")
    return re.sub(r"\s+", " ", limpio).strip()


def _sin_prefijo_club(texto):
    palabras = texto.split()
    cambio = True
    while cambio and len(palabras) >= 2:
        cambio = False
        if palabras[0] in _PALABRAS_CLUB:
            palabras = palabras[1:]
            cambio = True
        if len(palabras) >= 2 and palabras[-1] in _PALABRAS_CLUB:
            palabras = palabras[:-1]
            cambio = True
    return " ".join(palabras)


def _anotar(pesos, texto, peso):
    base = _compactar(texto)
    if not base:
        return
    pesos[base] = max(pesos.get(base, 0), peso)
    sin = _sin_prefijo_club(base)
    if sin and sin != base:
        pesos[sin] = max(pesos.get(sin, 0), 50)


def _formas_equipo(team):
    pesos = {}
    _anotar(pesos, team.get("displayName"), 100)
    _anotar(pesos, team.get("shortDisplayName"), 80)
    _anotar(pesos, team.get("name"), 80)
    loc = _compactar(team.get("location"))
    nom = _compactar(team.get("name"))
    if loc and nom:
        _anotar(pesos, f"{loc} {nom}", 90)
    abrev = _compactar(team.get("abbreviation"))
    if len(abrev) >= 3:
        _anotar(pesos, abrev, 25)
    return pesos


def _claves_consulta(consulta):
    base = _compactar(consulta)
    if not base:
        return []
    claves = [base]
    sin = _sin_prefijo_club(base)
    if sin and sin != base:
        claves.append(sin)
    return claves


def _extraer_equipos(payload):
    if not isinstance(payload, dict):
        return []
    ligas = []
    for deporte in payload.get("sports") or []:
        if isinstance(deporte, dict):
            ligas.extend(deporte.get("leagues") or [])
    if isinstance(payload.get("leagues"), list):
        ligas.extend(payload["leagues"])
    bloques = []
    for liga in ligas:
        if isinstance(liga, dict) and isinstance(liga.get("teams"), list):
            bloques.extend(liga["teams"])
    if isinstance(payload.get("teams"), list):
        bloques.extend(payload["teams"])

    equipos = []
    for item in bloques:
        if not isinstance(item, dict):
            continue
        team = item.get("team") if isinstance(item.get("team"), dict) else item
        if isinstance(team, dict) and team.get("id"):
            equipos.append(team)
    return equipos


def _extraer_eventos(payload):
    if not isinstance(payload, dict):
        return []
    eventos = payload.get("events")
    if not isinstance(eventos, list):
        return []
    return [e for e in eventos if isinstance(e, dict)]


def _flag_completado(status):
    if not isinstance(status, dict):
        return None
    tipo = status.get("type")
    if isinstance(tipo, dict) and "completed" in tipo:
        return bool(tipo.get("completed"))
    return None


def _completado(evento):
    """True, False o None. El calendario de ESPN trae el estado en la competición."""
    flag = _flag_completado(evento.get("status"))
    if flag is not None:
        return flag
    comps = evento.get("competitions") or []
    if comps and isinstance(comps[0], dict):
        return _flag_completado(comps[0].get("status"))
    return None


def _puntos(score):
    if isinstance(score, dict):
        valor = score.get("value")
        if valor is None:
            valor = score.get("displayValue")
    else:
        valor = score
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        texto = valor.strip().replace(",", ".")
        if not texto:
            return None
        try:
            return float(texto)
        except ValueError:
            return None
    return None


def _rivales(evento, team_id):
    comps = evento.get("competitions") or []
    if not comps or not isinstance(comps[0], dict):
        return False, None, None, None
    buscado = str(team_id)
    encontrado = False
    propio = None
    rival_pts = None
    rival_id = None
    for c in comps[0].get("competitors") or []:
        if not isinstance(c, dict):
            continue
        equipo = c.get("team") if isinstance(c.get("team"), dict) else {}
        tid = str(equipo.get("id") or c.get("id") or "")
        if tid == buscado:
            encontrado = True
            propio = _puntos(c.get("score"))
        elif tid:
            rival_id = tid
            rival_pts = _puntos(c.get("score"))
    return encontrado, propio, rival_pts, rival_id


def _lados(evento, team_id):
    encontrado, propio, rival_pts, rival_id = _rivales(evento, team_id)
    if not encontrado or propio is None or rival_pts is None or not rival_id:
        return None
    return propio, rival_pts, rival_id


def _id_rival(evento, team_id):
    encontrado, _, _, rival_id = _rivales(evento, team_id)
    if not encontrado:
        return None
    return rival_id


def _se_cumple(propio, rival, tipo):
    margen = int(round(propio - rival))
    if tipo == "win":
        return margen > 0
    if tipo == "1x":
        return margen >= 0
    if tipo == "h+1":
        return margen >= -1
    if tipo == "h+2":
        return margen >= -2
    return None


def _elegir_rival(eventos, team_id):
    if not eventos:
        return None
    ahora = datetime.now(timezone.utc)
    umbral = (ahora - timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
    pendientes = []
    for evento in eventos:
        if _completado(evento) is True:
            continue
        fecha = str(evento.get("date") or "")
        rival = _id_rival(evento, team_id)
        if not rival:
            continue
        pendientes.append((fecha or "9999-99-99", rival))
    if not pendientes:
        return None
    vigentes = [p for p in pendientes if p[0] >= umbral]
    grupo = vigentes or pendientes
    grupo.sort()
    return grupo[0][1]

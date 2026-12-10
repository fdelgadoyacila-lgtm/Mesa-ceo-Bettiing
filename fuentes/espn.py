"""Lee resultados públicos de ESPN (JSON, sin clave) para completar selecciones.

No apuesta ni envía órdenes. Si el equipo no está, el mercado no se reconoce
o la red falla, devuelve None y la mesa sigue con SIN DATOS SUFICIENTES.
"""

import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from config import MIN_PARTIDOS_MUESTRA, ULTIMOS_PARTIDOS
from utilidades import deporte_canonico, normalizar

# La mesa usa los tramos de ULTIMOS_PARTIDOS; el mayor es 15.
TOPE_RESULTADOS = max(ULTIMOS_PARTIDOS) if ULTIMOS_PARTIDOS else 15
PAUSA_SEGUNDOS = 0.35
TIMEOUT_SEGUNDOS = 20
_AGENTE = "Mozilla/5.0 (compatible; MesaCEOBetting/1.0; simulacion)"
_BASE = "https://site.api.espn.com/apis/site/v2/sports"

# Orden de preferencia: ligas domésticas antes que las copas UEFA.
LIGAS_FUTBOL = (
    "eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "ned.1", "por.1",
    "tur.1", "den.1", "gre.1", "uefa.champions", "uefa.europa", "uefa.europa.conf",
)
LIGAS_BALONCESTO = ("nba", "mens-college-basketball")

# Palabras de club que no distinguen al equipo ("FC Porto" y "Porto").
_PALABRAS_CLUB = {
    "afc", "fc", "cf", "sc", "ac", "as", "sl", "cd", "rcd", "rc", "ud",
    "fk", "sk", "sv", "bsc", "vfb", "tsg",
}

_cache_equipos = {}
_ultima_llamada = 0.0


def completar_desde_espn(selecciones, datos):
    """Rellena `datos` solo en las selecciones que todavía no tienen ficha."""
    if not isinstance(selecciones, list) or not isinstance(datos, dict):
        return

    for i, sel in enumerate(selecciones):
        if i in datos or not isinstance(sel, dict):
            continue
        etiqueta = _etiqueta(sel)
        try:
            ficha, motivo = ficha_seleccion(sel)
        except Exception as exc:
            print(f"ESPN: {etiqueta}: error inesperado ({exc}).")
            continue
        if ficha:
            datos[i] = ficha
            n_h2h = len(ficha.get("enfrentamientos") or [])
            if n_h2h == 1:
                texto_h2h = "1 enfrentamiento directo"
            else:
                texto_h2h = f"{n_h2h} enfrentamientos directos"
            print(f"ESPN: {etiqueta}: {len(ficha['aciertos'])} partidos, {texto_h2h}.")
        elif motivo:
            print(f"ESPN: {etiqueta}: {motivo}")


def ficha_seleccion(sel):
    """Devuelve (ficha, motivo). Motivo vacío si el deporte no se consulta en ESPN."""
    deporte = deporte_canonico(sel.get("deporte"))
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

    for orden, (liga, url) in enumerate(pares):
        equipos = cargar_equipos(url)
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


def cargar_equipos(url):
    """Lista de equipos de una liga, cacheada durante esta ejecución. None si la red falla."""
    if url in _cache_equipos:
        return _cache_equipos[url]
    payload = obtener_json(url)
    if payload is None:
        _cache_equipos[url] = None
        return None
    equipos = _extraer_equipos(payload)
    _cache_equipos[url] = equipos
    return equipos


def obtener_json(url):
    """GET con pausa y tiempo límite. None ante cualquier fallo; no lanza."""
    global _ultima_llamada
    espera = PAUSA_SEGUNDOS - (time.monotonic() - _ultima_llamada)
    if _ultima_llamada and espera > 0:
        time.sleep(espera)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _AGENTE, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEGUNDOS) as resp:
            crudo = resp.read()
        return json.loads(crudo.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeError, OSError, ValueError):
        return None
    except Exception:
        return None
    finally:
        _ultima_llamada = time.monotonic()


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

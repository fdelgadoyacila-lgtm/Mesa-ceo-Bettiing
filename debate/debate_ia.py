"""Debate entre tres modelos y consenso del Jefe, en código.

Solo análisis. No coloca apuestas ni mueve dinero.
Las claves salen de variables de entorno y no se escriben en el informe.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import config
from utilidades import a_numero, deporte_canonico, normalizar

_TOPE_TEXTO = 8000
_TOPE_MOTIVO = 400


def clasificar_deporte(nombre):
    return deporte_canonico(nombre) or "otro"


class Reloj:
    """Presupuesto. No arranca trabajo nuevo si ya se agotó."""

    def __init__(self, segundos=None, limite_abs=None):
        self.inicio = time.monotonic()
        if limite_abs is None:
            self._fin = self.inicio + (config.TIEMPO_MAX_DEBATE if segundos is None else segundos)
        else:
            self._fin = limite_abs

    def queda(self):
        return self._fin - time.monotonic()

    def agotado(self):
        return self.queda() <= 0

    def timeout_llamada(self, tope=None):
        if tope is None:
            tope = config.TIMEOUT_INTENTO_IA
        return max(0.1, min(tope, max(0.0, self.queda())))


def _modo_simulado():
    valor = os.environ.get("DEBATE_SIMULADO", "").strip().lower()
    return valor in {"1", "true", "si", "sí", "yes", "on"}


def _lista_modelos(valor):
    if isinstance(valor, str):
        valor = [valor]
    if not isinstance(valor, (list, tuple)):
        return []
    return [modelo.strip() for modelo in valor if isinstance(modelo, str) and modelo.strip()]


def _proveedores():
    return [
        {
            "clave": "gemini",
            "nombre": "Gemini",
            "base_url": config.URL_GEMINI,
            "modelos": _lista_modelos(config.MODELOS_GEMINI),
            "variable_clave": config.CLAVE_ENV_GEMINI,
            "temperatura": config.TEMPERATURA_DEBATE,
            "max_tokens": config.MAX_TOKENS_DEBATE,
            "nativo": True,
        },
        {
            "clave": "groq",
            "nombre": "Groq",
            "base_url": config.URL_GROQ,
            "modelos": _lista_modelos(config.MODELOS_GROQ),
            "variable_clave": config.CLAVE_ENV_GROQ,
            "temperatura": None,  # el modelo de razonamiento usa la suya
            "max_tokens": config.MAX_TOKENS_DEBATE,
            "json_object": True,
        },
        {
            "clave": "openrouter",
            "nombre": "OpenRouter",
            "base_url": config.URL_OPENROUTER,
            "modelos": _lista_modelos(config.MODELOS_OPENROUTER),
            "variable_clave": config.CLAVE_ENV_OPENROUTER,
            "temperatura": config.TEMPERATURA_DEBATE,
            "max_tokens": config.MAX_TOKENS_OPENROUTER,
            "json_object": True,
            "reasoning": {"effort": "low", "exclude": True},
        },
    ]


def _rol(clave):
    rol = config.ROLES_DEBATE.get(clave, {})
    if isinstance(rol, str):
        return {"nombre": rol, "enfoque": "Analizas toda la combinada desde ese rol."}
    if isinstance(rol, dict):
        return {
            "nombre": str(rol.get("nombre") or clave),
            "enfoque": str(rol.get("enfoque") or "Analizas toda la combinada desde ese rol."),
        }
    return {"nombre": clave, "enfoque": "Analizas toda la combinada."}


def _clave_env(proveedor):
    return os.environ.get(proveedor["variable_clave"], "").strip()


def _ficha(proveedor, motivo=None):
    rol = _rol(proveedor["clave"])
    modelos = _lista_modelos(proveedor.get("modelos") or proveedor.get("modelo"))
    ficha = {
        "clave": proveedor["clave"],
        "nombre": proveedor["nombre"],
        "rol": rol["nombre"],
        "modelos": modelos,
        "modelo": modelos[0] if modelos else "",
    }
    if motivo:
        ficha["motivo"] = motivo
    return ficha


def _tapar_secretos(valor):
    secretos = []
    for proveedor in _proveedores():
        clave = _clave_env(proveedor)
        if len(clave) >= 8:
            secretos.append(clave)

    def limpiar(dato):
        if isinstance(dato, str):
            for secreto in secretos:
                if secreto in dato:
                    dato = dato.replace(secreto, "***")
            return dato
        if isinstance(dato, list):
            return [limpiar(item) for item in dato]
        if isinstance(dato, dict):
            return {limpiar(k) if isinstance(k, str) else k: limpiar(v) for k, v in dato.items()}
        return dato

    return limpiar(valor)


def _corto(texto, n=_TOPE_MOTIVO):
    texto = " ".join(str(texto).split())
    if len(texto) <= n:
        return texto
    return texto[:n].rstrip() + "..."


def preparar_catalogo(combinada, contexto):
    """Da un id estable a cada selección y junta la estimación del modelador."""
    probs = contexto.get("probabilidades") or {}
    datos = contexto.get("datos") or {}
    vistos = set()
    catalogo = []

    for i, sel in enumerate(combinada.get("selecciones") or []):
        if not isinstance(sel, dict):
            continue
        cuota = sel.get("cuota")
        if not isinstance(cuota, (int, float)) or isinstance(cuota, bool):
            cuota = a_numero(cuota)
        ident = str(sel.get("id") or f"s{i + 1}").strip() or f"s{i + 1}"
        base = ident
        n = 2
        while ident in vistos:
            ident = f"{base}_{n}"
            n += 1
        vistos.add(ident)

        prob = probs.get(i)
        if not isinstance(prob, (int, float)) or isinstance(prob, bool):
            prob = None
        valor = (prob * cuota - 1) if prob is not None and isinstance(cuota, (int, float)) else None
        catalogo.append({
            "id": ident,
            "indice": i,
            "deporte": sel.get("deporte") or "",
            "deporte_clave": clasificar_deporte(sel.get("deporte")),
            "evento": sel.get("evento") or "",
            "fecha": sel.get("fecha") or "",
            "mercado": sel.get("mercado") or "",
            "seleccion": sel.get("seleccion") or "",
            "cuota": float(cuota) if isinstance(cuota, (int, float)) and not isinstance(cuota, bool) else None,
            "probabilidad_estimada": prob,
            "valor_modelador": valor,
            "datos": datos.get(i) if isinstance(datos.get(i), dict) else None,
            "original": sel,
        })
    return catalogo


def _forma(datos):
    """Una cadena corta. No manda la lista cruda ni la URL de la fuente."""
    if not isinstance(datos, dict):
        return "sin dato"
    aciertos = [a for a in (datos.get("aciertos") or []) if isinstance(a, bool)]
    if not aciertos:
        return "sin dato"
    muestra = aciertos[:15]
    letras = "".join("W" if a else "L" for a in muestra[:8])
    return f"{sum(muestra)}/{len(muestra)} {letras}"


def _opinion_a_dict(op):
    if isinstance(op, dict):
        return op
    convertir = getattr(op, "a_dict", None)
    if convertir:
        return convertir()
    return None


def _sin_cuotas(contexto):
    return bool((contexto or {}).get("modo_sin_cuotas"))


_AVISO_SIN_CUOTAS = (
    "NO hay cuotas. No menciones ni filtres por valor esperado, cuota implícita ni valor negativo. "
    "Evalúa cada pick solo por probabilidad deportiva real, solidez del mercado, "
    "correlación entre jugadas y discrepancias."
)


def _linea_seleccion(s, sin_cuotas=False):
    prob = s.get("probabilidad_estimada")
    valor = s.get("valor_modelador")
    cuota = s.get("cuota")
    p = f"{prob:.0%}" if isinstance(prob, (int, float)) and not isinstance(prob, bool) else "-"
    partido = _corto(s.get("evento") or "", 80)
    pick = _corto(s.get("seleccion") or "", 40)
    if sin_cuotas:
        return f"{s['id']} | {s.get('deporte') or ''} | {partido} | {pick} | sin cuota | p={p} | {_forma(s.get('datos'))}"
    v = f"{valor:+.0%}" if isinstance(valor, (int, float)) and not isinstance(valor, bool) else "-"
    c = f"{cuota:.2f}" if isinstance(cuota, (int, float)) and not isinstance(cuota, bool) else "-"
    return f"{s['id']} | {s.get('deporte') or ''} | {partido} | {pick} | {c} | p={p} | v={v} | {_forma(s.get('datos'))}"


def _texto_mesa(catalogo, contexto):
    sin = _sin_cuotas(contexto)
    if sin:
        lineas = [
            "Selecciones (id | deporte | partido | pick | sin cuota | prob | forma):",
            _AVISO_SIN_CUOTAS,
        ]
    else:
        lineas = [
            "Selecciones (id | deporte | partido | pick | cuota | prob | valor | forma):",
        ]
    lineas.extend(_linea_seleccion(s, sin) for s in catalogo)
    opiniones = []
    for op in contexto.get("opiniones") or []:
        d = _opinion_a_dict(op)
        if not d:
            continue
        opiniones.append(f"{d.get('nombre')}: {_corto(d.get('resumen') or '', 140)}")
    if opiniones:
        lineas.append("Mesa: " + " | ".join(opiniones[:12]))
    cuota = contexto.get("cuota_total")
    prob = contexto.get("prob_combinada")
    ve = contexto.get("valor_esperado")
    bits = []
    if sin:
        bits.append("sin cuota")
    elif isinstance(cuota, (int, float)) and not isinstance(cuota, bool):
        bits.append(f"cuota {cuota:.2f}")
    if isinstance(prob, (int, float)) and not isinstance(prob, bool):
        bits.append(f"p {prob:.2%}")
    if not sin and isinstance(ve, (int, float)) and not isinstance(ve, bool):
        bits.append(f"valor {ve:+.2%}")
    if contexto.get("veredicto"):
        bits.append(f"jefe {contexto['veredicto']}")
    if bits:
        lineas.append("Monte Carlo: " + ", ".join(bits))
    nota = _nota_disponibles(catalogo)
    if nota:
        lineas.append(nota)
    return "\n".join(lineas)


def _nota_disponibles(catalogo):
    n_f = sum(1 for s in catalogo if s["deporte_clave"] == "futbol")
    n_b = sum(1 for s in catalogo if s["deporte_clave"] == "baloncesto")
    partes = []
    if n_f < config.MIN_FUTBOL:
        partes.append(
            f"hay {n_f} {_palabra_selecciones(n_f)} de fútbol y el tope es {config.MIN_FUTBOL}; "
            "no rellenes sin valor"
        )
    if n_b < config.MIN_BASQUET:
        partes.append(
            f"hay {n_b} {_palabra_selecciones(n_b)} de básquet y el tope es {config.MIN_BASQUET}; "
            "no rellenes sin valor"
        )
    if not partes:
        return ""
    return "No se alcanza el mínimo: " + "; ".join(partes) + "."


def _palabra_selecciones(n):
    return "selección" if n == 1 else "selecciones"


def _texto_propuesta(p):
    if not isinstance(p, dict) or not p.get("respondio"):
        nombre = (p or {}).get("modelo") or "modelo"
        rol = (p or {}).get("rol") or ""
        return f"- {nombre} ({rol}): no entregó combinada válida"
    ids = ", ".join(p.get("combinada") or []) or "(vacía)"
    razones = p.get("razones") or {}
    extras = []
    for ident in (p.get("combinada") or [])[:6]:
        if ident in razones:
            extras.append(f"{ident}: {_corto(razones[ident], 60)}")
    linea = f"- {p.get('modelo')} ({p.get('rol')}): {ids}"
    if extras:
        linea += " | " + " ; ".join(extras)
    return linea


def _mensajes(proveedor, ronda, catalogo, contexto, propia, ajenas, extra=""):
    rol = _rol(proveedor["clave"])
    sin = _sin_cuotas(contexto)
    sistema = (
        f"Eres {rol['nombre']} en {config.NOMBRE_MESA}. El programa no coloca la apuesta.\n"
        f"{rol['enfoque']}\n"
        "Usa solo los datos del mensaje. No inventes estadísticas, fuentes ni cuotas.\n"
        "Responde en español, solo con un objeto JSON, sin markdown.\n"
        "La mesa arma una combinada de varios partidos.\n"
        "Incluye los picks que apoyas. Un pick sin p del modelador también puede entrar.\n"
        + (_AVISO_SIN_CUOTAS + "\n" if sin else "No incluyas un pick de valor negativo.\n")
        + "Analizas toda la combinada. En la ronda 2 argumenta desde tu rol "
        "(de_acuerdo o en_desacuerdo). El escéptico no veta: propone cambios.\n"
        'Esquema: {"combinada":["id"],"razones":{"id":"motivo breve"},'
        '"argumentos":[{"id":"id","postura":"de_acuerdo","motivo":"..."}],'
        '"cambios":[{"quitar":"id","poner":"id","motivo":"..."}],'
        '"comentario_riesgo":""}'
    )
    mesa = _texto_mesa(catalogo, contexto)
    previo = extra or ""
    aviso = (_AVISO_SIN_CUOTAS + "\n") if sin else ""
    if ronda == 1:
        usuario = (
            aviso
            + "RONDA 1. Saca tu mejor parte de la combinada: los picks que más te convencen. "
            "Si un pick no tiene estimación del modelador, puedes elegirlo con tu criterio.\n"
            + mesa
        )
    elif ronda == 2:
        usuario = (
            aviso
            + "RONDA 2. Debate cruzado. Ves los parleys de los otros. "
            "Pick por pick, apóyalos o contradícelos. Di qué picks tuyos defenderías o soltarías. "
            "combinada = los que aún defiendes.\n"
            + mesa + "\n" + previo
        )
    elif ronda == 3:
        usuario = (
            aviso
            + "RONDA 3. Acuerdo. Entrega tu combinada final con los picks que apoyas. "
            "La mesa armará una combinada pase lo que pase.\n"
            + mesa + "\n" + previo
        )
    elif ronda == 4:
        aviso_rol = (
            " El Escéptico sugiere cambios por riesgo deportivo o por un mercado más seguro, no por cuota."
            if sin else
            " El escéptico sugiere; no veta."
        )
        usuario = (
            aviso
            + f"RONDA 4. Revisión por rol ({rol['nombre']}). "
            "No elimines picks. Si propones un cambio, usa cambios con quitar y poner: "
            "otro pick de la lista, o una línea más segura."
            + aviso_rol + "\n"
            + mesa + "\n" + previo
        )
    else:
        usuario = (
            "RONDA 5. Eres el Jefe de Mesa. Entrega SIEMPRE la combinada final "
            "(los ids de la lista) y un comentario_riesgo corto. No la rechaces.\n"
            + (_AVISO_SIN_CUOTAS + "\n" if sin else "")
            + previo
        )
    return [
        {"role": "system", "content": sistema},
        {"role": "user", "content": usuario},
    ]


def interpretar_respuesta(texto, ids_validos):
    """Valida el JSON. Ignora id que no están en la entrada."""
    obj = _extraer_json(texto)
    if not isinstance(obj, dict):
        return None
    cruda = obj.get("combinada")
    if not isinstance(cruda, list):
        return None

    vistos = []
    ignorados = []
    for item in cruda:
        ident = _como_id(item)
        if not ident:
            continue
        if ident in ids_validos:
            if ident not in vistos:
                vistos.append(ident)
        elif ident not in ignorados:
            ignorados.append(ident)

    razones = {}
    if isinstance(obj.get("razones"), dict):
        for k, v in obj["razones"].items():
            ident = _como_id(k)
            if ident in ids_validos and isinstance(v, str):
                razones[ident] = _corto(v)

    argumentos = []
    ya = set()
    if isinstance(obj.get("argumentos"), list):
        for arg in obj["argumentos"]:
            if not isinstance(arg, dict):
                continue
            ident = _como_id(arg.get("id"))
            if ident not in ids_validos or ident in ya:
                continue
            ya.add(ident)
            postura = _postura(arg.get("postura"))
            motivo = arg.get("motivo")
            argumentos.append({
                "id": ident,
                "postura": postura,
                "motivo": _corto(motivo) if isinstance(motivo, str) else "",
            })

    nota = obj.get("nota_minimos")
    salida = {
        "combinada": vistos,
        "razones": razones,
        "argumentos": argumentos,
        "nota_minimos": _corto(nota, 500) if isinstance(nota, str) else "",
        "ids_ignorados": ignorados,
        "objeciones": _objeciones_validas(obj.get("objeciones"), ids_validos),
        "quitar": _ids_validos_en(obj.get("quitar"), ids_validos),
        "cambios": _cambios_validos(obj.get("cambios"), ids_validos),
    }
    for campo in ("comentario_riesgo", "comentario"):
        if isinstance(obj.get(campo), str) and obj[campo].strip():
            salida["comentario_riesgo"] = _corto(obj[campo], 400)
            break
    veredicto = obj.get("veredicto")
    if isinstance(veredicto, str):
        limpio = veredicto.strip().upper()
        if "NO" in limpio and "APRUEBO" in limpio:
            salida["veredicto"] = "NO APRUEBO"
        elif "APRUEBO" in limpio:
            salida["veredicto"] = "APRUEBO"
    prob = obj.get("probabilidad_conjunta")
    if isinstance(prob, (int, float)) and not isinstance(prob, bool):
        salida["probabilidad_conjunta"] = float(prob)
    if isinstance(obj.get("motivo"), str):
        salida["motivo"] = _corto(obj["motivo"], 400)
    if isinstance(obj.get("revision"), str):
        salida["revision"] = obj["revision"].strip().lower()
    return salida


def _ids_validos_en(cruda, ids_validos):
    if not isinstance(cruda, list):
        return []
    vistos = []
    for item in cruda:
        ident = _como_id(item)
        if ident in ids_validos and ident not in vistos:
            vistos.append(ident)
    return vistos


def _cambios_validos(cruda, ids_validos):
    if not isinstance(cruda, list):
        return []
    salida = []
    vistos = set()
    for item in cruda:
        if not isinstance(item, dict):
            continue
        quitar = _como_id(item.get("quitar") or item.get("id"))
        poner = _como_id(item.get("poner") or item.get("por"))
        if poner not in ids_validos:
            continue
        if quitar and quitar not in ids_validos:
            continue
        clave = (quitar, poner)
        if clave in vistos:
            continue
        vistos.add(clave)
        motivo = item.get("motivo")
        salida.append({
            "quitar": quitar or "",
            "poner": poner,
            "motivo": _corto(motivo) if isinstance(motivo, str) else "",
        })
    return salida


def _objeciones_validas(cruda, ids_validos):
    if not isinstance(cruda, list):
        return []
    salida = []
    ya = set()
    for item in cruda:
        if not isinstance(item, dict):
            continue
        ident = _como_id(item.get("id"))
        if ident not in ids_validos or ident in ya:
            continue
        ya.add(ident)
        motivo = item.get("motivo")
        salida.append({"id": ident, "motivo": _corto(motivo) if isinstance(motivo, str) else ""})
    return salida


def _como_id(item):
    if isinstance(item, bool) or item is None:
        return ""
    if isinstance(item, int):
        return str(item)
    if isinstance(item, float):
        if item == int(item):
            return str(int(item))
        return ""
    return str(item).strip()


def _postura(valor):
    texto = normalizar(valor)
    if "desac" in texto:
        return "en_desacuerdo"
    if "acuerdo" in texto:
        return "de_acuerdo"
    return "de_acuerdo" if texto == "" else "de_acuerdo"


def _extraer_json(texto):
    """El último objeto JSON válido. Si hay varios, el último que trae combinada."""
    if not isinstance(texto, str):
        return None
    limpio = texto.strip()
    if limpio.startswith("```"):
        lineas = [ln for ln in limpio.splitlines() if not ln.strip().startswith("```")]
        limpio = "\n".join(lineas).strip()
    decoder = json.JSONDecoder()
    objetos = []
    for i, ch in enumerate(limpio):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(limpio[i:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            objetos.append(obj)
    if not objetos:
        return None
    con_combinada = [obj for obj in objetos if isinstance(obj.get("combinada"), list)]
    if con_combinada:
        return con_combinada[-1]
    return objetos[-1]


def texto_de_chat(payload):
    if not isinstance(payload, dict):
        return ""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return ""
    msg = choices[0].get("message")
    if not isinstance(msg, dict):
        return ""
    contenido = msg.get("content")
    texto = _texto_contenido(contenido)
    if texto.strip():
        return texto
    for campo in ("reasoning", "reasoning_content"):
        extra = msg.get(campo)
        if isinstance(extra, str) and "{" in extra:
            return extra
    return ""


def _texto_contenido(contenido):
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):
        partes = []
        for p in contenido:
            if isinstance(p, str):
                partes.append(p)
            elif isinstance(p, dict):
                if isinstance(p.get("text"), str):
                    partes.append(p["text"])
                elif isinstance(p.get("content"), str):
                    partes.append(p["content"])
        return "\n".join(partes)
    return ""


def _partir_mensajes(mensajes):
    sistema = []
    usuario = []
    for mensaje in mensajes or []:
        if not isinstance(mensaje, dict):
            continue
        texto = mensaje.get("content") or ""
        if mensaje.get("role") == "system":
            sistema.append(texto)
        else:
            usuario.append(texto)
    return "\n".join(sistema).strip(), "\n".join(usuario).strip()


def _mensajes_groq(mensajes):
    """Groq gpt-oss: system + user, y la palabra JSON en el mensaje del usuario."""
    sistema, usuario = _partir_mensajes(mensajes)
    if "JSON" not in usuario:
        usuario = (usuario + "\nResponde solo con JSON.").strip()
    if sistema and "JSON" not in sistema:
        sistema = sistema + "\nResponde en JSON."
    salida = []
    if sistema:
        salida.append({"role": "system", "content": sistema})
    salida.append({"role": "user", "content": usuario or "Responde en JSON."})
    return salida


def _texto_error_http(exc):
    """Cuerpo del error, recortado. Nunca incluye la clave."""
    try:
        bruto = exc.read()
    except Exception:
        bruto = b""
    if isinstance(bruto, bytes):
        texto = bruto.decode("utf-8", errors="replace")
    else:
        texto = str(bruto or "")
    texto = " ".join(texto.split())
    for proveedor in _proveedores():
        clave = _clave_env(proveedor)
        if clave and len(clave) >= 8 and clave in texto:
            texto = texto.replace(clave, "***")
    if len(texto) > 300:
        texto = texto[:300]
    return texto


def construir_peticion(proveedor, mensajes):
    """URL, cabeceras y cuerpo. La clave va en la cabecera, nunca en la URL."""
    clave_api = _clave_env(proveedor)
    modelo = proveedor.get("modelo") or (_lista_modelos(proveedor.get("modelos")) or [""])[0]
    tope = proveedor.get("max_tokens") or config.MAX_TOKENS_DEBATE
    if proveedor.get("nativo") or proveedor.get("clave") == "gemini":
        base = (proveedor.get("base_url") or config.URL_GEMINI).rstrip("/")
        url = base + "/models/" + urllib.parse.quote(modelo, safe="") + ":generateContent"
        sistema, usuario = _partir_mensajes(mensajes)
        cuerpo = {
            "contents": [{"parts": [{"text": usuario}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "maxOutputTokens": tope,
            },
        }
        if sistema:
            cuerpo["systemInstruction"] = {"parts": [{"text": sistema}]}
        if proveedor.get("temperatura") is not None:
            cuerpo["generationConfig"]["temperature"] = proveedor["temperatura"]
        cabeceras = {
            "X-goog-api-key": clave_api,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "MesaCEOBetting/1.0",
        }
        return url, cabeceras, cuerpo

    url = proveedor["base_url"].rstrip("/") + "/chat/completions"
    if proveedor.get("clave") == "groq":
        # Forma mínima de la documentación de Groq para gpt-oss.
        # reasoning_effort es un texto, no el objeto "reasoning" de OpenRouter.
        # json_object exige que el mensaje contenga la palabra JSON.
        cuerpo = {
            "model": modelo,
            "messages": _mensajes_groq(mensajes),
            "max_completion_tokens": tope,
            "response_format": {"type": "json_object"},
            "reasoning_effort": "low",
        }
        cabeceras = {
            "Authorization": "Bearer " + clave_api,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "MesaCEOBetting/1.0",
        }
        return url, cabeceras, cuerpo

    cuerpo = {"model": modelo, "messages": mensajes, "max_tokens": tope}
    if proveedor.get("temperatura") is not None:
        cuerpo["temperature"] = proveedor["temperatura"]
    if proveedor.get("json_object"):
        cuerpo["response_format"] = {"type": "json_object"}
    if proveedor.get("reasoning"):
        cuerpo["reasoning"] = proveedor["reasoning"]
    cabeceras = {
        "Authorization": "Bearer " + clave_api,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "MesaCEOBetting/1.0",
    }
    if proveedor.get("clave") == "openrouter":
        cabeceras["HTTP-Referer"] = "https://github.com/Mesa-ceo-Bettiing"
        cabeceras["X-Title"] = "Mesa CEO Betting"
    return url, cabeceras, cuerpo


def texto_de_gemini(payload):
    if not isinstance(payload, dict):
        return ""
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        return ""
    content = candidates[0].get("content")
    if not isinstance(content, dict):
        return ""
    partes = content.get("parts")
    if not isinstance(partes, list):
        return ""
    textos = []
    for parte in partes:
        if isinstance(parte, dict) and isinstance(parte.get("text"), str):
            textos.append(parte["text"])
    return "\n".join(textos)


def transporte_http(proveedor, mensajes):
    url, cabeceras, cuerpo = construir_peticion(proveedor, mensajes)
    data = json.dumps(cuerpo).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=cabeceras, method="POST")
    timeout = proveedor.get("timeout") or config.TIMEOUT_LLAMADA_IA
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if proveedor.get("nativo") or proveedor.get("clave") == "gemini":
        return texto_de_gemini(payload)
    return texto_de_chat(payload)


def _probabilidad(s):
    p = s.get("probabilidad_estimada")
    if isinstance(p, (int, float)) and not isinstance(p, bool):
        return float(p)
    return None


def resolver_umbral(catalogo):
    """80 % por pick. Si hay menos de 3 en la entrada, baja a 75 % y luego a 70 %."""
    def cuantos(umbral):
        return sum(1 for s in catalogo if (_probabilidad(s) or -1) + 1e-12 >= umbral)

    n80 = cuantos(config.PROB_PICK_MIN)
    if n80 >= config.MIN_PICKS_ACUERDO:
        return config.PROB_PICK_MIN, (
            f"Umbral por pick: p >= {config.PROB_PICK_MIN:.0%}. "
            f"Hay {n80} selecciones en la entrada."
        )
    n75 = cuantos(config.PROB_PICK_MEDIA)
    if n75 >= config.MIN_PICKS_ACUERDO:
        return config.PROB_PICK_MEDIA, (
            f"En la entrada hay {n80} selecciones con p >= {config.PROB_PICK_MIN:.0%}, menos de 3. "
            f"El umbral por pick baja a {config.PROB_PICK_MEDIA:.0%} ({n75} selecciones)."
        )
    n70 = cuantos(config.PROB_PICK_BAJA)
    return config.PROB_PICK_BAJA, (
        f"En la entrada hay {n80} selecciones con p >= {config.PROB_PICK_MIN:.0%} "
        f"y {n75} con p >= {config.PROB_PICK_MEDIA:.0%}, menos de 3. "
        f"El umbral por pick baja a {config.PROB_PICK_BAJA:.0%} ({n70} selecciones)."
    )


def armar_consenso(catalogo, listas):
    """Ronda 3, en código: mayoría y, si falta, votos y valor del modelador."""
    por_id = {s["id"]: s for s in catalogo}
    orden = {s["id"]: i for i, s in enumerate(catalogo)}
    votantes = []
    for lista in listas:
        if not isinstance(lista, list):
            continue
        limpia = []
        for ident in lista:
            ident = _como_id(ident)
            if ident in por_id and ident not in limpia:
                limpia.append(ident)
        votantes.append(limpia)

    n = len(votantes)
    if n == 0:
        return None

    votos = {s["id"]: 0 for s in catalogo}
    for lista in votantes:
        for ident in lista:
            votos[ident] += 1

    por_mayoria = []
    for s in catalogo:
        if votos[s["id"]] * 2 >= n:
            por_mayoria.append(s["id"])

    return {
        "ids": list(por_mayoria),
        "votos": votos,
        "votantes": n,
        "por_mayoria": por_mayoria,
        "relleno": [],
        "nota_minimos": "",
    }


def cerrar_acuerdo(catalogo, listas_r3, votos_previos=None):
    """Picks más votados. La p solo ordena; un pick sin modelo no se excluye. Nunca vacía."""
    previos = votos_previos or {}
    consenso = armar_consenso(catalogo, listas_r3)
    if consenso is None:
        consenso = {
            "ids": [],
            "votos": {s["id"]: 0 for s in catalogo},
            "votantes": 0,
            "por_mayoria": [],
            "relleno": [],
            "nota_minimos": "",
        }
    votos = {s["id"]: consenso["votos"].get(s["id"], 0) + previos.get(s["id"], 0) for s in catalogo}

    def clave(s):
        p = _probabilidad(s)
        return (-votos.get(s["id"], 0), 0 if p is not None else 1, -(p or 0.0), s["id"])

    ordenados = sorted(catalogo, key=clave)
    n = len(ordenados)
    relleno = []
    if n == 0:
        ids = []
        nota = ""
    elif n < 4:
        ids = [s["id"] for s in ordenados]
        nota = f"Hay {n} selecciones en la entrada; la combinada las usa todas."
    else:
        con_voto = [s for s in ordenados if votos.get(s["id"], 0) > 0]
        if len(con_voto) >= 4:
            ids = [s["id"] for s in con_voto[:8]]
            nota = ""
        else:
            ids = [s["id"] for s in ordenados[:4]]
            nota = "Se completa hasta 4. La p del modelador solo ordena; no excluye."
            for ident in ids:
                if votos.get(ident, 0) == 0:
                    relleno.append({"id": ident, "motivo": "entra para no dejar la combinada corta"})
    sin_modelo = [s["id"] for s in catalogo if _probabilidad(s) is None and s["id"] in ids]
    consenso.update({
        "ids": ids,
        "votos": votos,
        "ids_mayoria": list(consenso.get("por_mayoria") or []),
        "relleno": relleno,
        "descartes": [],
        "sin_modelo": sin_modelo,
        "nota_umbral": (
            "La p del modelador solo ordena los picks que tienen estimación. "
            "Un pick sin modelo entra igual y se marca sin modelo."
        ),
        "nota_minimos": nota,
        "probabilidad_conjunta": _producto_conocido(catalogo, ids) if ids else None,
        "cuota_informativa": _cuota_producto(catalogo, ids) if ids else None,
    })
    return consenso


def aplicar_sugerencias(catalogo, ids, ronda4):
    """Aplica un cambio si otra IA lo apoya o si el reemplazo está en la entrada."""
    validos = {s["id"] for s in catalogo}
    grupos = {}
    for p in ronda4 or []:
        if not p.get("valido"):
            continue
        for cam in p.get("cambios") or []:
            quitar = cam.get("quitar") or ""
            poner = cam.get("poner")
            if poner not in validos:
                continue
            if quitar and quitar not in validos:
                continue
            grupos.setdefault((quitar, poner), []).append(p.get("nombre") or p.get("clave") or "")
    actuales = list(ids)
    aplicados = []
    for (quitar, poner), quienes in grupos.items():
        en_lista = poner in validos
        if len(quienes) < 2 and not en_lista:
            continue
        if quitar and quitar not in actuales:
            continue
        if poner in actuales:
            continue
        if quitar:
            actuales = [poner if ident == quitar else ident for ident in actuales]
        else:
            actuales.append(poner)
        aplicados.append({"quitar": quitar, "poner": poner, "apoyo": quienes, "motivo": "cambio aplicado"})
    if not actuales and catalogo:
        actuales = [catalogo[0]["id"]]
    return actuales, aplicados


def _cuota_producto(catalogo, ids):
    por_id = {s["id"]: s for s in catalogo}
    prod = 1.0
    for ident in ids:
        cuota = por_id.get(ident, {}).get("cuota")
        if not isinstance(cuota, (int, float)) or isinstance(cuota, bool) or cuota <= 0:
            return None
        prod *= float(cuota)
    return prod


def _valor_orden(s):
    if s["valor_modelador"] is not None:
        return s["valor_modelador"]
    return -1e9


def _en_rango(prod):
    p = round(prod, 6)
    return config.CUOTA_NORMAL_MIN <= p <= config.CUOTA_NORMAL_MAX


def _distancia(prod):
    p = round(prod, 6)
    if p < config.CUOTA_NORMAL_MIN:
        return config.CUOTA_NORMAL_MIN - p
    if p > config.CUOTA_NORMAL_MAX:
        return p - config.CUOTA_NORMAL_MAX
    return 0.0


def armar_combinada_normal(catalogo, votos):
    """Arma la cuota 10-12 con los picks votados, de mayor p a menor.

    Suma en ese orden mientras el producto no pase el máximo. Si ninguno entra
    en el rango, se queda con la más cercana.
    """
    utiles = [
        s for s in catalogo
        if isinstance(s.get("cuota"), (int, float)) and not isinstance(s.get("cuota"), bool)
        and s["cuota"] > 1 and votos.get(s["id"], 0) > 0
    ]
    if not utiles:
        return {
            "en_rango": False,
            "mensaje": "No hay selecciones del debate para armar la combinada normal.",
            "cuota_total": None,
            "distancia": None,
            "ids": [],
            "metodo": None,
            "cuota_min": config.CUOTA_NORMAL_MIN,
            "cuota_max": config.CUOTA_NORMAL_MAX,
        }

    def p_de(s):
        p = _probabilidad(s)
        return p if p is not None else -1.0

    ordenados = sorted(utiles, key=lambda s: (
        -p_de(s),
        -_valor_orden(s),
        -votos.get(s["id"], 0),
        s["id"],
    ))

    mejor_cerca = None

    def anotar(grupo, prod):
        nonlocal mejor_cerca
        if not grupo or prod <= 0:
            return
        clave = (-_distancia(prod), sum(p_de(s) for s in grupo), sum(votos.get(s["id"], 0) for s in grupo))
        if mejor_cerca is None or clave > mejor_cerca[0]:
            mejor_cerca = (clave, list(grupo), prod)

    grupo = []
    prod = 1.0
    en_rango_grupo = None
    for s in ordenados:
        nueva = prod * s["cuota"]
        if grupo and round(nueva, 6) > config.CUOTA_NORMAL_MAX:
            anotar(grupo + [s], nueva)
            continue
        grupo.append(s)
        prod = nueva
        anotar(grupo, prod)
        if _en_rango(prod):
            en_rango_grupo = (list(grupo), prod)
            break
        if round(prod, 6) > config.CUOTA_NORMAL_MAX:
            break

    if en_rango_grupo is not None:
        grupo, prod = en_rango_grupo
        en_rango = True
        metodo = "por probabilidad"
    else:
        _, grupo, prod = mejor_cerca
        en_rango = False
        metodo = "mas cercana"

    cuota = round(prod, 4)
    return {
        "en_rango": en_rango,
        "mensaje": _mensaje_rango(en_rango, cuota),
        "cuota_total": cuota,
        "distancia": round(_distancia(prod), 4),
        "ids": [s["id"] for s in grupo],
        "metodo": metodo,
        "cuota_min": config.CUOTA_NORMAL_MIN,
        "cuota_max": config.CUOTA_NORMAL_MAX,
    }


def _mensaje_rango(en_rango, cuota):
    a = config.CUOTA_NORMAL_MIN
    b = config.CUOTA_NORMAL_MAX
    if en_rango:
        return f"La cuota combinada {cuota:.2f} entra en el rango de {a:g} a {b:g}."
    return (
        f"Ninguna combinación entra en el rango de {a:g} a {b:g}. "
        f"Se muestra la más cercana, con cuota {cuota:.2f}."
    )


def _detalle(catalogo, ids, votos):
    por_id = {s["id"]: s for s in catalogo}
    lineas = []
    for ident in ids:
        s = por_id.get(ident)
        if not s:
            continue
        lineas.append({
            "id": s["id"],
            "deporte": s["deporte"],
            "partido": s["evento"],
            "pick": s["seleccion"],
            "cuota": s["cuota"],
            "votos": votos.get(s["id"], 0),
            "valor_modelador": s["valor_modelador"],
            "probabilidad_estimada": s["probabilidad_estimada"],
            "sin_modelo": _probabilidad(s) is None,
        })
    return lineas


def _copiar_selecciones(catalogo, ids):
    por_id = {s["id"]: s for s in catalogo}
    copias = []
    for ident in ids:
        s = por_id.get(ident)
        if not s:
            continue
        copia = dict(s["original"])
        copia["id"] = s["id"]
        if s["cuota"] is not None:
            copia["cuota"] = s["cuota"]
        copias.append(copia)
    return copias


def evaluar_ticket(selecciones, datos_previos=None):
    """Vuelve a pasar la mesa. El veredicto lo dan el modelador y el jefe.

    Si la primera pasada ya trajo fichas (archivo o ESPN), se reutilizan y no
    se vuelve a pedir la red.
    """
    from especialistas.director import Director
    from fuentes import obtener_datos

    combinada = {"selecciones": selecciones}
    datos = obtener_datos(selecciones)
    if datos_previos:
        for i, sel in enumerate(selecciones):
            if i in datos:
                continue
            previo = datos_previos.get(sel.get("id"))
            if isinstance(previo, dict):
                datos[i] = previo
    ctx = Director().ejecutar(combinada, datos)
    return {
        "selecciones": selecciones,
        "cuota_total": (
            round(ctx["cuota_total"], 4)
            if isinstance(ctx.get("cuota_total"), (int, float)) and not isinstance(ctx.get("cuota_total"), bool)
            else None
        ),
        "veredicto": ctx["veredicto"],
        "prob_combinada": ctx.get("prob_combinada"),
        "valor_esperado": ctx.get("valor_esperado"),
        "opiniones": [op.a_dict() for op in ctx["opiniones"]],
    }


def ejecutar_debate(combinada, contexto, transporte=None, presupuesto=None):
    if not config.USAR_DEBATE_IA:
        return _inactivo("USAR_DEBATE_IA está desactivado.", [])

    sin_cuotas = _sin_cuotas(contexto)
    catalogo = preparar_catalogo(combinada, contexto)
    if not catalogo:
        return _inactivo("La combinada no tiene selecciones para el debate.", [])

    proveedores = _proveedores()
    simulado = _modo_simulado()
    disponibles = []
    omitidos = []
    for proveedor in proveedores:
        if simulado or _clave_env(proveedor):
            disponibles.append(proveedor)
        else:
            omitidos.append(_ficha(
                proveedor,
                f"sin variable {proveedor['variable_clave']}",
            ))

    if not simulado and len(disponibles) < 2:
        return _inactivo(
            "Debate omitido: hacen falta al menos 2 modelos con clave. "
            f"Hay {len(disponibles)}.",
            omitidos,
            disponibles=[_ficha(p) for p in disponibles],
        )

    if transporte is None:
        transporte = hacer_transporte_simulado(catalogo) if simulado else transporte_http

    ids_validos = {s["id"] for s in catalogo}
    espera = config.ESPERA_REINTENTO_DEBATE
    llamadas = [0]
    candado = threading.Lock()
    fin_debate = time.monotonic() + config.TIEMPO_MAX_DEBATE
    if presupuesto is not None:
        fin_debate = min(fin_debate, presupuesto._fin)
    reloj = Reloj(limite_abs=fin_debate)
    tiempo_agotado = False
    tiempos = []

    reloj_activo = [reloj]

    def pedir(proveedor, mensajes):
        return _pedir_con_respaldo(
            proveedor, mensajes, transporte, espera, llamadas, ids_validos, reloj_activo[0], candado,
        )

    titulos = [
        (1, "Parlay propio"),
        (2, "Debate cruzado"),
        (3, "Acuerdo"),
    ]
    hechas = []
    resumen = ""
    for numero, titulo in titulos:
        marca = time.monotonic()
        participantes, corto = _ronda(
            numero, disponibles, catalogo, contexto, {}, ids_validos, pedir, reloj, resumen,
        )
        tiempos.append({"etapa": f"ronda {numero}", "segundos": round(time.monotonic() - marca, 2)})
        tiempo_agotado = tiempo_agotado or corto
        hechas.append({"numero": numero, "titulo": titulo, "participantes": participantes})
        resumen = _texto_rondas(hechas)

    ronda3 = hechas[2]["participantes"]
    listas = [_combinada_contada(p, catalogo, sin_cuotas) for p in ronda3 if p.get("valido")]
    votos_r1 = _contar_votos(hechas[0]["participantes"], catalogo, sin_cuotas)
    votos_r2 = _contar_votos(hechas[1]["participantes"], catalogo, sin_cuotas)
    votos_r3 = _contar_votos(ronda3, catalogo, sin_cuotas)
    consenso = cerrar_acuerdo(catalogo, listas, _sumar_votos(votos_r1, votos_r2))
    # Los votos que se muestran son los de la ronda 3; el relleno usa las rondas 1 y 2.
    if consenso.get("votos") is not None:
        consenso["votos_rondas"] = _sumar_votos(votos_r1, votos_r2, votos_r3)
    texto_acuerdo = _texto_acuerdo(catalogo, consenso)

    marca = time.monotonic()
    ronda4, corto = _ronda(
        4, disponibles, catalogo, contexto, {}, ids_validos, pedir, reloj, texto_acuerdo,
    )
    tiempos.append({"etapa": "ronda 4", "segundos": round(time.monotonic() - marca, 2)})
    tiempo_agotado = tiempo_agotado or corto
    hechas.append({"numero": 4, "titulo": "Revisión por rol", "participantes": ronda4})
    ids_rev, aplicados = aplicar_sugerencias(catalogo, consenso.get("ids") or [], ronda4)
    if ids_rev:
        consenso["ids"] = ids_rev
    consenso["cambios_aplicados"] = aplicados
    texto_acuerdo = _texto_acuerdo(catalogo, consenso)

    marca = time.monotonic()
    jefe = _llamar_jefe(
        disponibles, catalogo, contexto, ids_validos, pedir, reloj,
        texto_acuerdo + "\n" + _texto_rondas([hechas[-1]]), reloj_activo,
    )
    tiempos.append({"etapa": "jefe", "segundos": round(time.monotonic() - marca, 2)})
    tiempo_agotado = tiempo_agotado or jefe.get("tiempo_agotado", False)
    hechas.append({"numero": 5, "titulo": "Jefe", "participantes": jefe["participantes"]})

    final = _combinada_final(catalogo, consenso, ronda4, jefe)
    datos_previos = _datos_previos(catalogo, contexto)
    if final["ids"]:
        final["detalle"] = _detalle(catalogo, final["ids"], consenso.get("votos") or {})
        if sin_cuotas:
            final["cuota_total"] = None
            final["valor_esperado"] = None
            final["prob_combinada"] = None
        else:
            ticket = evaluar_ticket(_copiar_selecciones(catalogo, final["ids"]), datos_previos)
            final.update({
                "selecciones": ticket["selecciones"],
                "cuota_total": ticket["cuota_total"],
                "veredicto_mesa": ticket["veredicto"],
                "prob_combinada": ticket["prob_combinada"],
                "valor_esperado": ticket["valor_esperado"],
            })
    else:
        final["detalle"] = []
        final["cuota_total"] = None

    if sin_cuotas:
        normal = {
            "en_rango": False,
            "no_aplica": True,
            "mensaje": "La combinada de cuota 10-12 no aplica en modo sin cuotas.",
            "cuota_total": None,
            "distancia": None,
            "ids": [],
            "metodo": None,
            "veredicto": None,
            "valor_esperado": None,
        }
    else:
        normal = armar_combinada_normal(catalogo, consenso.get("votos_rondas") or {})
    if not sin_cuotas and normal["ids"]:
        ticket = evaluar_ticket(_copiar_selecciones(catalogo, normal["ids"]), datos_previos)
        normal.update({
            "detalle": _detalle(catalogo, normal["ids"], consenso.get("votos") or {}),
            "veredicto": ticket["veredicto"],
            "prob_combinada": ticket["prob_combinada"],
            "valor_esperado": ticket["valor_esperado"],
            "opiniones": ticket["opiniones"],
            "cuota_total": ticket["cuota_total"],
        })
        normal["en_rango"] = _en_rango(normal["cuota_total"])
        normal["mensaje"] = _mensaje_rango(normal["en_rango"], normal["cuota_total"])
        normal["distancia"] = round(_distancia(normal["cuota_total"]), 4)

    quienes = [p["nombre"] for p in ronda3 if p.get("valido")]
    aviso = ""
    if len(quienes) < 2:
        aviso = "DEBATE INCOMPLETO: solo respondió " + (quienes[0] if quienes else "nadie")

    resultado = {
        "activo": True,
        "modo_sin_cuotas": sin_cuotas,
        "debate_simulado": simulado,
        "motivo": "tiempo agotado" if tiempo_agotado else "",
        "tiempo_agotado": tiempo_agotado,
        "aviso": aviso,
        "disponibles": [_ficha(p) for p in disponibles],
        "omitidos": omitidos,
        "rondas": hechas,
        "llamadas": llamadas[0],
        "tiempos": tiempos,
        "consenso": consenso,
        "combinada_final": final,
        "combinada_normal": normal,
    }
    return _tapar_secretos(resultado)


def _texto_rondas(rondas):
    lineas = []
    for ronda in rondas:
        lineas.append(f"Ronda {ronda['numero']} {ronda['titulo']}:")
        for p in ronda["participantes"]:
            if not p.get("valido"):
                lineas.append(f"- {p['nombre']} ({p['rol']}): no respondió")
                continue
            ids = ", ".join(p.get("combinada") or []) or "(vacía)"
            lineas.append(f"- {p['nombre']} ({p['rol']}, {p.get('modelo')}): {ids}")
            for ident, razon in (p.get("razones") or {}).items():
                if ident in (p.get("combinada") or []):
                    lineas.append(f"  {ident}: {_corto(razon, 80)}")
            for arg in p.get("argumentos") or []:
                lineas.append(f"  {arg.get('postura')} {arg.get('id')}: {_corto(arg.get('motivo') or '', 80)}")
            for obj in p.get("objeciones") or []:
                lineas.append(f"  objeción {obj.get('id')}: {_corto(obj.get('motivo') or '', 80)}")
    return "\n".join(lineas)


def _texto_acuerdo(catalogo, consenso):
    por_id = {s["id"]: s for s in catalogo}
    lineas = ["Combinada acordada por mayoría:"]
    if not consenso["ids"]:
        lineas.append("(vacía)")
    for ident in consenso["ids"]:
        s = por_id[ident]
        p = s.get("probabilidad_estimada")
        p_txt = f"{p:.0%}" if isinstance(p, (int, float)) else "sin p"
        lineas.append(f"- {ident} | {s['deporte']} | {s['evento']} | {s['seleccion']} | p={p_txt}")
    if consenso.get("nota_umbral"):
        lineas.append(consenso["nota_umbral"])
    for descarte in consenso.get("descartes") or []:
        lineas.append(f"Fuera {descarte['id']} (p={descarte['p']}): {descarte['motivo']}")
    for extra in consenso.get("relleno") or []:
        lineas.append(f"Suma {extra['id']}: {extra['motivo']}")
    if consenso.get("nota_minimos"):
        lineas.append(consenso["nota_minimos"])
    return "\n".join(lineas)


def _llamar_jefe(disponibles, catalogo, contexto, ids_validos, pedir, reloj, previo, reloj_activo):
    fin = _presupuesto_ronda(5, reloj)
    if fin <= time.monotonic():
        return {"participantes": [], "tiempo_agotado": True}
    anterior = reloj_activo[0]
    reloj_activo[0] = Reloj(limite_abs=fin)
    orden = [p for clave in ("groq", "gemini") for p in disponibles if p["clave"] == clave]
    ficha = None
    try:
        for proveedor in orden:
            if reloj_activo[0].agotado():
                break
            mensajes = _mensajes(proveedor, 5, catalogo, contexto, None, [], previo)
            respuesta = pedir(proveedor, mensajes)
            candidata = _cerrar_respuesta(proveedor, respuesta, ids_validos)
            ficha = candidata
            if candidata.get("valido") and candidata.get("combinada"):
                break
    finally:
        reloj_activo[0] = anterior
    if ficha is None and orden:
        ficha = _ficha_vacia(orden[0], "tiempo agotado")
    if ficha is None:
        return {"participantes": [], "tiempo_agotado": True}
    return {"participantes": [ficha], "tiempo_agotado": ficha.get("error") == "tiempo agotado"}


def _combinada_final(catalogo, consenso, ronda4, jefe):
    ids = list(consenso.get("ids") or [])
    participante = (jefe.get("participantes") or [None])[0] or {}
    if participante.get("valido") and participante.get("combinada"):
        ids = list(participante["combinada"])
    if not ids and catalogo:
        ids = [s["id"] for s in catalogo[:8]]
    comentario = participante.get("comentario_riesgo") or participante.get("motivo") or ""
    prod = _producto_conocido(catalogo, ids) if ids else None
    return {
        "ids": ids,
        "probabilidad_conjunta": prod,
        "cuota_informativa": _cuota_producto(catalogo, ids) if ids else None,
        "comentario_riesgo": comentario,
        "modelo_jefe": participante.get("modelo"),
        "cambios_aplicados": consenso.get("cambios_aplicados") or [],
        "sin_modelo": [s["id"] for s in catalogo if _probabilidad(s) is None and s["id"] in ids],
        "nota_umbral": consenso.get("nota_umbral") or "",
        "nota_minimos": consenso.get("nota_minimos") or "",
    }


def _producto_conocido(catalogo, ids):
    por_id = {s["id"]: s for s in catalogo}
    prod = 1.0
    for ident in ids:
        p = por_id.get(ident, {}).get("probabilidad_estimada")
        if not isinstance(p, (int, float)) or isinstance(p, bool):
            return None
        prod *= float(p)
    return prod


def _datos_previos(catalogo, contexto):
    datos = contexto.get("datos") or {}
    salida = {}
    for s in catalogo:
        previo = datos.get(s["indice"])
        if isinstance(previo, dict):
            salida[s["id"]] = previo
    return salida


def _cerrar_ticket(catalogo, ids, votos, nota, datos_previos=None):
    ticket = evaluar_ticket(_copiar_selecciones(catalogo, ids), datos_previos)
    ticket["detalle"] = _detalle(catalogo, ids, votos)
    ticket["ids"] = list(ids)
    ticket["nota_minimos"] = nota
    return ticket


def _es_sobrecarga(codigo):
    """429 o 5xx: el modelo no pudo atender. 503 entra aquí."""
    return codigo == 429 or codigo >= 500


def _es_modelo_gratis(modelo):
    texto = str(modelo or "")
    return texto == "openrouter/free" or texto.endswith(":free")


def _cabe_reintento_gemini(reloj):
    if reloj is None:
        return True
    return reloj.queda() >= config.ESPERA_REINTENTO_GEMINI + 1


def _ejecutar_con_reloj(transporte, copia, mensajes, segundos):
    """El intento no pasa de `segundos` de reloj, aunque el socket siga abierto."""
    caja = {}

    def trabajo():
        try:
            caja["texto"] = transporte(copia, mensajes)
        except Exception as exc:
            caja["error"] = exc

    hilo = threading.Thread(target=trabajo, daemon=True)
    hilo.start()
    hilo.join(max(0.05, segundos))
    if hilo.is_alive():
        raise TimeoutError("tiempo de intento")
    if "error" in caja:
        raise caja["error"]
    return caja.get("texto")


def _anotar_llamada(llamadas, candado):
    if candado is None:
        llamadas[0] += 1
        return
    with candado:
        llamadas[0] += 1


def _pedir_con_respaldo(proveedor, mensajes, transporte, espera, llamadas, ids_validos=None,
                        reloj=None, candado=None):
    """Cada modelo se prueba en orden.

    401 y 403 saltan el proveedor. 429 y 5xx se reintentan una vez y siguen.
    El resto de los 4xx (400, 404, 413, …) pasa al siguiente sin reintentar.
    Si el texto no trae el JSON de la combinada, también sigue el siguiente.
    Antes de un modelo de reserva, si el presupuesto se acabó, se para.
    """
    modelos = _lista_modelos(proveedor.get("modelos") or proveedor.get("modelo"))
    intentados = []
    errores = []
    ultimo = "sin modelos configurados" if not modelos else "sin respuesta"

    def anotar(modelo_id, error, cuerpo=""):
        nonlocal ultimo
        ultimo = error
        errores.append({"modelo": modelo_id, "error": error, "cuerpo": cuerpo})

    for indice, modelo in enumerate(modelos):
        if reloj is not None and reloj.agotado():
            anotar(modelo, "tiempo agotado")
            break
        # El de reserva no arranca si no da tiempo a una llamada corta.
        if indice > 0 and reloj is not None and reloj.queda() < config.TIEMPO_MIN_RESPALDO:
            anotar(modelo, "tiempo agotado")
            break
        intento = 0
        while intento < 2:
            if reloj is not None and reloj.agotado():
                anotar(modelo, "tiempo agotado")
                break
            intento += 1
            _anotar_llamada(llamadas, candado)
            intentados.append(modelo)
            copia = dict(proveedor)
            copia["modelo"] = modelo
            tope_intento = config.TIMEOUT_INTENTO_IA
            if proveedor.get("clave") == "openrouter":
                tope_intento = config.TIMEOUT_INTENTO_OPENROUTER
            if reloj is not None:
                copia["timeout"] = reloj.timeout_llamada(tope_intento)
            else:
                copia["timeout"] = tope_intento
            try:
                texto = _ejecutar_con_reloj(transporte, copia, mensajes, copia.get("timeout") or config.TIMEOUT_INTENTO_IA)
            except urllib.error.HTTPError as e:
                cuerpo = _texto_error_http(e)
                anotar(modelo, f"HTTP {e.code}", cuerpo)
                if e.code in (401, 403):
                    return _fallo(ultimo, intentados, errores)
                if e.code == 429 and _es_modelo_gratis(modelo):
                    break
                if proveedor.get("clave") == "gemini" and e.code == 503:
                    if intento == 1 and indice == 0 and _cabe_reintento_gemini(reloj):
                        time.sleep(config.ESPERA_REINTENTO_GEMINI)
                        continue
                    break
                if _es_sobrecarga(e.code) and intento == 1 and indice == 0:
                    if reloj is not None and reloj.queda() < config.TIEMPO_MIN_RESPALDO:
                        anotar(modelo, "tiempo agotado")
                        break
                    pausa = espera if reloj is None else min(espera, max(0.0, reloj.queda()))
                    time.sleep(pausa)
                    continue
                break
            except TimeoutError:
                anotar(modelo, "tiempo de intento")
                break
            except (urllib.error.URLError, OSError, ValueError):
                anotar(modelo, "error de red")
                if intento == 1 and indice == 0:
                    if reloj is not None and reloj.queda() < config.TIEMPO_MIN_RESPALDO:
                        anotar(modelo, "tiempo agotado")
                        break
                    time.sleep(espera if reloj is None else min(espera, max(0.0, reloj.queda())))
                    continue
                break

            if not isinstance(texto, str) or not texto.strip():
                anotar(modelo, "respuesta vacía")
                break
            if ids_validos is not None and interpretar_respuesta(texto, ids_validos) is None:
                anotar(modelo, "JSON inválido")
                break
            return {
                "ok": True,
                "texto": texto,
                "modelo": modelo,
                "intentados": intentados,
                "errores": errores,
            }
        if ultimo == "tiempo agotado":
            break

    return _fallo(ultimo, intentados, errores)


def _fallo(error, intentados, errores=None):
    return {
        "ok": False,
        "error": error,
        "modelo": None,
        "intentados": intentados,
        "errores": errores or [],
    }


def _ficha_vacia(proveedor, error=None):
    ficha = _ficha(proveedor)
    ficha["valido"] = False
    ficha["error"] = error
    ficha["combinada"] = None
    ficha["razones"] = {}
    ficha["argumentos"] = []
    ficha["nota_minimos"] = ""
    ficha["ids_ignorados"] = []
    ficha["texto"] = ""
    ficha["modelos_intentados"] = []
    ficha["errores"] = []
    ficha["modelo"] = None
    return ficha


def _cerrar_respuesta(proveedor, respuesta, ids_validos):
    ficha = _ficha_vacia(proveedor, None if respuesta.get("ok") else respuesta.get("error"))
    ficha["modelos_intentados"] = list(respuesta.get("intentados") or [])
    ficha["errores"] = list(respuesta.get("errores") or [])
    ficha["modelo"] = respuesta.get("modelo") if respuesta.get("ok") else None
    if not respuesta.get("ok"):
        return ficha
    texto = respuesta["texto"]
    ficha["texto"] = texto if len(texto) <= _TOPE_TEXTO else texto[:_TOPE_TEXTO] + "..."
    interpretada = interpretar_respuesta(texto, ids_validos)
    if interpretada is None:
        ficha["error"] = "JSON inválido"
        return ficha
    ficha.update(interpretada)
    ficha["valido"] = True
    ficha["modelo"] = respuesta.get("modelo")
    return ficha


def _presupuesto_ronda(numero, reloj):
    topes = {
        1: config.TIEMPO_RONDA_1,
        2: config.TIEMPO_RONDA_2,
        3: config.TIEMPO_RONDA_3,
        4: config.TIEMPO_RONDA_4,
        5: config.TIEMPO_JEFE,
    }
    fin = time.monotonic() + topes.get(numero, config.TIEMPO_RONDA_1)
    if reloj is not None:
        fin = min(fin, reloj._fin)
    return fin


def _ronda(numero, disponibles, catalogo, contexto, propias, ids_validos, pedir, reloj, extra=""):
    """Los proveedores hablan a la vez. La ronda no espera hilos tardíos."""
    fin = _presupuesto_ronda(numero, reloj)
    if fin <= time.monotonic():
        return [_ficha_vacia(p, "tiempo agotado") for p in disponibles], True

    participantes = [None] * len(disponibles)
    candado_ronda = threading.Lock()

    def trabajo(indice, proveedor):
        propia = propias.get(proveedor["clave"]) if numero == 2 else None
        ajenas = []
        if numero == 2:
            ajenas = [propias[p["clave"]] for p in disponibles
                      if p["clave"] != proveedor["clave"] and p["clave"] in propias]
        mensajes = _mensajes(proveedor, numero, catalogo, contexto, propia, ajenas, extra)
        respuesta = pedir(proveedor, mensajes)
        ficha = _cerrar_respuesta(proveedor, respuesta, ids_validos)
        with candado_ronda:
            if time.monotonic() <= fin:
                participantes[indice] = ficha

    hilos = []
    for indice, proveedor in enumerate(disponibles):
        hilo = threading.Thread(
            target=trabajo, args=(indice, proveedor),
            name=f"debate-{proveedor['clave']}", daemon=True,
        )
        hilo.start()
        hilos.append(hilo)
    for hilo in hilos:
        queda = fin - time.monotonic()
        if queda <= 0:
            break
        hilo.join(queda)
    with candado_ronda:
        for indice, proveedor in enumerate(disponibles):
            if participantes[indice] is None:
                participantes[indice] = _ficha_vacia(proveedor, "tiempo agotado")
    agotado = any(p.get("error") == "tiempo agotado" for p in participantes)
    return participantes, agotado


def _valor_negativo(participante, ident):
    textos = []
    razon = (participante.get("razones") or {}).get(ident)
    if isinstance(razon, str):
        textos.append(razon)
    for arg in participante.get("argumentos") or []:
        if isinstance(arg, dict) and str(arg.get("id")) == ident and isinstance(arg.get("motivo"), str):
            textos.append(arg["motivo"])
    for texto in textos:
        limpio = normalizar(texto)
        if "valor negativo" in limpio or "negative value" in limpio:
            return True
    return False


def _contar_votos(participantes, catalogo, sin_cuotas=False):
    votos = {s["id"]: 0 for s in catalogo}
    for p in participantes:
        if not p.get("valido"):
            continue
        for ident in _combinada_contada(p, catalogo, sin_cuotas):
            if ident in votos:
                votos[ident] += 1
    return votos


def _sumar_votos(*mapas):
    claves = set()
    for mapa in mapas:
        claves.update(mapa)
    return {clave: sum(mapa.get(clave, 0) for mapa in mapas) for clave in claves}


def _combinada_contada(participante, catalogo, sin_cuotas=False):
    """No cuenta un pick que el propio modelo marca con valor negativo, ni el exceso del tope."""
    deporte = {s["id"]: s["deporte_clave"] for s in catalogo}
    n_f = n_b = 0
    utiles = []
    for ident in participante.get("combinada") or []:
        if not sin_cuotas and _valor_negativo(participante, ident):
            continue
        clave = deporte.get(ident)
        if clave == "futbol":
            if n_f >= config.MIN_FUTBOL:
                continue
            n_f += 1
        elif clave == "baloncesto":
            if n_b >= config.MIN_BASQUET:
                continue
            n_b += 1
        utiles.append(ident)
    return utiles


def _quienes_respondieron(ronda1, ronda2):
    previas = {p["clave"]: p for p in ronda1}
    nombres = []
    for p in ronda2:
        if p.get("valido"):
            nombres.append(p["nombre"])
            continue
        if p.get("error") == "tiempo agotado":
            previa = previas.get(p["clave"])
            if previa and previa.get("valido"):
                nombres.append(p["nombre"])
    return nombres


def _aviso_incompleto(ronda1, ronda2):
    nombres = _quienes_respondieron(ronda1, ronda2)
    if len(nombres) >= 2:
        return ""
    quien = nombres[0] if nombres else "nadie"
    return f"DEBATE INCOMPLETO: solo respondió {quien}"


def _listas_para_consenso(ronda1, ronda2, catalogo):
    """La ronda 2 manda. Si el tiempo la cortó, vale la respuesta de la ronda 1."""
    previas = {p["clave"]: p for p in ronda1}
    listas = []
    for p in ronda2:
        if p.get("valido"):
            listas.append(_combinada_contada(p, catalogo))
            continue
        if p.get("error") == "tiempo agotado":
            previa = previas.get(p["clave"])
            if previa and previa.get("valido"):
                listas.append(_combinada_contada(previa, catalogo))
    return listas


def _resumen_para_otros(participante):
    """Lo que los demás pueden ver. Si no respondió, no se le inventa texto."""
    base = {
        "modelo": participante["nombre"],
        "rol": participante["rol"],
    }
    if not participante.get("valido"):
        base["respondio"] = False
        base["nota"] = "No entregó una combinada válida en esta ronda."
        return base
    base.update({
        "respondio": True,
        "combinada": participante["combinada"],
        "razones": participante["razones"],
        "nota_minimos": participante["nota_minimos"],
        "argumentos": participante["argumentos"],
    })
    return base


def _inactivo(motivo, omitidos, disponibles=None):
    return {
        "activo": False,
        "debate_simulado": _modo_simulado(),
        "motivo": motivo,
        "disponibles": disponibles or [],
        "omitidos": omitidos,
        "rondas": [],
        "consenso": None,
        "combinada_grande": None,
        "combinada_normal": None,
        "llamadas": 0,
        "tiempo_agotado": False,
    }


def hacer_transporte_simulado(catalogo):
    """Respuestas fijas para probar el flujo sin red ni claves."""
    ronda1 = {}
    candado = threading.Lock()

    def transporte(proveedor, mensajes):
        texto = mensajes[-1]["content"] if mensajes else ""
        ronda = 1
        for n in (5, 4, 3, 2, 1):
            if f"RONDA {n}" in texto:
                ronda = n
                break
        with candado:
            ids = _proponer_simulado(proveedor["clave"], catalogo, ronda, ronda1)
            if ronda == 1:
                ronda1[proveedor["clave"]] = ids
            texto_json = json.dumps(
                _empaquetar_simulado(proveedor["clave"], ids, catalogo, ronda, dict(ronda1)),
                ensure_ascii=False,
            )
        return texto_json

    return transporte


def _proponer_simulado(clave, catalogo, ronda, ronda1):
    fut = _mejor([s for s in catalogo if s["deporte_clave"] == "futbol"])
    bas = _mejor([s for s in catalogo if s["deporte_clave"] == "baloncesto"])
    otros = _mejor([s for s in catalogo if s["deporte_clave"] not in ("futbol", "baloncesto")])

    def tomar(lista, minimo):
        if len(lista) <= minimo:
            return list(lista)
        return list(lista[:minimo])

    if clave == "gemini":
        ids = [s["id"] for s in fut]
        ids += [s["id"] for s in tomar(bas, config.MIN_BASQUET)]
        if otros:
            ids.append(otros[0]["id"])
    elif clave == "groq":
        ids = [s["id"] for s in bas]
        ids += [s["id"] for s in tomar(fut, config.MIN_FUTBOL)]
    else:
        ids = [s["id"] for s in tomar(fut, config.MIN_FUTBOL)]
        ids += [s["id"] for s in tomar(bas, config.MIN_BASQUET)]
        for s in otros:
            if s["valor_modelador"] is not None and s["valor_modelador"] >= 0:
                ids.append(s["id"])

    ids = _unicos(ids)
    if ronda == 2 and clave == "gemini":
        apoyo = {}
        for otra, lista in ronda1.items():
            if otra == clave:
                continue
            for ident in lista:
                apoyo[ident] = apoyo.get(ident, 0) + 1
        por_id = {s["id"]: s for s in catalogo}
        ids = [
            ident for ident in ids
            if por_id[ident]["deporte_clave"] in ("futbol", "baloncesto") or apoyo.get(ident, 0) > 0
        ]
    return ids


def _empaquetar_simulado(clave, ids, catalogo, ronda, ronda1):
    rol = _rol(clave)
    por_id = {s["id"]: s for s in catalogo}
    razones = {}
    for ident in ids:
        deporte = por_id[ident]["deporte_clave"]
        if rol["nombre"] == "El Escéptico":
            razones[ident] = "La dejo: los datos de la mesa no muestran un riesgo que la saque."
        elif deporte == "futbol":
            razones[ident] = "Fútbol: entra con los datos ya calculados por la mesa."
        elif deporte == "baloncesto":
            razones[ident] = "Básquet: entra con los datos ya calculados por la mesa."
        else:
            razones[ident] = "Entra con los datos ya calculados por la mesa, sin cifras nuevas."

    argumentos = []
    if ronda == 2:
        vistos = set()
        for otra, lista in ronda1.items():
            if otra == clave:
                continue
            for ident in lista:
                if ident in vistos or ident not in por_id:
                    continue
                vistos.add(ident)
                if ident in ids:
                    argumentos.append({
                        "id": ident,
                        "postura": "de_acuerdo",
                        "motivo": f"Coincide con {_rol(otra)['nombre']}.",
                    })
                else:
                    motivo = "No entra en mi combinada revisada."
                    if rol["nombre"] == "El Escéptico":
                        motivo = "Riesgo: el dato de la mesa no sostiene este pick. Solo advierto, no veto."
                    argumentos.append({"id": ident, "postura": "en_desacuerdo", "motivo": motivo})

    salida = {
        "combinada": ids,
        "razones": razones,
        "nota_minimos": "",
        "argumentos": argumentos,
        "probabilidad_conjunta": _producto_conocido(catalogo, ids),
    }
    if ronda == 4 and rol["nombre"] == "El Escéptico" and len(catalogo) >= 2 and ids:
        otro = next((s["id"] for s in catalogo if s["id"] not in ids), None)
        if otro:
            salida["cambios"] = [{
                "quitar": ids[-1],
                "poner": otro,
                "motivo": "Cambio sugerido: otro pick de la lista, sin vetar.",
            }]
    if ronda == 5:
        salida["combinada"] = [s["id"] for s in catalogo] or ids
        salida["comentario_riesgo"] = "Riesgo corto: la combinada sale de los picks más votados."
        salida.pop("veredicto", None)
    return salida


def _mejor(lista):
    return sorted(lista, key=lambda s: (
        -_valor_orden(s),
        -(s["probabilidad_estimada"] if s["probabilidad_estimada"] is not None else -1e9),
        s["id"],
    ))


def _unicos(ids):
    vistos = []
    for ident in ids:
        if ident not in vistos:
            vistos.append(ident)
    return vistos


def mostrar_debate(debate):
    if not debate:
        return
    print("\n========== DEBATE DE LA MESA ==========")
    if debate.get("debate_simulado"):
        print("Debate simulado (DEBATE_SIMULADO=1): respuestas de prueba, sin red.")
    if debate.get("tiempo_agotado"):
        print("tiempo agotado")
    if debate.get("aviso"):
        print(debate["aviso"])
    if not debate.get("activo"):
        print(debate.get("motivo") or "Debate omitido.")
        _imprimir_participantes(debate)
        print("Se mantiene el análisis de la mesa, sin combinada del debate.")
        return

    _imprimir_participantes(debate)
    for ronda in debate.get("rondas") or []:
        print(f"\n--- Ronda {ronda['numero']}: {ronda['titulo']} ---")
        for p in ronda.get("participantes") or []:
            _imprimir_participante(p)

    consenso = debate.get("consenso") or {}
    print("\n--- Acuerdo por mayoría ---")
    votos = consenso.get("votos") or {}
    if votos:
        texto = ", ".join(f"{ident}={votos[ident]}" for ident in votos)
        print(f"Votos de la ronda 3: {texto}")
    print(f"Mayoría: {', '.join(consenso.get('por_mayoria') or []) or 'ninguna'}")
    if consenso.get("nota_umbral"):
        print(consenso["nota_umbral"])
    for descarte in consenso.get("descartes") or []:
        print(f"Fuera {descarte['id']} (p={descarte['p']}): {descarte['motivo']}")
    for extra in consenso.get("relleno") or []:
        print(f"Suma {extra['id']}: {extra['motivo']}")
    if consenso.get("nota_minimos"):
        print(consenso["nota_minimos"])
    if consenso.get("probabilidad_conjunta") is not None:
        print(f"Probabilidad conjunta (información): {consenso['probabilidad_conjunta']:.2%}")
    if consenso.get("cuota_informativa") is not None:
        print(f"Cuota total (información): {consenso['cuota_informativa']:.2f}")

    final = debate.get("combinada_final") or {}
    print("\n========== COMBINADA FINAL ==========")
    if final.get("modelo_jefe"):
        print(f"Jefe: {final['modelo_jefe']}")
    if final.get("comentario_riesgo"):
        print(final["comentario_riesgo"])
    for cam in final.get("cambios_aplicados") or []:
        print(f"Cambio: {cam.get('quitar')} por {cam.get('poner')}")
    _imprimir_boleto(final)
    if final.get("probabilidad_conjunta") is not None:
        print(f"Probabilidad conjunta (modelador): {final['probabilidad_conjunta']:.2%}")
    elif final.get("ids"):
        print("Probabilidad conjunta (modelador): sin dato")

    normal = debate.get("combinada_normal") or {}
    print("\n========== COMBINADA NORMAL ==========")
    if normal.get("mensaje"):
        print(normal["mensaje"])
    else:
        print("No se armó la combinada normal.")
    _imprimir_boleto(normal)


def _imprimir_participantes(debate):
    print("Participan:")
    disponibles = debate.get("disponibles") or []
    if not disponibles:
        print("  - ninguno")
    for p in disponibles:
        modelos = ", ".join(p.get("modelos") or [p.get("modelo") or ""])
        print(f"  - {p['nombre']} — {p['rol']} ({modelos})")
    omitidos = debate.get("omitidos") or []
    if omitidos:
        print("No participan:")
        for p in omitidos:
            print(f"  - {p['nombre']} — {p['rol']}: {p.get('motivo', 'omitido')}")


def _imprimir_participante(p):
    print(f"\n{p['nombre']} ({p['rol']}):")
    intentados = p.get("modelos_intentados") or []
    if p.get("valido"):
        print(f"  Respondió: {p.get('modelo')}.")
        if len(intentados) > 1:
            print("  Intentos:", ", ".join(intentados))
    elif p.get("modelo"):
        print(f"  {p['modelo']} contestó, pero no se usa ({p.get('error') or 'JSON inválido'}).")
    else:
        print(f"  No respondió en esta ronda ({p.get('error') or 'sin respuesta'}).")
        if intentados:
            print("  Se probó:", ", ".join(intentados))
    for err in p.get("errores") or []:
        if err.get("cuerpo"):
            print(f"  {err.get('modelo')} {err.get('error')}: {err.get('cuerpo')}")
    if not p.get("valido"):
        return
    ids = p.get("combinada") or []
    print("  Combinada:", ", ".join(ids) if ids else "(vacía)")
    for ident in ids:
        razon = (p.get("razones") or {}).get(ident)
        if razon:
            print(f"  - {ident}: {razon}")
    if p.get("nota_minimos"):
        print("  Nota de mínimos:", p["nota_minimos"])
    if p.get("ids_ignorados"):
        print("  Ids ignorados (no están en la entrada):", ", ".join(p["ids_ignorados"]))
    for arg in p.get("argumentos") or []:
        postura = "De acuerdo" if arg.get("postura") == "de_acuerdo" else "En desacuerdo"
        print(f"  {postura} con {arg.get('id')}: {arg.get('motivo')}")


def _imprimir_boleto(boleto):
    detalle = boleto.get("detalle") or []
    if not detalle:
        print("Sin selecciones.")
        return
    for n, s in enumerate(detalle, 1):
        valor = s.get("valor_modelador")
        valor_txt = f"{valor:+.2%}" if isinstance(valor, (int, float)) else "sin dato"
        marca = " sin modelo" if s.get("sin_modelo") or s.get("probabilidad_estimada") is None else ""
        cuota = s.get("cuota")
        if isinstance(cuota, (int, float)) and not isinstance(cuota, bool):
            cuota_txt = f"{cuota:.2f}"
        else:
            cuota_txt = "sin cuota"
        print(
            f"{n}. [{s['id']}] {s['deporte']} — {s['partido']} — {s['pick']} "
            f"@ {cuota_txt}  votos {s.get('votos', 0)}  valor {valor_txt}{marca}"
        )
    if isinstance(boleto.get("cuota_total"), (int, float)) and not isinstance(boleto.get("cuota_total"), bool):
        print(f"Cuota combinada: {boleto['cuota_total']:.2f}")
    elif boleto.get("detalle"):
        print("Cuota combinada: sin cuota")
    if boleto.get("veredicto"):
        print(f"Veredicto del Jefe: {boleto['veredicto']}")
    if boleto.get("prob_combinada") is not None:
        print(f"Probabilidad estimada: {boleto['prob_combinada']:.2%}")
    if boleto.get("valor_esperado") is not None:
        print(f"Valor esperado estimado: {boleto['valor_esperado']:+.2%}")

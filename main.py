import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from config import (ARCHIVO_ENTRADA, ARCHIVO_HISTORIAL, CARPETA_INFORMES, ESPECIALISTAS,
                    NOMBRE_MESA, STAKE_SIMULADO, TIEMPO_MAX_TOTAL, USAR_DEBATE_IA, USAR_ESPN,
                    ZONA_HORARIA)
from debate.debate_ia import Reloj, ejecutar_debate, mostrar_debate
from especialistas.director import Director
from fuentes import obtener_datos
from fuentes.espn import completar_desde_espn
from utilidades import a_fecha, a_numero

CAMPOS = ["deporte", "evento", "fecha", "mercado", "seleccion", "cuota"]


def pide_sin_cuotas(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    return "--sin-cuotas" in argv


def alguna_cuota(datos):
    selecciones = datos.get("selecciones") if isinstance(datos, dict) else None
    if not isinstance(selecciones, list):
        return False
    for sel in selecciones:
        if not isinstance(sel, dict):
            continue
        valor = sel.get("cuota")
        if valor is None:
            continue
        if isinstance(valor, str) and not valor.strip():
            continue
        return True
    return False


def modo_sin_cuotas(datos, argv=None):
    """Sin cuotas si se pide por CLI o si ninguna selección trae cuota."""
    return pide_sin_cuotas(argv) or not alguna_cuota(datos)


def ruta_entrada(argv=None):
    """CLI, luego COMBINADA_ENTRADA, luego el archivo del proyecto."""
    if argv is None:
        argv = sys.argv[1:]
    for arg in argv:
        if arg and not arg.startswith("-"):
            return Path(arg)
    entorno = os.environ.get("COMBINADA_ENTRADA", "").strip()
    if entorno:
        return Path(entorno)
    return ARCHIVO_ENTRADA


def cargar_combinada(ruta=None):
    ruta = ruta or ruta_entrada()
    if not ruta.exists():
        print(f"\nNo existe {ruta}.")
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"El JSON está mal escrito (línea {e.lineno}, columna {e.colno}): {e.msg}")
    except OSError as e:
        print(f"No se pudo leer el archivo: {e}")
    return None


def validar_combinada(datos, sin_cuotas=False):
    errores, avisos = [], []
    campos = [c for c in CAMPOS if not (sin_cuotas and c == "cuota")]

    if not isinstance(datos, dict):
        return ["El archivo debe ser un objeto JSON con la clave 'selecciones'."], avisos

    selecciones = datos.get("selecciones")
    if not isinstance(selecciones, list) or not selecciones:
        return ["La combinada no contiene selecciones."], avisos

    hoy = datetime.now(ZONA_HORARIA).date()

    for n, sel in enumerate(selecciones, 1):
        if not isinstance(sel, dict):
            errores.append(f"Selección {n}: no tiene el formato de una selección.")
            continue

        for campo in campos:
            valor = sel.get(campo)
            if valor is None or (isinstance(valor, str) and not valor.strip()):
                errores.append(f"Selección {n}: falta '{campo}' o está vacío.")

        if sel.get("cuota") is not None:
            cuota = a_numero(sel["cuota"])
            if cuota is None:
                errores.append(f"Selección {n}: la cuota no es un número.")
            elif cuota <= 1:
                errores.append(f"Selección {n}: la cuota debe ser mayor que 1.")
            else:
                sel["cuota"] = cuota

        if sel.get("fecha"):
            fecha = a_fecha(sel["fecha"])
            if fecha is None:
                errores.append(f"Selección {n}: fecha inválida (usa AAAA-MM-DD o AAAA-MM-DD HH:MM).")
            elif fecha.date() < hoy:
                avisos.append(f"Selección {n}: la fecha ya pasó.")

    return errores, avisos


def mostrar_informe(contexto):
    print("\n========== INFORME DE LA MESA ==========")
    for op in contexto["opiniones"]:
        marca = " [ESTIMADO]" if op.estimado else ""
        print(f"\n{op.nombre}{marca}: {op.resumen}")
        for nota in op.notas:
            print("  -", nota)
        for nivel, texto in op.advertencias:
            print(f"  ! [{nivel.upper()}] {texto}")
        if op.fuentes:
            print("  Fuentes:", ", ".join(sorted(set(op.fuentes))))

    if contexto.get("modo_sin_cuotas") or not isinstance(contexto.get("cuota_total"), (int, float)):
        print("\nCuota combinada: sin cuota")
    else:
        print(f"\nCuota combinada: {contexto['cuota_total']:.2f}")
    print(f"VEREDICTO: {contexto['veredicto']}")


def datos_para_informe(datos):
    """Copia en memoria de las fichas usadas (archivo o ESPN), para el informe."""
    filas = []
    for indice in sorted(datos):
        registro = datos[indice]
        if not isinstance(registro, dict):
            continue
        filas.append({
            "indice": indice,
            "origen": registro.get("origen", "datos_verificados"),
            "evento": registro.get("evento"),
            "seleccion": registro.get("seleccion"),
            "fuente": registro.get("fuente"),
            "aciertos": list(registro.get("aciertos") or []),
            "enfrentamientos": list(registro.get("enfrentamientos") or []),
        })
    return filas


def guardar_informe(combinada, contexto, datos):
    CARPETA_INFORMES.mkdir(parents=True, exist_ok=True)
    ahora = datetime.now(ZONA_HORARIA)
    informe = {
        "mesa": NOMBRE_MESA,
        "fecha": ahora.isoformat(timespec="seconds"),
        "modo": "analisis",
        "combinada": combinada,
        "modo_sin_cuotas": bool(contexto.get("modo_sin_cuotas")),
        "cuota_total": (
            None if not isinstance(contexto.get("cuota_total"), (int, float))
            or isinstance(contexto.get("cuota_total"), bool)
            else round(contexto["cuota_total"], 4)
        ),
        "prob_combinada_estimada": contexto.get("prob_combinada"),
        "valor_esperado_estimado": contexto.get("valor_esperado"),
        "veredicto": contexto["veredicto"],
        "datos": datos_para_informe(datos),
        "opiniones": [op.a_dict() for op in contexto["opiniones"]],
        "tiempos": contexto.get("tiempos") or [],
    }
    if contexto.get("debate") is not None:
        informe["debate"] = contexto["debate"]
    ruta = CARPETA_INFORMES / f"informe_{ahora:%Y%m%d_%H%M%S}.json"
    ruta.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta, informe


def anotar_historial(informe, ruta):
    ARCHIVO_HISTORIAL.parent.mkdir(parents=True, exist_ok=True)
    historial = []
    if ARCHIVO_HISTORIAL.exists():
        try:
            historial = json.loads(ARCHIVO_HISTORIAL.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print("historial.json está dañado; no lo toco para no perder datos.")
            return
    fila = {
        "fecha": informe["fecha"],
        "informe": ruta.name,
        "cuota_total": informe["cuota_total"],
        "veredicto": informe["veredicto"],
        "stake_simulado": STAKE_SIMULADO,
        "resultado": None,   # complétalo cuando termine: "ganada" o "perdida"
    }
    debate = informe.get("debate") or {}
    if debate.get("activo"):
        final = debate.get("combinada_final") or {}
        normal = debate.get("combinada_normal") or {}
        fila["veredicto_jefe"] = final.get("veredicto_jefe")
        fila["cuota_final"] = final.get("cuota_total")
        fila["veredicto_normal"] = normal.get("veredicto")
        fila["cuota_normal"] = normal.get("cuota_total")
        fila["normal_en_rango"] = normal.get("en_rango")
    historial.append(fila)
    ARCHIVO_HISTORIAL.write_text(json.dumps(historial, ensure_ascii=False, indent=2), encoding="utf-8")


def _etapa(tiempos, nombre, inicio):
    segundos = round(time.monotonic() - inicio, 2)
    tiempos.append({"etapa": nombre, "segundos": segundos})
    print(f"Etapa {nombre}: {segundos:.1f} s")
    return time.monotonic()


def iniciar_mesa():
    inicio = time.monotonic()
    try:
        return _correr_mesa(inicio)
    finally:
        print(f"\nTiempo total: {time.monotonic() - inicio:.1f} s")


def _correr_mesa(inicio):
    import config as configuracion
    presupuesto = Reloj(limite_abs=inicio + TIEMPO_MAX_TOTAL)
    configuracion.SEGUNDOS_RESTANTES = presupuesto.queda
    tiempos = []
    marca = time.monotonic()
    print("=" * 45)
    print(NOMBRE_MESA)
    print("=" * 45)
    print("\nEspecialistas:")
    for n, rol in enumerate(ESPECIALISTAS.values(), 1):
        print(f"{n}. {rol}")

    combinada = cargar_combinada()
    if combinada is None:
        return 1

    sin_cuotas = modo_sin_cuotas(combinada)
    if sin_cuotas:
        print("\nModo sin cuotas: no se calculan cuota total, probabilidad implícita ni valor esperado.")
    errores, avisos = validar_combinada(combinada, sin_cuotas=sin_cuotas)
    if errores:
        print("\nERRORES EN LA COMBINADA:")
        for e in errores:
            print("-", e)
        return 1
    if avisos:
        print("\nAVISOS:")
        for a in avisos:
            print("-", a)

    marca = _etapa(tiempos, "carga", marca)
    datos = obtener_datos(combinada["selecciones"])
    if USAR_ESPN and not presupuesto.agotado():
        completar_desde_espn(combinada["selecciones"], datos, presupuesto)
    elif USAR_ESPN:
        print("ESPN: tiempo agotado")
    marca = _etapa(tiempos, "espn", marca)
    if presupuesto.agotado():
        print("tiempo agotado")
    contexto = Director().ejecutar(combinada, datos, modo_sin_cuotas=sin_cuotas)
    marca = _etapa(tiempos, "mesa", marca)
    if not USAR_DEBATE_IA:
        contexto["debate"] = {
            "activo": False,
            "motivo": "USAR_DEBATE_IA está desactivado.",
            "omitidos": [],
            "disponibles": [],
        }
    elif presupuesto.agotado():
        contexto["debate"] = {
            "activo": False,
            "motivo": "tiempo agotado",
            "tiempo_agotado": True,
            "omitidos": [],
            "disponibles": [],
        }
    else:
        contexto["debate"] = ejecutar_debate(combinada, contexto, presupuesto=presupuesto)
    marca = _etapa(tiempos, "debate", marca)
    contexto["tiempos"] = tiempos
    debate = contexto.get("debate") or {}
    for fila in debate.get("tiempos") or []:
        print(f"Etapa debate/{fila['etapa']}: {fila['segundos']:.1f} s")

    mostrar_informe(contexto)
    mostrar_debate(contexto.get("debate"))
    ruta, informe = guardar_informe(combinada, contexto, datos)
    anotar_historial(informe, ruta)
    print(f"\nInforme guardado en {ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(iniciar_mesa())

import json

from config import ARCHIVO_DATOS_VERIFICADOS, EXIGIR_DATOS_VERIFICABLES
from utilidades import normalizar


def obtener_datos(selecciones):
    """Devuelve {índice de selección: datos} solo para las selecciones que tienen
    datos verificados en fuentes/datos_verificados.json."""
    if not ARCHIVO_DATOS_VERIFICADOS.exists():
        return {}

    try:
        registros = json.loads(ARCHIVO_DATOS_VERIFICADOS.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        print(f"No se pudieron leer los datos verificados: {e}")
        return {}

    if not isinstance(registros, list):
        print("datos_verificados.json debe ser una lista.")
        return {}

    resultado = {}
    for i, s in enumerate(selecciones):
        for r in registros:
            if not isinstance(r, dict):
                continue
            if EXIGIR_DATOS_VERIFICABLES and not str(r.get("fuente", "")).strip():
                continue
            if (normalizar(r.get("evento", "")) == normalizar(s["evento"])
                    and normalizar(r.get("seleccion", "")) == normalizar(s["seleccion"])):
                resultado[i] = r
                break
    return resultado

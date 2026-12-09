import json
import sys
from datetime import datetime
from pathlib import Path

NOMBRE_MESA = "MESA CEO BETTING"
ARCHIVO = Path(__file__).resolve().parent / "combinada.json"

CAMPOS = ["deporte", "evento", "fecha", "mercado", "seleccion", "cuota"]
ETIQUETAS = {
    "deporte": "Deporte", "evento": "Evento", "fecha": "Fecha",
    "mercado": "Mercado", "seleccion": "Selección", "cuota": "Cuota",
}

ESPECIALISTAS = [
    "Jefe de mesa",
    "Estadístico general",
    "Especialista de fútbol",
    "Especialista de tenis",
    "Especialista de baloncesto",
    "Analista de mercados",
    "Investigador histórico",
    "Modelador matemático",
    "El escéptico",
]


def a_numero(valor):
    """Convierte 1.85, '1.85' o '1,85' en número. Devuelve None si no se puede."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        try:
            return float(valor.strip().replace(",", "."))
        except ValueError:
            return None
    return None


def a_fecha(texto):
    """Acepta 'AAAA-MM-DD' o 'AAAA-MM-DD HH:MM'."""
    for formato in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(texto).strip(), formato)
        except ValueError:
            pass
    return None


def cargar_combinada():
    if not ARCHIVO.exists():
        print(f"\nNo existe {ARCHIVO.name} en la carpeta del script.")
        return None
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"El JSON está mal escrito (línea {e.lineno}, columna {e.colno}): {e.msg}")
    except OSError as e:
        print(f"No se pudo leer el archivo: {e}")
    return None


def validar_combinada(datos):
    errores, avisos = [], []

    if not isinstance(datos, dict):
        return ["El archivo debe ser un objeto JSON con la clave 'selecciones'."], avisos

    selecciones = datos.get("selecciones")
    if not isinstance(selecciones, list) or not selecciones:
        return ["La combinada no contiene selecciones."], avisos

    hoy = datetime.now().date()
    eventos_vistos = {}

    for n, sel in enumerate(selecciones, 1):
        if not isinstance(sel, dict):
            errores.append(f"Selección {n}: no tiene el formato de una selección.")
            continue

        for campo in CAMPOS:
            valor = sel.get(campo)
            if valor is None or (isinstance(valor, str) and not valor.strip()):
                errores.append(f"Selección {n}: falta '{campo}' o está vacío.")

        cuota = a_numero(sel.get("cuota"))
        if sel.get("cuota") is not None:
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

        evento = str(sel.get("evento", "")).strip().lower()
        if evento:
            if evento in eventos_vistos:
                avisos.append(
                    f"Selección {n}: es el mismo evento que la selección {eventos_vistos[evento]}. "
                    "Sus resultados dependen entre sí y muchas casas no lo permiten."
                )
            else:
                eventos_vistos[evento] = n

    return errores, avisos


def mostrar_combinada(datos):
    print("\n========== COMBINADA RECIBIDA ==========")
    cuota_total = 1.0

    for n, sel in enumerate(datos["selecciones"], 1):
        cuota = sel["cuota"]
        cuota_total *= cuota

        print(f"\nSelección {n}")
        for campo in CAMPOS:
            print(f"  {ETIQUETAS[campo]}: {sel[campo]}")
        print(f"  Probabilidad que marca la cuota: {100 / cuota:.1f} %")

        mercado = sel.get("cuotas_mercado")
        if isinstance(mercado, list) and len(mercado) >= 2:
            cuotas = [a_numero(c) for c in mercado]
            if all(c is not None and c > 1 for c in cuotas):
                margen = sum(1 / c for c in cuotas) - 1
                print(f"  Margen de la casa en este mercado: {margen * 100:.1f} %")

    print(f"\nCuota combinada: {cuota_total:.2f}")
    print(f"Probabilidad que marcan las cuotas para la combinada: {100 / cuota_total:.2f} %")
    print("(Sale de las cuotas de la casa, con su margen incluido. No es una predicción.)")


def iniciar_mesa():
    print("=" * 45)
    print(NOMBRE_MESA)
    print("=" * 45)

    print("\nEspecialistas registrados (análisis todavía no activado):")
    for n, especialista in enumerate(ESPECIALISTAS, 1):
        print(f"{n}. {especialista}")

    datos = cargar_combinada()
    if datos is None:
        return 1

    errores, avisos = validar_combinada(datos)
    if errores:
        print("\nERRORES EN LA COMBINADA:")
        for e in errores:
            print("-", e)
        return 1

    mostrar_combinada(datos)

    if avisos:
        print("\nAVISOS:")
        for a in avisos:
            print("-", a)

    print("\nRECEPCIÓN COMPLETADA. Formato validado.")
    print("Los análisis estadísticos todavía no están activados.")
    print("No se inventarán estadísticas ni probabilidades.")
    return 0


if __name__ == "__main__":
    sys.exit(iniciar_mesa())

from pathlib import Path
from zoneinfo import ZoneInfo

# Identidad
NOMBRE_MESA = "MESA CEO BETTING"
ZONA_HORARIA = ZoneInfo("America/Lima")

# Rutas
BASE_DIR = Path(__file__).resolve().parent
ARCHIVO_ENTRADA = BASE_DIR / "entrada" / "combinada.json"
ARCHIVO_HISTORIAL = BASE_DIR / "datos" / "historial.json"
CARPETA_INFORMES = BASE_DIR / "informes"
CARPETA_FUENTES = BASE_DIR / "fuentes"
ARCHIVO_DATOS_VERIFICADOS = CARPETA_FUENTES / "datos_verificados.json"

# Integrantes (cada uno con un rol distinto)
ESPECIALISTAS = {
    "director": "Reparte el trabajo y junta los informes",
    "jefe": "Da el veredicto final",
    "estadistico": "Estadística general",
    "futbol": "Especialista de fútbol",
    "tenis": "Especialista de tenis",
    "baloncesto": "Especialista de baloncesto",
    "mercados": "Cuotas, margen de la casa y movimientos",
    "investigador": "Historial y enfrentamientos directos",
    "modelador": "Modelo matemático y simulaciones",
    "esceptico": "Señala riesgos y fallos; no veta, solo advierte",
}

# Análisis
SIMULACIONES = 15_000
SEMILLA = 42                       # para que las simulaciones se puedan repetir
ULTIMOS_PARTIDOS = [5, 10, 15]
MIN_PARTIDOS_MUESTRA = 10          # con menos, la estadística no se usa
HISTORIAL_MESES = 24
MAX_SELECCIONES_COMBINADA = None   # sin límite

# Reglas de evaluación
PROB_MINIMA_SELECCION = 0.50       # por selección, no por combinada
VALOR_ESPERADO_MINIMO = 0.03       # +3 % sobre lo que paga la cuota
CUOTA_MAXIMA_SELECCION = 5.0
MARGEN_MAXIMO_CASA = 0.08          # 8 %
EXIGIR_DATOS_VERIFICABLES = True   # datos de entrada con fuente
USAR_ESPN = True                   # JSON público de ESPN, sin clave; solo lectura
MARCAR_ESTIMACIONES = True         # todo resultado del modelo va marcado como estimado
ANALIZAR_CORRELACIONES = True

# Simulación (papel)
CAPITAL_SIMULADO = 100.0
STAKE_SIMULADO = 2.0

# Seguridad: solo simulación. El código no incluye ninguna función para apostar.
MODO_SIMULACION = True

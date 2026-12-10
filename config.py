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

# Debate entre modelos de IA (solo análisis; no apuesta ni mueve dinero).
# Las claves se leen de variables de entorno. No van en este archivo.
USAR_DEBATE_IA = True

MIN_FUTBOL = 12
MIN_BASQUET = 7

# Cuota combinada (producto de cuotas decimales) de la combinada normal.
CUOTA_NORMAL_MIN = 10
CUOTA_NORMAL_MAX = 12
# Cuántas selecciones más votadas entran en la búsqueda de esa combinada.
# Con 12 se prueban 4096 combinaciones, más un añadido del resto.
BUSQUEDA_NORMAL_CANDIDATOS = 12

# Segundos de espera de cada llamada y pausa antes del único reintento.
TIMEOUT_DEBATE = 60
ESPERA_REINTENTO_DEBATE = 3
MAX_TOKENS_DEBATE = 2500
TEMPERATURA_DEBATE = 0.3

# Nombres de las variables de entorno. El valor no se escribe aquí ni en los informes.
CLAVE_ENV_GEMINI = "GEMINI_API_KEY"
CLAVE_ENV_GROQ = "GROQ_API_KEY"
CLAVE_ENV_OPENROUTER = "OPENROUTER_API_KEY"

URL_GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai/"
URL_GROQ = "https://api.groq.com/openai/v1"
URL_OPENROUTER = "https://openrouter.ai/api/v1"

# Lista de modelos por proveedor. Si el primero responde 429 o 5xx (por ejemplo
# un 503 de "high demand"), se reintenta una vez y después se prueba el siguiente.
MODELOS_GEMINI = [
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-flash-lite-latest",
]
MODELOS_GROQ = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
]
# Variantes :free vigentes en OpenRouter el 2026-12-10.
# Si desaparecen: https://openrouter.ai/collections/free-models
MODELOS_OPENROUTER = [
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "google/gemma-4-31b-it:free",
]

# Rol de cada modelo. Analizan toda la combinada; en la ronda 2 argumentan desde aquí.
# "nombre" es el que se muestra. "enfoque" entra en la instrucción del modelo.
ROLES_DEBATE = {
    "gemini": {
        "nombre": "Especialista de Fútbol",
        "enfoque": (
            "Tu foco son los picks de fútbol. Aun así analizas toda la combinada "
            "y propones una combinada completa, no solo el fútbol."
        ),
    },
    "groq": {
        "nombre": "Especialista de Básquet",
        "enfoque": (
            "Tu foco son los picks de básquet. Aun así analizas toda la combinada "
            "y propones una combinada completa, no solo el básquet."
        ),
    },
    "openrouter": {
        "nombre": "El Escéptico",
        "enfoque": (
            "Buscas riesgos, picks débiles y cuotas que no cuadran con los datos. "
            "Solo adviertes: no vetas. Igual propones una combinada completa."
        ),
    },
}

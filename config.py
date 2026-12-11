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

# Tope duro de todo el programa, desde el arranque hasta el informe.
TIEMPO_MAX_TOTAL = 170
# Segundos de cada intento a un modelo. 30 s deja sitio a un respaldo dentro de la ronda.
TIMEOUT_INTENTO_IA = 30
# OpenRouter suele tardar más que Gemini y Groq. El primer intento puede usar la ronda.
TIMEOUT_INTENTO_OPENROUTER = 40
TIMEOUT_LLAMADA_IA = 30
# Cubre las rondas (40+40+24+18+14) sin pasar el tope de 170 s del programa.
TIEMPO_MAX_DEBATE = 140
# Un modelo de reserva no arranca si queda menos de esto: evita otra espera de 40 s.
TIEMPO_MIN_RESPALDO = 12
TIMEOUT_DEBATE = TIMEOUT_LLAMADA_IA
ESPERA_REINTENTO_DEBATE = 3
# Un 503 del primer modelo de Gemini se reintenta una sola vez, y solo si queda tiempo.
ESPERA_REINTENTO_GEMINI = 2
# Presupuesto por etapa. 10 + 40 + 40 + 24 + 18 + 14 = 146, dentro de los 170 s.
# Las rondas 1 y 2 duran más para que OpenRouter alcance a responder.
TIEMPO_MAX_ESPN = 10
TIEMPO_RONDA_1 = 40
TIEMPO_RONDA_2 = 40
TIEMPO_RONDA_3 = 24
TIEMPO_RONDA_4 = 18
TIEMPO_JEFE = 14
# Cada pick del acuerdo debe alcanzar esta p del modelador. Si en la entrada
# hay menos de 3, se baja a PROB_PICK_MEDIA y luego a PROB_PICK_BAJA.
PROB_PICK_MIN = 0.80
PROB_PICK_MEDIA = 0.75
PROB_PICK_BAJA = 0.70
MIN_PICKS_ACUERDO = 3
TIMEOUT_ESPN = 5
# Tope de salida. Groq cuenta este tope en la cuota; 1500 cabe en el tramo gratuito.
MAX_TOKENS_DEBATE = 1500
# OpenRouter puede gastar la salida en razonar antes del JSON.
MAX_TOKENS_OPENROUTER = 4000
TEMPERATURA_DEBATE = 0.3

# Nombres de las variables de entorno. El valor no se escribe aquí ni en los informes.
CLAVE_ENV_GEMINI = "GEMINI_API_KEY"
CLAVE_ENV_GROQ = "GROQ_API_KEY"
CLAVE_ENV_OPENROUTER = "OPENROUTER_API_KEY"

# Gemini usa el endpoint nativo (generateContent). Las claves que empiezan por AQ.
# no entran por la ruta compatible con OpenAI: ahí responden 404.
URL_GEMINI = "https://generativelanguage.googleapis.com/v1beta"
URL_GROQ = "https://api.groq.com/openai/v1"
URL_OPENROUTER = "https://openrouter.ai/api/v1"

# Lista de modelos por proveedor. Un 429 o un 5xx se reintenta una vez y sigue
# el siguiente. Un 400, 404, 413 u otro 4xx (salvo 401 y 403) pasa al siguiente
# sin reintentar el mismo. 401 y 403 saltan el proveedor.
# El 404 de gemini-2.5-flash-lite pedía usar gemini-3.5-flash-lite.
# Un 503 del primero se reintenta 2 s; si sigue, pasa al siguiente.
MODELOS_GEMINI = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
]
MODELOS_GROQ = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
]
# Catálogo con precio 0 en https://openrouter.ai/api/v1/models el 2026-12-10.
# openrouter/free elige un modelo gratuito. Luego hay uno pequeño de cada
# upstream (Liquid, Meta, Recursive), no solo Google. Nemotron va al final.
# Un 429 de un modelo :free no se reintenta: se pasa al siguiente.
MODELOS_OPENROUTER = [
    "openrouter/free",
    "liquid/lfm-3-1.7b:free",
    "meta/muse-ember-1.1:free",
    "recursive/flint-v1.1:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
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
            "No vetas ni quitas picks: propones cambiar uno por otro de la lista, "
            "o una línea más segura o con mejor cuota. Igual propones una combinada completa."
        ),
    },
}

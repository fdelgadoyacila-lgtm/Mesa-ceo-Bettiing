# Mesa-ceo-Bettiing

Sistema de análisis de combinadas deportivas. Lee `entrada/combinada.json`, pasa a los especialistas y al modelador (Monte Carlo) y guarda un informe en `informes/`.

El programa no coloca la apuesta ni mueve dinero.

## Datos automáticos de ESPN

Con `USAR_ESPN = True` en `config.py`, antes de los especialistas se consulta el JSON público de ESPN (sin clave) para cada selección de `entrada/combinada.json` que no tenga ficha en `fuentes/datos_verificados.json`. Esas fichas se quedan en memoria y salen en el informe, en `datos` (con `"origen": "espn"`). No se escriben en `datos_verificados.json`. Si el equipo no está, el nombre encaja con varios clubes o la red falla, esa selección sigue sin datos y el veredicto puede ser SIN DATOS SUFICIENTES.

`seleccion` se usa como nombre del equipo. Si el texto de la apuesta no es el equipo, se puede añadir el campo opcional `equipo`. El ejemplo de la combinada no lo necesita: `mercado` ya existe.

`mercado` decide el acierto en cada partido anterior (hasta 15, mínimo 10, el más reciente primero):

- `win`, `ML`, `moneyline`, `1X2`, `ganador`: el equipo ganó.
- `1X`, `win or draw`, `doble oportunidad`: no perdió.
- `handicap +1` o `+1`: no perdió por 2 o más.
- `handicap +2` o `+2`: no perdió por 3 o más.

Fútbol: eng.1, esp.1, ita.1, ger.1, fra.1, ned.1, por.1, tur.1, den.1, gre.1, uefa.champions, uefa.europa y uefa.europa.conf. Baloncesto: NBA y, si no aparece ahí, NCAA masculino. En `deporte` también valen `football`, `soccer`, `basketball` y `NBA`.

Tenis: el nombre del jugador se busca en ESPN y se leen los cuadros mensuales de la ATP o la WTA (solo individuales, hasta 12 meses). Un abandono cuenta como partido jugado; un walkover o un bye no. El acierto es que el jugador ganó el partido (`win`, `ML`, `ganador`). Si no hay al menos 10 partidos, la selección queda sin datos.

El nombre tiene que coincidir con el de ESPN (nombre completo, nombre corto, abreviatura de 3 letras o el mismo sin un prefijo de club como FC, SL o AC). Si la primera coincidencia exacta del nombre completo es única, se usa esa y no se sigue buscando. Si varias fichas empatan, no se elige ninguna: conviene el nombre completo (`Benfica`, `Oklahoma City Thunder`) y no una ciudad o un apodo suelto. Esto no coloca apuestas: solo lee resultados para el análisis.

## Cómo ejecutarlo

Desde la carpeta del proyecto:

```bash
python main.py
python main.py entrada/combinada.json
python main.py --sin-cuotas entrada/sin_cuotas.json
```

`--sin-cuotas`, o un archivo donde ninguna selección trae `cuota`, analiza la lista sin inventar cuotas: no hay cuota total, probabilidad implícita, valor esperado ni combinada de cuota 10–12. Si el archivo trae cuotas y no se pasa el flag, el cálculo sigue igual.

La ruta también puede ir en `COMBINADA_ENTRADA`. El argumento de la línea de comandos gana.

En Windows, con el lanzador de Python:

```bat
py main.py
```

Hace falta Python 3.11 o superior. La única dependencia es `tzdata` (para la hora de Lima en Windows):

```bash
python -m pip install -r requirements.txt
```

Sin claves de IA el análisis de la mesa sigue igual. El debate se omite y el informe lo dice.

## Debate de tres modelos

Con `USAR_DEBATE_IA = True` en `config.py`, después de los especialistas y del modelador tres modelos gratuitos debaten la combinada. Cada uno tiene un rol, también en `config.py` (`ROLES_DEBATE`):

| Modelo | Variable de entorno | Rol | Modelos, en orden |
| --- | --- | --- | --- |
| Gemini | `GEMINI_API_KEY` | Especialista de Fútbol | `gemini-3.5-flash-lite`, `gemini-flash-lite-latest`, `gemini-flash-latest` |
| Groq | `GROQ_API_KEY` | Especialista de Básquet | `openai/gpt-oss-120b`, `openai/gpt-oss-20b` |
| OpenRouter | `OPENROUTER_API_KEY` | El Escéptico | `openrouter/free`, luego modelos `:free` de Liquid, Meta y Recursive; Nemotron al final |

El de fútbol y el de básquet miran toda la combinada, no solo su deporte. El escéptico busca picks débiles, riesgos y cuotas que no cuadran con los datos. Solo advierte: no veta.

1. Ronda 1: cada especialista saca su mejor parte. Un pick sin estimación del modelador se puede elegir; en el informe sale como `sin modelo`.
2. Ronda 2: ve los otros dos parleys y, pick por pick, los apoya o los contradice.
3. Ronda 3: arman la combinada entre todos, pase lo que pase. Entran los más votados. La p solo ordena los que tienen modelo. El objetivo es 4 a 8 picks, o todos si hay menos.
4. Ronda 4: cada rol revisa. El escéptico no veta: propone cambiar un pick por otro de la lista. Se aplica si otra IA lo apoya o si el reemplazo está en la entrada.
5. Ronda 5: el Jefe entrega la combinada final (picks, cuotas y cuota total) con un comentario corto de riesgo. Siempre la manda.

Esa es la **combinada final**. Las rondas 1 y 2 tienen 40 s para que OpenRouter alcance a responder. Si no contesta en una ronda, las otras siguen.

La **combinada normal** usa los votos de las rondas 1, 2 y 3 (cualquier pick con al menos un voto y sin la etiqueta de valor negativo). Se elige de mayor p a menor hasta que el producto de cuotas caiga entre `CUOTA_NORMAL_MIN` (10) y `CUOTA_NORMAL_MAX` (12). Si ninguna entra, se dice y se muestra la más cercana.

El acta guarda solo respuestas reales y el modelo que las dio.

Si falta la clave de un modelo, ese modelo y su rol no entran y se anota. Si hay menos de dos claves, no hay debate y se conserva el análisis de siempre.

Los modelos solo pueden usar los datos que ya calculó el programa. Una respuesta que no es JSON, o un id que no está en la entrada, no se toma como opinión.

El prompt es corto: una línea por selección (id, deporte, partido, pick, cuota, probabilidad, valor y una forma del tipo `9/15 WWWWL`), sin la ficha cruda de ESPN. Así la llamada cabe en el tramo gratuito de Groq.

Gemini no usa la ruta compatible con OpenAI. Llama a `POST /v1beta/models/{modelo}:generateContent` con la cabecera `X-goog-api-key`. Las claves que empiezan por `AQ.` funcionan ahí. Pide JSON (`responseMimeType`) y lee `candidates[0].content.parts[].text`.

Cada ronda llama a los tres proveedores a la vez y no espera a un hilo que se pasa de su plazo: ESPN 15 s (`TIEMPO_MAX_ESPN`), ronda 1 y ronda 2 65 s cada una. El programa entero tiene `TIEMPO_MAX_TOTAL` (170 s). Un 503 del primer modelo de Gemini se reintenta una vez, 2 s, y si sigue pasa al siguiente. Cada intento corta a los 30 s para que quepa un respaldo en la ronda. Si responden menos de dos modelos, se avisa `DEBATE INCOMPLETO`. Cada modelo solo vota picks que apoya (como máximo 12 de fútbol y 7 de básquet) y no cuenta un pick que él mismo marca como valor negativo. El cuerpo de un error HTTP queda en el informe, recortado y sin la clave.

Tiempos en `config.py`: `TIMEOUT_LLAMADA_IA`, `TIEMPO_MAX_DEBATE` y `ESPERA_REINTENTO_DEBATE`. Un 429 o un 5xx (un 503 de demanda alta) se reintenta una vez y, si sigue, pasa al siguiente modelo. Un 400, 404, 413 u otro 4xx pasa al siguiente sin reintentar ese modelo. Un 401 o un 403 salta el proveedor. Si la respuesta no trae el JSON de la combinada, también se prueba el siguiente. La salida va topeada a `MAX_TOKENS_DEBATE` (1500); OpenRouter usa `MAX_TOKENS_OPENROUTER` (4000), pide `response_format` JSON y baja el razonamiento (`effort: low`, `exclude: true`). El informe dice qué modelo respondió.

### Probar el debate sin claves

`DEBATE_SIMULADO=1` no llama a los modelos. Devuelve respuestas fijas para recorrer las tres rondas, la combinada grande y la combinada normal. ESPN, si está activo, sigue consultándose en `main.py`.

```bash
# Linux y macOS
DEBATE_SIMULADO=1 python main.py
```

```bat
set DEBATE_SIMULADO=1
py main.py
```

Las pruebas automáticas usan ese modo:

```bash
python -m unittest tests.test_debate -v
```

## Claves gratuitas

La clave no se escribe en el código, ni en `config.py`, ni en el informe. Solo vive en una variable de entorno o en un secreto del repositorio.

### Gemini — Google AI Studio

1. Entra en [Google AI Studio](https://aistudio.google.com/apikey) con una cuenta de Google.
2. Crea una clave de API. El plan gratuito alcanza para la lista de `MODELOS_GEMINI`.
3. Cópiala. El programa la lee de `GEMINI_API_KEY`.

### Groq

1. Entra en [console.groq.com](https://console.groq.com/keys) y crea una cuenta.
2. Crea una clave de API.
3. Cópiala en `GROQ_API_KEY`. El primer modelo es `openai/gpt-oss-120b`; si falla, se prueba `openai/gpt-oss-20b`.

### OpenRouter

1. Entra en [openrouter.ai/keys](https://openrouter.ai/keys) y crea una cuenta.
2. Crea una clave de API.
3. Cópiala en `OPENROUTER_API_KEY`.
4. El primero es `openrouter/free`. Si responde 429, no se reintenta: se pasa a un modelo `:free` pequeño de otro proveedor (Liquid, Meta, Recursive). Nemotron queda el último. La lista salió del catálogo con precio 0 el 2026-12-10 (`https://openrouter.ai/api/v1/models`). Si un id deja de existir, cámbialo en `MODELOS_OPENROUTER`.

## Poner las claves en Windows

En el símbolo del sistema. Cambia el texto por tu clave, sin comillas de más. `setx` la deja guardada para las ventanas nuevas; la ventana actual no la ve.

```bat
setx GEMINI_API_KEY "pega_aqui_la_clave"
setx GROQ_API_KEY "pega_aqui_la_clave"
setx OPENROUTER_API_KEY "pega_aqui_la_clave"
```

Cierra esa ventana, abre otra y ejecuta `py main.py`.

Para usarla solo en la ventana actual, sin guardarla:

```bat
set GEMINI_API_KEY=pega_aqui_la_clave
set GROQ_API_KEY=pega_aqui_la_clave
set OPENROUTER_API_KEY=pega_aqui_la_clave
```

En PowerShell, para la sesión actual:

```powershell
$env:GEMINI_API_KEY = "pega_aqui_la_clave"
$env:GROQ_API_KEY = "pega_aqui_la_clave"
$env:OPENROUTER_API_KEY = "pega_aqui_la_clave"
```

No subas esas claves al repositorio.

## Secretos en GitHub y el workflow

El workflow `.github/workflows/debate.yml` se lanza a mano (Actions → **Debate de la mesa** → Run workflow). Ejecuta `main.py` sobre `entrada/combinada.json` y sube la carpeta `informes/` como artefacto `informe-mesa`.

Para que el debate llame a los modelos, crea tres secretos del repositorio con estos nombres exactos:

1. En el repositorio de GitHub: **Settings → Secrets and variables → Actions**.
2. **New repository secret**.
3. Añade, uno por uno:
   - `GEMINI_API_KEY`
   - `GROQ_API_KEY`
   - `OPENROUTER_API_KEY`

El workflow los pasa como variables de entorno. No los imprime. Si un secreto no existe, ese modelo se omite; si faltan dos o más, el análisis de la mesa se guarda igual y el artefacto sigue subiendo.

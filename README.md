# Mesa-ceo-Bettiing
Sistema de análisis y optimización de apuestas deportivas.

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

El nombre tiene que coincidir con el de ESPN (nombre completo, nombre corto, abreviatura de 3 letras o el mismo sin un prefijo de club como FC, SL o AC). Si la primera coincidencia exacta del nombre completo es única, se usa esa y no se sigue buscando. Si varias fichas empatan, no se elige ninguna: conviene el nombre completo (`Benfica`, `Oklahoma City Thunder`) y no una ciudad o un apodo suelto. Esto no coloca apuestas: solo lee resultados para la simulación.

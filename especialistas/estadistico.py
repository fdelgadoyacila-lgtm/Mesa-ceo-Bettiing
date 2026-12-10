from config import MIN_PARTIDOS_MUESTRA
from especialistas.base import Especialista, Opinion
from utilidades import deporte_canonico

DEPORTES_CUBIERTOS = {"futbol", "tenis", "baloncesto"}


class Estadistico(Especialista):
    clave = "estadistico"
    nombre = "Estadístico general"

    def analizar(self, combinada, contexto):
        op = Opinion(self.clave, self.nombre)
        suficientes = 0

        for i, s in enumerate(combinada["selecciones"]):
            if deporte_canonico(s["deporte"]) not in DEPORTES_CUBIERTOS:
                op.advertencias.append(("alto", f"Selección {i + 1}: '{s['deporte']}' no tiene especialista."))
            aciertos = (contexto["datos"].get(i) or {}).get("aciertos") or []
            if len(aciertos) >= MIN_PARTIDOS_MUESTRA:
                suficientes += 1
            op.notas.append(f"Selección {i + 1}: {len(aciertos)} partidos con datos verificados.")

        op.resumen = f"{suficientes} de {len(combinada['selecciones'])} selecciones tienen muestra suficiente."
        return op

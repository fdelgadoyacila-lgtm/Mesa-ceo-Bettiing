from dataclasses import dataclass, field, asdict

from config import ULTIMOS_PARTIDOS, MIN_PARTIDOS_MUESTRA
from utilidades import deporte_canonico


@dataclass
class Opinion:
    clave: str
    nombre: str
    resumen: str = ""
    notas: list = field(default_factory=list)
    fuentes: list = field(default_factory=list)
    probabilidades: dict = field(default_factory=dict)   # {índice de selección: probabilidad estimada}
    advertencias: list = field(default_factory=list)     # [(nivel, texto)], nivel: bajo/medio/alto
    estimado: bool = False                               # True si contiene estimaciones del modelo

    def a_dict(self):
        return asdict(self)


class Especialista:
    clave = ""
    nombre = ""

    def analizar(self, combinada, contexto):
        raise NotImplementedError


class EspecialistaDeporte(Especialista):
    """Estima la probabilidad de cada selección de su deporte con la frecuencia
    histórica de datos verificados. Sin datos, no estima nada."""
    deporte = ""

    def analizar(self, combinada, contexto):
        op = Opinion(self.clave, self.nombre)
        propias = [(i, s) for i, s in enumerate(combinada["selecciones"])
                   if deporte_canonico(s["deporte"]) == self.deporte]

        if not propias:
            op.resumen = "No hay selecciones de este deporte."
            return op

        for i, s in propias:
            datos = contexto["datos"].get(i) or {}
            aciertos = [a for a in datos.get("aciertos", []) if isinstance(a, bool)]

            if not aciertos:
                op.notas.append(f"Selección {i + 1}: sin datos verificables; no se estima nada.")
                continue
            if len(aciertos) < MIN_PARTIDOS_MUESTRA:
                op.notas.append(f"Selección {i + 1}: solo {len(aciertos)} partidos; muestra insuficiente.")
                continue

            tramos = []
            for n in ULTIMOS_PARTIDOS:
                if len(aciertos) >= n:
                    tramos.append(f"últimos {n}: {sum(aciertos[:n]) / n:.0%}")

            n_usado = min(len(aciertos), max(ULTIMOS_PARTIDOS))
            prob = sum(aciertos[:n_usado]) / n_usado
            op.probabilidades[i] = prob
            op.fuentes.append(datos.get("fuente", "sin fuente"))
            op.notas.append(
                f"Selección {i + 1}: " + ", ".join(tramos)
                + f". Estimación usada: {prob:.0%} (frecuencia en los últimos {n_usado})."
            )

        op.estimado = bool(op.probabilidades)
        op.resumen = f"{len(op.probabilidades)} de {len(propias)} selecciones con estimación."
        return op

from config import (ANALIZAR_CORRELACIONES, CUOTA_MAXIMA_SELECCION, MAX_SELECCIONES_COMBINADA,
                    PROB_MINIMA_SELECCION, VALOR_ESPERADO_MINIMO)
from especialistas.base import Especialista, Opinion
from utilidades import normalizar


class Esceptico(Especialista):
    """No veta. Solo advierte, y la decisión final es del Jefe."""
    clave = "esceptico"
    nombre = "El escéptico"

    def analizar(self, combinada, contexto):
        op = Opinion(self.clave, self.nombre)
        sels = combinada["selecciones"]
        probs = contexto["probabilidades"]

        if MAX_SELECCIONES_COMBINADA and len(sels) > MAX_SELECCIONES_COMBINADA:
            op.advertencias.append(("alto", f"{len(sels)} selecciones: más del máximo de {MAX_SELECCIONES_COMBINADA}."))
        elif len(sels) >= 4:
            op.advertencias.append(("medio", "Con 4 o más selecciones, el margen de la casa se acumula en cada una."))

        eventos = {}
        sin_cuotas = bool(contexto.get("modo_sin_cuotas"))
        for i, s in enumerate(sels):
            if not sin_cuotas and isinstance(s.get("cuota"), (int, float)) and s["cuota"] > CUOTA_MAXIMA_SELECCION:
                op.advertencias.append(("medio", f"Selección {i + 1}: cuota {s['cuota']:.2f} por encima de {CUOTA_MAXIMA_SELECCION}."))

            p = probs.get(i)
            if p is None:
                op.advertencias.append(("alto", f"Selección {i + 1}: sin estimación basada en datos verificables."))
            else:
                if p < PROB_MINIMA_SELECCION:
                    op.advertencias.append(("medio", f"Selección {i + 1}: probabilidad estimada {p:.0%}, bajo el mínimo."))
                if not sin_cuotas and isinstance(s.get("cuota"), (int, float)) and p * s["cuota"] - 1 < 0:
                    op.advertencias.append(("medio", f"Selección {i + 1}: la cuota paga menos de lo que vale según la estimación."))

            if ANALIZAR_CORRELACIONES:
                clave_evento = normalizar(s["evento"])
                if clave_evento in eventos:
                    op.advertencias.append(("alto", f"Selección {i + 1}: mismo evento que la {eventos[clave_evento]}; resultados relacionados."))
                else:
                    eventos[clave_evento] = i + 1

        ve = contexto.get("valor_esperado")
        if not sin_cuotas and ve is not None and ve < VALOR_ESPERADO_MINIMO:
            op.advertencias.append(("alto", f"Valor esperado {ve:+.2%}, bajo el mínimo de {VALOR_ESPERADO_MINIMO:+.0%}."))

        op.resumen = f"{len(op.advertencias)} advertencias. No veta: la decisión es del Jefe."
        return op

from config import VALOR_ESPERADO_MINIMO
from especialistas.base import Especialista, Opinion


class Jefe(Especialista):
    clave = "jefe"
    nombre = "Jefe de mesa"

    def analizar(self, combinada, contexto):
        op = Opinion(self.clave, self.nombre)
        ve = contexto.get("valor_esperado")
        altas = sum(1 for o in contexto["opiniones"] for nivel, _ in o.advertencias if nivel == "alto")

        if contexto.get("modo_sin_cuotas"):
            veredicto = "SIN CUOTA"
            op.notas.append("Sin cuota: no hay valor esperado ni probabilidad implícita.")
            contexto["veredicto"] = veredicto
            op.resumen = f"Veredicto: {veredicto}."
            return op

        if ve is None:
            veredicto = "SIN DATOS SUFICIENTES"
            op.notas.append("No hay estimaciones con datos verificables para todas las selecciones.")
        elif ve >= VALOR_ESPERADO_MINIMO:
            veredicto = "CON VALOR"
        else:
            veredicto = "SIN VALOR"

        op.notas.append(f"Advertencias altas en la mesa: {altas}.")
        contexto["veredicto"] = veredicto
        op.resumen = f"Veredicto: {veredicto}."
        return op

import random

import config
from config import SEMILLA, SIMULACIONES
from especialistas.base import Especialista, Opinion


def simulaciones_segun_tiempo():
    """Baja el Monte Carlo si ya queda poco del presupuesto total."""
    consultar = getattr(config, "SEGUNDOS_RESTANTES", None)
    queda = consultar() if callable(consultar) else None
    if not isinstance(queda, (int, float)) or isinstance(queda, bool):
        return SIMULACIONES
    if queda < 8:
        return min(SIMULACIONES, 500)
    if queda < 20:
        return min(SIMULACIONES, 2_000)
    if queda < 45:
        return min(SIMULACIONES, 5_000)
    return SIMULACIONES


class Modelador(Especialista):
    clave = "modelador"
    nombre = "Modelador matemático"

    def analizar(self, combinada, contexto):
        op = Opinion(self.clave, self.nombre)
        probs = contexto["probabilidades"]
        n = len(combinada["selecciones"])
        faltan = [str(i + 1) for i in range(n) if i not in probs]

        if faltan:
            op.resumen = "No se puede modelar: faltan estimaciones para las selecciones " + ", ".join(faltan) + "."
            if contexto.get("modo_sin_cuotas"):
                contexto["valor_esperado"] = None
                op.notas.append("Sin cuota: no hay valor esperado ni probabilidad implícita.")
            return op

        if contexto.get("modo_sin_cuotas"):
            p_directa = 1.0
            for p in [probs[i] for i in range(n)]:
                p_directa *= p
            contexto["prob_combinada"] = p_directa
            contexto["valor_esperado"] = None
            contexto["cuota_total"] = None
            op.estimado = True
            op.probabilidades = {"combinada": p_directa}
            op.notas += [
                f"Probabilidad deportiva de la combinada: {p_directa:.2%}.",
                "Sin cuota: no hay valor esperado ni probabilidad implícita.",
            ]
            op.resumen = "Sin cuota: no hay valor esperado."
            return op

        lista = [probs[i] for i in range(n)]

        p_directa = 1.0
        for p in lista:
            p_directa *= p

        n_sims = simulaciones_segun_tiempo()
        rng = random.Random(SEMILLA)
        ganadas = sum(1 for _ in range(n_sims) if all(rng.random() < p for p in lista))
        p_simulada = ganadas / n_sims

        valor_esperado = p_directa * contexto["cuota_total"] - 1
        contexto["prob_combinada"] = p_directa
        contexto["valor_esperado"] = valor_esperado

        op.estimado = True
        op.probabilidades = {"combinada": p_directa}
        op.notas += [
            f"Probabilidad estimada de la combinada (cálculo directo): {p_directa:.2%}.",
            f"Probabilidad estimada ({n_sims:,} simulaciones): {p_simulada:.2%}.",
            f"Valor esperado por cada 1 apostado: {valor_esperado:+.2%}.",
            "Supone que las selecciones son independientes entre sí.",
        ]
        op.resumen = f"Valor esperado estimado: {valor_esperado:+.2%}."
        return op

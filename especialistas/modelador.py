import random

from config import SIMULACIONES, SEMILLA
from especialistas.base import Especialista, Opinion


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
            return op

        lista = [probs[i] for i in range(n)]

        p_directa = 1.0
        for p in lista:
            p_directa *= p

        rng = random.Random(SEMILLA)
        ganadas = sum(1 for _ in range(SIMULACIONES) if all(rng.random() < p for p in lista))
        p_simulada = ganadas / SIMULACIONES

        valor_esperado = p_directa * contexto["cuota_total"] - 1
        contexto["prob_combinada"] = p_directa
        contexto["valor_esperado"] = valor_esperado

        op.estimado = True
        op.probabilidades = {"combinada": p_directa}
        op.notas += [
            f"Probabilidad estimada de la combinada (cálculo directo): {p_directa:.2%}.",
            f"Probabilidad estimada ({SIMULACIONES:,} simulaciones): {p_simulada:.2%}.",
            f"Valor esperado por cada 1 apostado: {valor_esperado:+.2%}.",
            "Supone que las selecciones son independientes entre sí.",
        ]
        op.resumen = f"Valor esperado estimado: {valor_esperado:+.2%}."
        return op

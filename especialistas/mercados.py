from config import MARGEN_MAXIMO_CASA
from especialistas.base import Especialista, Opinion
from utilidades import a_numero


class Mercados(Especialista):
    clave = "mercados"
    nombre = "Analista de mercados"

    def analizar(self, combinada, contexto):
        op = Opinion(self.clave, self.nombre)
        if contexto.get("modo_sin_cuotas") or not isinstance(contexto.get("cuota_total"), (int, float)):
            op.resumen = "sin cuota"
            op.notas.append("Sin cuota: no hay probabilidad implícita ni margen de la casa.")
            return op

        for i, s in enumerate(combinada["selecciones"]):
            cuota = s["cuota"]
            op.notas.append(f"Selección {i + 1}: la cuota {cuota:.2f} marca {1 / cuota:.1%}.")

            mercado = s.get("cuotas_mercado")
            if isinstance(mercado, list) and len(mercado) >= 2:
                cuotas = [a_numero(c) for c in mercado]
                if all(c is not None and c > 1 for c in cuotas):
                    margen = sum(1 / c for c in cuotas) - 1
                    op.notas.append(f"Selección {i + 1}: margen de la casa {margen:.1%}.")
                    if margen > MARGEN_MAXIMO_CASA:
                        op.advertencias.append(("medio", f"Selección {i + 1}: margen de la casa alto ({margen:.1%})."))

        total = contexto["cuota_total"]
        op.resumen = f"Cuota combinada {total:.2f}; las cuotas marcan {1 / total:.2%} para la combinada."
        return op

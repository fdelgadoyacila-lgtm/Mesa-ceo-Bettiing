from especialistas.base import Especialista, Opinion


class Investigador(Especialista):
    clave = "investigador"
    nombre = "Investigador histórico"

    def analizar(self, combinada, contexto):
        op = Opinion(self.clave, self.nombre)
        con_historial = 0

        for i, _ in enumerate(combinada["selecciones"]):
            datos = contexto["datos"].get(i) or {}
            h2h = [r for r in datos.get("enfrentamientos", []) if isinstance(r, bool)]
            if not h2h:
                op.notas.append(f"Selección {i + 1}: sin enfrentamientos directos verificados.")
                continue
            con_historial += 1
            op.notas.append(
                f"Selección {i + 1}: el resultado elegido salió en {sum(h2h)} de {len(h2h)} enfrentamientos directos."
            )
            op.fuentes.append(datos.get("fuente", "sin fuente"))

        op.resumen = f"{con_historial} selecciones con historial de enfrentamientos."
        return op

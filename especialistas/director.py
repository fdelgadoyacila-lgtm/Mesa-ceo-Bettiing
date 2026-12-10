from especialistas.base import EspecialistaDeporte
from especialistas.baloncesto import Baloncesto
from especialistas.esceptico import Esceptico
from especialistas.estadistico import Estadistico
from especialistas.futbol import Futbol
from especialistas.investigador import Investigador
from especialistas.jefe import Jefe
from especialistas.mercados import Mercados
from especialistas.modelador import Modelador
from especialistas.tenis import Tenis

ORDEN = [Estadistico, Futbol, Tenis, Baloncesto, Investigador, Mercados, Modelador, Esceptico, Jefe]


class Director:
    clave = "director"
    nombre = "Director de mesa"

    def ejecutar(self, combinada, datos):
        cuota_total = 1.0
        for s in combinada["selecciones"]:
            cuota_total *= s["cuota"]

        contexto = {
            "datos": datos,
            "probabilidades": {},
            "opiniones": [],
            "cuota_total": cuota_total,
        }

        for Clase in ORDEN:
            especialista = Clase()
            opinion = especialista.analizar(combinada, contexto)
            contexto["opiniones"].append(opinion)
            if isinstance(especialista, EspecialistaDeporte):
                contexto["probabilidades"].update(opinion.probabilidades)

        return contexto

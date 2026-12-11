"""Pruebas del debate sin red y sin claves reales."""

import io
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import config
from debate.debate_ia import (
    _mensajes,
    _proveedores,
    armar_combinada_normal,
    aplicar_sugerencias,
    armar_consenso,
    cerrar_acuerdo,
    clasificar_deporte,
    construir_peticion,
    ejecutar_debate,
    interpretar_respuesta,
    preparar_catalogo,
    resolver_umbral,
    texto_de_gemini,
)
from especialistas.director import Director
from main import modo_sin_cuotas, pide_sin_cuotas, ruta_entrada, validar_combinada
from especialistas.base import Opinion

CLAVES = (
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
)
SECRETO_GEMINI = "gk-gemini-SECRET-xyz"
SECRETO_GROQ = "gk-groq-SECRET-xyz"


def combinada_ejemplo():
    return {"selecciones": [
        {
            "deporte": "Fútbol",
            "evento": "Equipo A vs Equipo B",
            "fecha": "2026-12-12 20:00",
            "mercado": "1X2",
            "seleccion": "Equipo A",
            "cuota": 1.85,
        },
        {
            "deporte": "Tenis",
            "evento": "Jugador C vs Jugador D",
            "fecha": "2026-12-13",
            "mercado": "Ganador del partido",
            "seleccion": "Jugador C",
            "cuota": 1.60,
        },
    ]}


def contexto_de(combinada, probs=None):
    cuota = 1.0
    for s in combinada["selecciones"]:
        cuota *= s["cuota"]
    return {
        "datos": {},
        "probabilidades": probs or {},
        "opiniones": [Opinion("jefe", "Jefe de mesa", resumen="Veredicto de prueba.")],
        "cuota_total": cuota,
        "prob_combinada": None,
        "valor_esperado": None,
        "veredicto": "SIN DATOS SUFICIENTES",
    }


def item(ident, cuota, votos_deporte="futbol", valor=0.0, prob=0.5):
    return {
        "id": ident,
        "cuota": cuota,
        "deporte_clave": votos_deporte,
        "valor_modelador": valor,
        "probabilidad_estimada": prob,
        "deporte": votos_deporte,
        "evento": ident,
        "seleccion": ident,
        "original": {
            "deporte": votos_deporte,
            "evento": ident,
            "fecha": "2026-12-20",
            "mercado": "Ganador",
            "seleccion": ident,
            "cuota": cuota,
        },
    }


class Base(unittest.TestCase):
    def setUp(self):
        self._env = {}
        for clave in CLAVES + ("DEBATE_SIMULADO",):
            self._env[clave] = os.environ.get(clave)
            os.environ.pop(clave, None)
        nombres = (
            "MIN_FUTBOL", "MIN_BASQUET", "ESPERA_REINTENTO_DEBATE",
            "CUOTA_NORMAL_MIN", "CUOTA_NORMAL_MAX", "USAR_DEBATE_IA",
            "BUSQUEDA_NORMAL_CANDIDATOS", "TIEMPO_MAX_DEBATE",
            "TIEMPO_RONDA_1", "TIEMPO_RONDA_2", "TIEMPO_RONDA_3", "TIEMPO_RONDA_4", "TIEMPO_JEFE",
        )
        self._cfg = {nombre: getattr(config, nombre) for nombre in nombres}
        config.ESPERA_REINTENTO_DEBATE = 0

    def tearDown(self):
        for clave, valor in self._env.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
        for nombre, valor in self._cfg.items():
            setattr(config, nombre, valor)


class TestConfig(Base):
    def test_valores_de_config(self):
        self.assertTrue(self._cfg["USAR_DEBATE_IA"])
        self.assertEqual(self._cfg["MIN_FUTBOL"], 12)
        self.assertEqual(self._cfg["MIN_BASQUET"], 7)
        self.assertEqual(self._cfg["CUOTA_NORMAL_MIN"], 10)
        self.assertEqual(self._cfg["CUOTA_NORMAL_MAX"], 12)
        self.assertEqual(config.MODELOS_GEMINI, [
            "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-flash-latest",
        ])
        self.assertEqual(config.MODELOS_OPENROUTER[0], "openrouter/free")
        self.assertTrue(config.MODELOS_OPENROUTER[-1].startswith("nvidia/nemotron"))
        self.assertGreaterEqual(len(config.MODELOS_OPENROUTER), 4)
        self.assertEqual(config.TIMEOUT_INTENTO_IA, 30)
        self.assertEqual(config.ESPERA_REINTENTO_GEMINI, 2)
        self.assertEqual(config.TIEMPO_MAX_TOTAL, 170)
        self.assertEqual(config.MODELOS_GROQ[0], "openai/gpt-oss-120b")
        self.assertTrue(config.MODELOS_GROQ)
        self.assertTrue(all(m == "openrouter/free" or m.endswith(":free") for m in config.MODELOS_OPENROUTER))
        self.assertEqual(config.ROLES_DEBATE["gemini"]["nombre"], "Especialista de Fútbol")
        self.assertEqual(config.ROLES_DEBATE["groq"]["nombre"], "Especialista de Básquet")
        self.assertEqual(config.ROLES_DEBATE["openrouter"]["nombre"], "El Escéptico")
        self.assertEqual(config.CLAVE_ENV_GEMINI, "GEMINI_API_KEY")
        self.assertEqual(config.CLAVE_ENV_GROQ, "GROQ_API_KEY")
        self.assertEqual(config.CLAVE_ENV_OPENROUTER, "OPENROUTER_API_KEY")
        self.assertEqual(config.MAX_TOKENS_DEBATE, 1500)
        self.assertEqual(config.MAX_TOKENS_OPENROUTER, 4000)
        self.assertEqual(config.TIMEOUT_LLAMADA_IA, 30)
        self.assertEqual(config.TIEMPO_MAX_DEBATE, 140)
        self.assertEqual(config.TIEMPO_RONDA_1, 40)
        self.assertEqual(config.TIEMPO_RONDA_2, 40)
        self.assertGreaterEqual(config.TIMEOUT_INTENTO_OPENROUTER, 40)
        self.assertLess(config.TIEMPO_MAX_ESPN, 20)
        self.assertNotIn("openai", config.URL_GEMINI)

    def test_clasificar_deporte(self):
        self.assertEqual(clasificar_deporte("Fútbol"), "futbol")
        self.assertEqual(clasificar_deporte("Básquet"), "baloncesto")
        self.assertEqual(clasificar_deporte("Baloncesto"), "baloncesto")
        self.assertEqual(clasificar_deporte("Tenis"), "tenis")


class TestInterpretar(Base):
    def test_ignora_ids_ajenos_y_markdown(self):
        texto = """```json
        {"combinada": ["s1", "no-existe", "s1"],
         "razones": {"s1": "dato de la mesa", "no-existe": "invento"},
         "nota_minimos": "todo lo que hay",
         "argumentos": [
            {"id": "no-existe", "postura": "en_desacuerdo", "motivo": "fuera"},
            {"id": "s1", "postura": "de acuerdo", "motivo": "entra"}
         ]}
        ```"""
        datos = interpretar_respuesta(texto, {"s1", "s2"})
        self.assertEqual(datos["combinada"], ["s1"])
        self.assertEqual(datos["ids_ignorados"], ["no-existe"])
        self.assertEqual(list(datos["razones"]), ["s1"])
        self.assertEqual(datos["argumentos"], [{
            "id": "s1", "postura": "de_acuerdo", "motivo": "entra",
        }])

    def test_json_invalido(self):
        self.assertIsNone(interpretar_respuesta("no es json", {"s1"}))

    def test_la_instruccion_pide_datos_reales_y_el_rol(self):
        combinada = combinada_ejemplo()
        catalogo = preparar_catalogo(combinada, contexto_de(combinada))
        mensajes = _mensajes(_proveedores()[0], 1, catalogo, contexto_de(combinada), None, [])
        sistema = mensajes[0]["content"]
        self.assertIn("Especialista de Fútbol", sistema)
        self.assertIn("No inventes", sistema)
        self.assertIn("español", sistema)
        self.assertIn("RONDA 1", mensajes[1]["content"])
        self.assertNotIn("RONDA 2", mensajes[1]["content"])
        self.assertNotIn(SECRETO_GEMINI, sistema)


class TestConsenso(Base):
    def _catalogo(self):
        return [
            item("f1", 1.8, "futbol", 0.10),
            item("f2", 1.9, "futbol", 0.50),
            item("f3", 1.7, "futbol", 0.20),
            item("b1", 1.6, "baloncesto", 0.40),
            item("b2", 1.5, "baloncesto", 0.05),
            item("t1", 1.4, "tenis", 0.90),
        ]

    def test_mayoria_y_relleno_por_voto_y_valor(self):
        config.MIN_FUTBOL = 2
        config.MIN_BASQUET = 1
        consenso = armar_consenso(self._catalogo(), [["f1", "t1"], ["f1", "f3"], ["f1"]])
        self.assertEqual(consenso["votantes"], 3)
        self.assertEqual(consenso["por_mayoria"], ["f1"])
        self.assertEqual(consenso["ids"], ["f1"])
        self.assertNotIn("t1", consenso["ids"])
        self.assertNotIn("f3", consenso["ids"])

    def test_sin_votos_rellena_por_valor(self):
        config.MIN_FUTBOL = 2
        config.MIN_BASQUET = 1
        consenso = armar_consenso(self._catalogo(), [[], [], []])
        self.assertEqual(consenso["ids"], [])

    def test_sin_respuestas_no_hay_consenso(self):
        self.assertIsNone(armar_consenso(self._catalogo(), []))

    def test_umbral_baja_si_hay_menos_de_tres(self):
        catalogo = [
            item("a", 1.5, prob=0.82),
            item("b", 1.5, prob=0.76),
            item("c", 1.5, prob=0.76),
            item("d", 1.5, prob=0.50),
        ]
        umbral, nota = resolver_umbral(catalogo)
        self.assertAlmostEqual(umbral, 0.75)
        self.assertIn("75", nota)
        self.assertIn("menos de 3", nota)

    def test_acuerdo_completa_con_votos_previos_y_no_deja_un_pick(self):
        catalogo = [
            item("a", 1.4, prob=0.90),
            item("b", 1.4, prob=0.88),
            item("c", 1.4, prob=0.85),
            item("d", 1.4, prob=0.60),
        ]
        acuerdo = cerrar_acuerdo(catalogo, [["a"], ["a"]], {"a": 2, "b": 1, "c": 1, "d": 3})
        self.assertEqual(acuerdo["ids"], ["a", "d", "b", "c"])
        self.assertIn("d", acuerdo["ids"])

        solo = cerrar_acuerdo(
            [item("a", 1.5, prob=0.91), item("b", 1.5, prob=0.40)],
            [["a"], ["a"], ["a"]],
            {},
        )
        self.assertEqual(solo["ids"], ["a", "b"])
        self.assertIn("todas", solo["nota_minimos"])
        catalogo_cambio = [item("a", 1.5, prob=0.9), item("b", 1.8, prob=0.8)]
        nuevos, aplicados = aplicar_sugerencias(
            catalogo_cambio,
            ["a"],
            [{"valido": True, "nombre": "El Escéptico", "cambios": [
                {"quitar": "a", "poner": "b", "motivo": "mejor cuota"},
            ]}],
        )
        self.assertEqual(nuevos, ["b"])
        self.assertEqual(aplicados[0]["poner"], "b")

    def test_normal_elige_por_mayor_probabilidad(self):
        catalogo = [item("bajo", 2.0, prob=0.2), item("alto", 6.0, prob=0.9)]
        normal = armar_combinada_normal(catalogo, {"bajo": 9, "alto": 1})
        self.assertTrue(normal["en_rango"])
        self.assertEqual(normal["ids"], ["alto", "bajo"])
        self.assertAlmostEqual(normal["cuota_total"], 12.0, places=2)

    def test_id_desconocido_no_entra(self):
        config.MIN_FUTBOL = 1
        config.MIN_BASQUET = 0
        consenso = armar_consenso(self._catalogo(), [["f1", "inventado"], ["f1"], ["f1"]])
        self.assertIn("f1", consenso["ids"])
        self.assertNotIn("inventado", consenso["ids"])


class TestCombinadaNormal(Base):
    def test_prefiere_la_mas_votada_dentro_del_rango(self):
        catalogo = [item("a", 5.0, valor=0.0), item("b", 2.2, valor=0.0), item("c", 5.0, valor=0.0)]
        normal = armar_combinada_normal(catalogo, {"a": 1, "b": 5, "c": 5})
        self.assertTrue(normal["en_rango"])
        self.assertEqual(normal["ids"], ["b", "c"])
        self.assertAlmostEqual(normal["cuota_total"], 11.0, places=2)
        self.assertIn("entra en el rango", normal["mensaje"])

    def test_limites_inclusivos(self):
        justa = armar_combinada_normal([item("a", 10.0)], {"a": 1})
        techo = armar_combinada_normal([item("a", 12.0)], {"a": 1})
        fuera = armar_combinada_normal([item("a", 12.01)], {"a": 1})
        self.assertTrue(justa["en_rango"])
        self.assertTrue(techo["en_rango"])
        self.assertFalse(fuera["en_rango"])
        self.assertIn("Ninguna combinación entra en el rango", fuera["mensaje"])

    def test_si_no_entra_muestra_la_mas_cercana(self):
        catalogo = [item("a", 6.0, valor=0.1), item("b", 6.0, valor=0.1)]
        normal = armar_combinada_normal(catalogo, {"a": 5, "b": 4})
        self.assertFalse(normal["en_rango"])
        self.assertEqual(normal["ids"], ["a"])
        self.assertAlmostEqual(normal["distancia"], 4.0, places=2)
        self.assertIn("más cercana", normal["mensaje"])

    def test_empate_de_votos_se_decide_por_valor(self):
        catalogo = [item("a", 5.0, valor=0.01), item("b", 2.2, valor=0.2), item("c", 5.0, valor=0.5)]
        # a*b = 11 votos 4 valor 0.21; b*c = 11 votos 4 valor 0.70
        normal = armar_combinada_normal(catalogo, {"a": 2, "b": 2, "c": 2})
        self.assertTrue(normal["en_rango"])
        self.assertEqual(set(normal["ids"]), {"b", "c"})

    def test_anade_una_seleccion_de_fuera_del_tope(self):
        config.BUSQUEDA_NORMAL_CANDIDATOS = 2
        catalogo = [item("s1", 2.0), item("s2", 2.0), item("s3", 3.0)]
        normal = armar_combinada_normal(catalogo, {"s1": 10, "s2": 9, "s3": 1})
        self.assertTrue(normal["en_rango"])
        self.assertEqual(normal["ids"], ["s1", "s2", "s3"])
        self.assertAlmostEqual(normal["cuota_total"], 12.0, places=2)


class TestDebateFlujo(Base):
    def test_sin_claves_omite_y_anota_los_roles(self):
        combinada = combinada_ejemplo()
        resultado = ejecutar_debate(combinada, contexto_de(combinada))
        self.assertFalse(resultado["activo"])
        self.assertIn("al menos 2", resultado["motivo"])
        roles = {item["rol"] for item in resultado["omitidos"]}
        self.assertEqual(roles, {
            "Especialista de Fútbol", "Especialista de Básquet", "El Escéptico",
        })
        self.assertIsNone(resultado["combinada_normal"])
        self.assertEqual(resultado["llamadas"], 0)

    def test_una_sola_clave_no_abre_el_debate(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        combinada = combinada_ejemplo()
        resultado = ejecutar_debate(combinada, contexto_de(combinada))
        self.assertFalse(resultado["activo"])
        self.assertEqual(resultado["disponibles"][0]["rol"], "Especialista de Fútbol")
        omitidos = {item["rol"] for item in resultado["omitidos"]}
        self.assertEqual(omitidos, {"Especialista de Básquet", "El Escéptico"})
        self.assertNotIn(SECRETO_GEMINI, json.dumps(resultado))

    def test_simulado_en_la_combinada_de_ejemplo(self):
        os.environ["DEBATE_SIMULADO"] = "1"
        combinada = combinada_ejemplo()
        resultado = ejecutar_debate(combinada, contexto_de(combinada))
        self.assertTrue(resultado["activo"])
        self.assertTrue(resultado["debate_simulado"])
        self.assertEqual(resultado["llamadas"], 13)
        self.assertEqual(len(resultado["rondas"]), 5)
        self.assertEqual([p["rol"] for p in resultado["disponibles"]], [
            "Especialista de Fútbol", "Especialista de Básquet", "El Escéptico",
        ])
        r1 = {p["clave"]: p for p in resultado["rondas"][0]["participantes"]}
        r2 = {p["clave"]: p for p in resultado["rondas"][1]["participantes"]}
        self.assertEqual(r1["gemini"]["modelo"], config.MODELOS_GEMINI[0])
        self.assertEqual(r1["gemini"]["modelos_intentados"], [config.MODELOS_GEMINI[0]])
        self.assertEqual(r1["gemini"]["combinada"], ["s1", "s2"])
        self.assertEqual(r2["gemini"]["combinada"], ["s1"])
        self.assertEqual(r2["groq"]["combinada"], ["s1"])
        self.assertEqual(r2["openrouter"]["combinada"], ["s1"])
        desacuerdos = [
            a for a in r2["openrouter"]["argumentos"]
            if a["id"] == "s2" and a["postura"] == "en_desacuerdo"
        ]
        self.assertTrue(desacuerdos)
        self.assertIn("no veto", desacuerdos[0]["motivo"])
        self.assertEqual(resultado["consenso"]["ids"], ["s1", "s2"])
        self.assertEqual(resultado["consenso"]["sin_modelo"], ["s1", "s2"])
        self.assertIn("sin modelo", resultado["consenso"]["nota_umbral"])
        self.assertFalse(resultado["combinada_normal"]["en_rango"])
        self.assertIn("Ninguna combinación entra en el rango", resultado["combinada_normal"]["mensaje"])
        self.assertEqual(resultado["combinada_normal"]["ids"], ["s1", "s2"])
        self.assertEqual(resultado["combinada_final"]["ids"], ["s1", "s2"])
        self.assertIn("Riesgo", resultado["combinada_final"]["comentario_riesgo"])
        self.assertNotIn("veredicto_jefe", resultado["combinada_final"])
        self.assertEqual(resultado["combinada_normal"]["veredicto"], "SIN DATOS SUFICIENTES")
        self.assertAlmostEqual(resultado["combinada_normal"]["cuota_total"], 2.96, places=2)
        self.assertNotIn("combinada_grande", resultado)

    def test_simulado_puede_caer_en_el_rango(self):
        os.environ["DEBATE_SIMULADO"] = "1"
        combinada = {"selecciones": [
            {"deporte": "Fútbol", "evento": "A vs B", "fecha": "2026-12-20",
             "mercado": "1X2", "seleccion": "A", "cuota": 2.0},
            {"deporte": "Fútbol", "evento": "C vs D", "fecha": "2026-12-20",
             "mercado": "1X2", "seleccion": "C", "cuota": 2.2},
            {"deporte": "Baloncesto", "evento": "E vs F", "fecha": "2026-12-20",
             "mercado": "Ganador", "seleccion": "E", "cuota": 1.5},
            {"deporte": "Baloncesto", "evento": "G vs H", "fecha": "2026-12-20",
             "mercado": "Ganador", "seleccion": "G", "cuota": 1.6},
        ]}
        resultado = ejecutar_debate(combinada, contexto_de(combinada))
        self.assertTrue(resultado["combinada_normal"]["en_rango"])
        self.assertAlmostEqual(resultado["combinada_normal"]["cuota_total"], 10.56, places=2)
        self.assertIn("entra en el rango", resultado["combinada_normal"]["mensaje"])
        self.assertTrue(resultado["combinada_final"]["ids"])
        self.assertTrue(resultado["combinada_final"]["comentario_riesgo"])

    def test_json_invalido_no_se_atribuye_ni_se_reenvia(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        vistos = []

        def transporte(proveedor, mensajes):
            vistos.append(mensajes[-1]["content"])
            if proveedor["clave"] == "gemini":
                return "esto no es json"
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })

        combinada = combinada_ejemplo()
        resultado = ejecutar_debate(combinada, contexto_de(combinada), transporte=transporte)
        gemini = resultado["rondas"][0]["participantes"][0]
        self.assertEqual(gemini["clave"], "gemini")
        self.assertFalse(gemini["valido"])
        self.assertIsNone(gemini["combinada"])
        self.assertEqual(gemini["error"], "JSON inválido")
        reenvios = [texto for texto in vistos if "RONDA 2" in texto]
        self.assertTrue(reenvios)
        for texto in reenvios:
            self.assertNotIn("esto no es json", texto)
        self.assertEqual(resultado["consenso"]["ids"], ["s1", "s2"])
        self.assertGreater(resultado["consenso"]["votos"].get("s1", 0), 0)
        self.assertIn("El Escéptico", {p["rol"] for p in resultado["omitidos"]})

    def test_reintenta_una_vez_y_no_guarda_la_clave(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        intentos = {}

        def transporte(proveedor, mensajes):
            intentos[proveedor["clave"]] = intentos.get(proveedor["clave"], 0) + 1
            if intentos[proveedor["clave"]] == 1:
                raise urllib.error.HTTPError(
                    "https://example.test/chat/completions",
                    429, "Too Many Requests", {}, io.BytesIO(b""),
                )
            clave = os.environ[proveedor["variable_clave"]]
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "clave " + clave},
                "nota_minimos": "",
                "argumentos": [],
            })

        combinada = combinada_ejemplo()
        resultado = ejecutar_debate(combinada, contexto_de(combinada), transporte=transporte)
        gemini = resultado["rondas"][0]["participantes"][0]
        groq = resultado["rondas"][0]["participantes"][1]
        self.assertTrue(gemini["valido"])
        self.assertTrue(groq["valido"])
        self.assertEqual(gemini["modelo"], config.MODELOS_GEMINI[0])
        self.assertEqual(gemini["modelos_intentados"], [config.MODELOS_GEMINI[0], config.MODELOS_GEMINI[0]])
        self.assertEqual(groq["modelo"], config.MODELOS_GROQ[0])
        self.assertGreaterEqual(resultado["llamadas"], 6)
        volcado = json.dumps(resultado, ensure_ascii=False)
        self.assertNotIn(SECRETO_GEMINI, volcado)
        self.assertNotIn(SECRETO_GROQ, volcado)
        self.assertNotIn("Bearer", volcado)
        self.assertIn("***", volcado)

    def test_dos_fallos_omiten_la_ronda(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ

        def transporte(proveedor, mensajes):
            raise urllib.error.HTTPError(
                "https://example.test/chat/completions", 429, "Too Many Requests", {}, io.BytesIO(b""),
            )

        combinada = combinada_ejemplo()
        resultado = ejecutar_debate(combinada, contexto_de(combinada), transporte=transporte)
        self.assertTrue(resultado["activo"])
        por_clave = {"gemini": config.MODELOS_GEMINI, "groq": config.MODELOS_GROQ}
        def esperados(modelos):
            return [modelos[0], modelos[0]] + list(modelos[1:])

        self.assertEqual(
            resultado["llamadas"],
            sum(len(esperados(m)) for m in por_clave.values()) * 4
            + len(esperados(por_clave["groq"])) + len(esperados(por_clave["gemini"])),
        )
        self.assertEqual(resultado["consenso"]["ids"], ["s1", "s2"])
        for ronda in resultado["rondas"]:
            for p in ronda["participantes"]:
                self.assertFalse(p["valido"])
                self.assertIsNone(p["combinada"])
                self.assertIsNone(p["modelo"])
                self.assertEqual(p["error"], "HTTP 429")
                self.assertEqual(p["texto"], "")
                self.assertEqual(p["modelos_intentados"], esperados(por_clave[p["clave"]]))

    def test_503_prueba_el_siguiente_modelo(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        vistos = []

        def transporte(proveedor, mensajes):
            vistos.append((proveedor["clave"], proveedor["modelo"]))
            if proveedor["clave"] == "gemini" and proveedor["modelo"] == config.MODELOS_GEMINI[0]:
                raise urllib.error.HTTPError(
                    "https://example.test/chat/completions",
                    503, "model is currently experiencing high demand", {}, io.BytesIO(b""),
                )
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })

        resultado = ejecutar_debate(combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte)
        gemini = resultado["rondas"][0]["participantes"][0]
        self.assertTrue(gemini["valido"])
        self.assertEqual(gemini["modelo"], config.MODELOS_GEMINI[1])
        self.assertEqual(gemini["modelos_intentados"], [
            config.MODELOS_GEMINI[0], config.MODELOS_GEMINI[0], config.MODELOS_GEMINI[1],
        ])
        self.assertNotIn(config.MODELOS_GEMINI[2], gemini["modelos_intentados"])
        self.assertEqual(
            [modelo for clave, modelo in vistos if clave == "gemini"][:3],
            [config.MODELOS_GEMINI[0], config.MODELOS_GEMINI[0], config.MODELOS_GEMINI[1]],
        )
        groq = resultado["rondas"][0]["participantes"][1]
        self.assertEqual(groq["modelo"], config.MODELOS_GROQ[0])
        self.assertEqual(groq["modelos_intentados"], [config.MODELOS_GROQ[0]])

    def test_401_no_cambia_de_modelo(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ

        def transporte(proveedor, mensajes):
            raise urllib.error.HTTPError(
                "https://example.test/chat/completions", 401, "Unauthorized", {}, io.BytesIO(b""),
            )

        resultado = ejecutar_debate(combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte)
        self.assertEqual(resultado["llamadas"], 10)
        gemini = resultado["rondas"][0]["participantes"][0]
        self.assertIsNone(gemini["modelo"])
        self.assertEqual(gemini["error"], "HTTP 401")
        self.assertEqual(gemini["modelos_intentados"], [config.MODELOS_GEMINI[0]])

    def test_guarda_el_cuerpo_del_error_sin_la_clave(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        basura = ("parametro no soportado " + SECRETO_GEMINI + " ") * 30

        def transporte(proveedor, mensajes):
            raise urllib.error.HTTPError(
                "https://example.test", 400, "Bad Request", {},
                io.BytesIO(basura.encode("utf-8")),
            )

        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        errores = resultado["rondas"][0]["participantes"][0]["errores"]
        self.assertTrue(errores)
        self.assertEqual(errores[0]["error"], "HTTP 400")
        self.assertLessEqual(len(errores[0]["cuerpo"]), 300)
        self.assertIn("parametro no soportado", errores[0]["cuerpo"])
        self.assertNotIn(SECRETO_GEMINI, errores[0]["cuerpo"])
        self.assertNotIn(SECRETO_GEMINI, json.dumps(resultado))
        self.assertIn("***", errores[0]["cuerpo"])

    def test_404_y_413_pasan_al_siguiente_sin_reintentar(self):
        for codigo in (404, 413, 400):
            with self.subTest(codigo=codigo):
                os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
                os.environ["GROQ_API_KEY"] = SECRETO_GROQ
                vistos = []

                def transporte(proveedor, mensajes, codigo=codigo, vistos=vistos):
                    vistos.append(proveedor["modelo"])
                    primero = config.MODELOS_GEMINI[0]
                    if proveedor["clave"] == "gemini" and proveedor["modelo"] == primero:
                        raise urllib.error.HTTPError(
                            "https://example.test", codigo, "error", {}, io.BytesIO(b""),
                        )
                    return json.dumps({
                        "combinada": ["s1"],
                        "razones": {"s1": "dato de la mesa"},
                        "nota_minimos": "",
                        "argumentos": [],
                    })

                resultado = ejecutar_debate(
                    combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
                )
                gemini = resultado["rondas"][0]["participantes"][0]
                self.assertTrue(gemini["valido"])
                self.assertEqual(gemini["modelo"], config.MODELOS_GEMINI[1])
                self.assertEqual(gemini["modelos_intentados"], [
                    config.MODELOS_GEMINI[0], config.MODELOS_GEMINI[1],
                ])
                gemini_vistos = [m for m in vistos if m in config.MODELOS_GEMINI]
                self.assertEqual(gemini_vistos[:2], [config.MODELOS_GEMINI[0], config.MODELOS_GEMINI[1]])

    def test_json_invalido_prueba_el_siguiente_modelo(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ

        def transporte(proveedor, mensajes):
            if proveedor["clave"] == "gemini" and proveedor["modelo"] == config.MODELOS_GEMINI[0]:
                return "razonamiento largo sin el objeto pedido"
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })

        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        gemini = resultado["rondas"][0]["participantes"][0]
        self.assertTrue(gemini["valido"])
        self.assertEqual(gemini["modelo"], config.MODELOS_GEMINI[1])
        self.assertEqual(gemini["combinada"], ["s1"])

    def test_extrae_el_ultimo_json(self):
        texto = (
            "Razono {esto no cierra\n"
            "y sigo.\n"
            + json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })
            + "\ntexto de más {\"nota\": 1}"
        )
        datos = interpretar_respuesta(texto, {"s1"})
        self.assertEqual(datos["combinada"], ["s1"])

    def test_prompt_compacto_sin_ficha_cruda(self):
        combinada = {"selecciones": []}
        for n in range(20):
            combinada["selecciones"].append({
                "deporte": "Fútbol",
                "evento": f"Equipo {n} vs Rival {n}",
                "fecha": "2026-12-20",
                "mercado": "1X2",
                "seleccion": f"Equipo {n}",
                "cuota": 1.5,
            })
        datos = {}
        fuente = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams/123/schedule"
        for i in range(20):
            datos[i] = {
                "fuente": fuente,
                "aciertos": [True, False, True, True, False, True, True, True, False, True] * 2,
                "enfrentamientos": [True, False, True],
            }
        contexto = contexto_de(combinada)
        contexto["datos"] = datos
        catalogo = preparar_catalogo(combinada, contexto)
        mensajes = _mensajes(_proveedores()[0], 1, catalogo, contexto, None, [])
        texto = mensajes[0]["content"] + "\n" + mensajes[1]["content"]
        self.assertNotIn("site.api.espn.com", texto)
        self.assertNotIn(fuente, texto)
        self.assertIn("10/15", texto)
        self.assertLess(len(texto), 12000)

    def test_peticion_gemini_nativa_y_topes(self):
        os.environ["GEMINI_API_KEY"] = "AQ.test-key-12345678"
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        os.environ["OPENROUTER_API_KEY"] = "or-test-SECRET-xyz"
        proveedores = {p["clave"]: p for p in _proveedores()}
        gemini = dict(proveedores["gemini"])
        gemini["modelo"] = "gemini-flash-latest"
        url, cabeceras, cuerpo = construir_peticion(gemini, [
            {"role": "system", "content": "sistema"},
            {"role": "user", "content": "usuario"},
        ])
        self.assertTrue(url.endswith("/models/gemini-flash-latest:generateContent"))
        self.assertNotIn("openai", url)
        self.assertNotIn("AQ.test-key-12345678", url)
        self.assertEqual(cabeceras["X-goog-api-key"], "AQ.test-key-12345678")
        self.assertNotIn("Authorization", cabeceras)
        self.assertEqual(cuerpo["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(cuerpo["generationConfig"]["maxOutputTokens"], 1500)
        self.assertEqual(cuerpo["contents"], [{"parts": [{"text": "usuario"}]}])
        self.assertEqual(cuerpo["systemInstruction"], {"parts": [{"text": "sistema"}]})

        groq = dict(proveedores["groq"])
        groq["modelo"] = groq["modelos"][0]
        _, _, cuerpo_groq = construir_peticion(groq, [
            {"role": "system", "content": "Eres el analista."},
            {"role": "user", "content": "Elige picks."},
        ])
        self.assertEqual(set(cuerpo_groq), {
            "model", "messages", "max_completion_tokens", "response_format", "reasoning_effort",
        })
        self.assertEqual(cuerpo_groq["max_completion_tokens"], 1500)
        self.assertEqual(cuerpo_groq["response_format"], {"type": "json_object"})
        self.assertEqual(cuerpo_groq["reasoning_effort"], "low")
        self.assertNotIn("reasoning", cuerpo_groq)
        self.assertNotIn("max_tokens", cuerpo_groq)
        self.assertNotIn("temperature", cuerpo_groq)
        self.assertTrue(any("JSON" in m["content"] for m in cuerpo_groq["messages"]))
        self.assertEqual(cuerpo_groq["messages"][0]["role"], "system")
        self.assertEqual(cuerpo_groq["messages"][1]["role"], "user")

        router = dict(proveedores["openrouter"])
        router["modelo"] = router["modelos"][0]
        _, _, cuerpo_router = construir_peticion(router, [])
        self.assertEqual(cuerpo_router["max_tokens"], 4000)
        self.assertEqual(cuerpo_router["response_format"], {"type": "json_object"})
        self.assertEqual(cuerpo_router["reasoning"]["exclude"], True)
        self.assertEqual(cuerpo_router["reasoning"]["effort"], "low")

        texto = texto_de_gemini({
            "candidates": [{"content": {"parts": [{"text": "{\"combinada\":[\"s1\"]}"}, {"thought": True}]}}],
        })
        self.assertIn("combinada", texto)

    def test_no_cuenta_valor_negativo(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ

        def transporte(proveedor, mensajes):
            if proveedor["clave"] == "groq":
                return json.dumps({
                    "combinada": ["s1", "s2"],
                    "razones": {"s1": "entra", "s2": "valor negativo, no lo apoyo"},
                    "nota_minimos": "",
                    "argumentos": [],
                })
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })

        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        self.assertGreater(resultado["consenso"]["votos"].get("s1", 0), 0)
        self.assertEqual(resultado["consenso"]["votos"].get("s2", 0), 0)
        self.assertIn("s1", resultado["consenso"]["ids"])

    def test_429_de_modelo_gratis_pasa_al_siguiente(self):
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        os.environ["OPENROUTER_API_KEY"] = "or-test-SECRET-xyz"
        primero = config.MODELOS_OPENROUTER[0]
        siguiente = config.MODELOS_OPENROUTER[1]

        def transporte(proveedor, mensajes):
            if proveedor["clave"] == "openrouter" and proveedor["modelo"] == primero:
                raise urllib.error.HTTPError(
                    "https://openrouter.ai/api/v1/chat/completions",
                    429, "Too Many Requests", {},
                    io.BytesIO(b'{"error":"temporarily rate-limited upstream"}'),
                )
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })

        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        esc = [p for p in resultado["rondas"][0]["participantes"] if p["clave"] == "openrouter"][0]
        self.assertTrue(esc["valido"])
        self.assertEqual(esc["modelo"], siguiente)
        self.assertEqual(esc["modelos_intentados"][:2], [primero, siguiente])
        self.assertEqual(esc["modelos_intentados"].count(primero), 1)
        self.assertIn("rate-limited", esc["errores"][0]["cuerpo"])

    def test_aviso_si_solo_responde_uno(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ

        def transporte(proveedor, mensajes):
            if proveedor["clave"] == "groq":
                raise urllib.error.HTTPError(
                    "https://example.test", 401, "Unauthorized", {}, io.BytesIO(b""),
                )
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })

        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        self.assertEqual(resultado["aviso"], "DEBATE INCOMPLETO: solo respondió Gemini")

    def test_hilo_lento_no_bloquea_el_debate(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        config.TIEMPO_RONDA_1 = 0.25
        config.TIEMPO_RONDA_2 = 0.25
        config.TIEMPO_RONDA_3 = 0.25
        config.TIEMPO_RONDA_4 = 0.25
        config.TIEMPO_JEFE = 0.25

        def transporte(proveedor, mensajes):
            time.sleep(300)
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "tarde"},
                "nota_minimos": "",
                "argumentos": [],
            })

        inicio = time.monotonic()
        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        tardó = time.monotonic() - inicio
        presupuesto = (config.TIEMPO_RONDA_1 + config.TIEMPO_RONDA_2 + config.TIEMPO_RONDA_3
                       + config.TIEMPO_RONDA_4 + config.TIEMPO_JEFE)
        self.assertLess(tardó, presupuesto + 2)
        self.assertTrue(resultado["tiempo_agotado"])
        self.assertIn("tiempo agotado", resultado["motivo"])

    def test_tiempo_agotado_no_empieza(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        config.TIEMPO_MAX_DEBATE = 0

        def transporte(proveedor, mensajes):
            raise AssertionError("no debía llamar con el tiempo agotado")

        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        self.assertTrue(resultado["tiempo_agotado"])
        self.assertIn("tiempo agotado", resultado["motivo"])
        self.assertEqual(resultado["llamadas"], 0)
        self.assertEqual(resultado["consenso"]["ids"], ["s1", "s2"])
        self.assertTrue(all(
            p.get("error") == "tiempo agotado"
            for ronda in resultado["rondas"] for p in ronda["participantes"]
        ))

    def test_tiempo_agotado_cierra_con_la_ronda_1(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ
        config.TIEMPO_MAX_DEBATE = 10
        config.TIEMPO_RONDA_1 = 2
        config.TIEMPO_RONDA_2 = 0.3

        def transporte(proveedor, mensajes):
            if "RONDA 2" in mensajes[-1]["content"]:
                time.sleep(300)
            return json.dumps({
                "combinada": ["s1"],
                "razones": {"s1": "dato de la mesa"},
                "nota_minimos": "",
                "argumentos": [],
            })

        resultado = ejecutar_debate(
            combinada_ejemplo(), contexto_de(combinada_ejemplo()), transporte=transporte,
        )
        self.assertTrue(resultado["tiempo_agotado"])
        self.assertIn("tiempo agotado", resultado["motivo"])
        self.assertGreaterEqual(resultado["llamadas"], 4)
        self.assertTrue(all(p.get("valido") for p in resultado["rondas"][0]["participantes"]))
        self.assertTrue(all(
            p.get("error") == "tiempo agotado" for p in resultado["rondas"][1]["participantes"]
        ))
        self.assertEqual(resultado["consenso"]["ids"], ["s1", "s2"])
        self.assertEqual(resultado["combinada_final"]["ids"], ["s1"])

    def test_ruta_de_la_combinada(self):
        os.environ["COMBINADA_ENTRADA"] = "entrada/otra.json"
        self.assertEqual(ruta_entrada([]).as_posix(), "entrada/otra.json")
        self.assertEqual(ruta_entrada(["carpeta/mia.json"]).as_posix(), "carpeta/mia.json")
        os.environ.pop("COMBINADA_ENTRADA", None)
        self.assertEqual(ruta_entrada([]), config.ARCHIVO_ENTRADA)

    def test_interruptor_apagado(self):
        config.USAR_DEBATE_IA = False
        os.environ["DEBATE_SIMULADO"] = "1"
        resultado = ejecutar_debate(combinada_ejemplo(), contexto_de(combinada_ejemplo()))
        self.assertFalse(resultado["activo"])
        self.assertIn("USAR_DEBATE_IA", resultado["motivo"])


class TestMain(Base):
    def setUp(self):
        super().setUp()
        self.informes = RAIZ / "informes"
        self.historial = RAIZ / "datos" / "historial.json"
        if self.informes.exists():
            self._antes = {p.name for p in self.informes.glob("informe_*.json")}
        else:
            self._antes = set()
        if self.historial.exists():
            self._historial = self.historial.read_text(encoding="utf-8")
        else:
            self._historial = None

    def tearDown(self):
        if self.informes.exists():
            for ruta in self.informes.glob("informe_*.json"):
                if ruta.name not in self._antes:
                    ruta.unlink()
        if self._historial is None:
            if self.historial.exists():
                self.historial.unlink()
        else:
            self.historial.write_text(self._historial, encoding="utf-8")
        super().tearDown()

    def _ejecutar(self, extra, args=None):
        env = os.environ.copy()
        for clave in CLAVES + ("DEBATE_SIMULADO",):
            env.pop(clave, None)
        env.update(extra)
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run(
            [sys.executable, "main.py", *(args or [])],
            cwd=RAIZ,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
        )

    def _informe_nuevo(self):
        nuevos = [p for p in self.informes.glob("informe_*.json") if p.name not in self._antes]
        self.assertTrue(nuevos)
        return json.loads(max(nuevos, key=lambda p: p.stat().st_mtime).read_text(encoding="utf-8"))

    def test_main_sin_claves(self):
        proc = self._ejecutar({})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("VEREDICTO", proc.stdout)
        self.assertIn("Debate omitido", proc.stdout)
        self.assertIn("Especialista de Fútbol", proc.stdout)
        self.assertIn("El Escéptico", proc.stdout)
        self.assertNotIn("COMBINADA NORMAL", proc.stdout)
        informe = self._informe_nuevo()
        self.assertFalse(informe["debate"]["activo"])
        self.assertNotIn(SECRETO_GEMINI, json.dumps(informe))

    def test_main_simulado(self):
        proc = self._ejecutar({"DEBATE_SIMULADO": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Debate simulado", proc.stdout)
        self.assertIn("Especialista de Fútbol", proc.stdout)
        self.assertIn("Especialista de Básquet", proc.stdout)
        self.assertIn("El Escéptico", proc.stdout)
        self.assertIn("COMBINADA FINAL", proc.stdout)
        self.assertNotIn("COMBINADA GRANDE", proc.stdout)
        self.assertIn("COMBINADA NORMAL", proc.stdout)
        self.assertIn("Ninguna combinación entra en el rango", proc.stdout)
        self.assertNotIn("simulación", proc.stdout)
        self.assertIn("sin modelo", proc.stdout)
        self.assertNotIn("APRUEBO", proc.stdout)
        informe = self._informe_nuevo()
        self.assertTrue(informe["debate"]["activo"])
        self.assertIn("combinada_normal", informe["debate"])
        self.assertEqual(len(informe["debate"]["rondas"]), 5)
        self.assertFalse(informe["debate"]["combinada_normal"]["en_rango"])
        self.assertTrue(informe["debate"]["combinada_normal"]["veredicto"])

    def test_main_sin_cuotas(self):
        ruta = RAIZ / "entrada" / "_sin_cuotas_test.json"
        ruta.write_text(json.dumps(_sin_cuotas_lista()), encoding="utf-8")
        try:
            proc = self._ejecutar({"DEBATE_SIMULADO": "1"}, ["--sin-cuotas", str(ruta)])
        finally:
            ruta.unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("sin cuota", proc.stdout.lower())
        self.assertIn("no aplica", proc.stdout)
        self.assertNotIn(SECRETO_GEMINI, proc.stdout)


def _sin_cuotas_lista():
    base = {
        "deporte": "Fútbol",
        "evento": "A vs B",
        "fecha": "2026-12-20",
        "mercado": "1X2",
        "seleccion": "A",
    }
    otra = dict(base)
    otra["evento"] = "C vs D"
    otra["seleccion"] = "C"
    return {"selecciones": [base, otra]}


class TestSinCuotas(Base):
    def test_sin_cuota_en_el_archivo_activa_el_modo(self):
        datos = _sin_cuotas_lista()
        self.assertTrue(modo_sin_cuotas(datos, []))
        errores, _ = validar_combinada(datos, sin_cuotas=True)
        self.assertEqual(errores, [])

    def test_con_cuotas_sigue_pidiendo_cuota(self):
        datos = _sin_cuotas_lista()
        for sel in datos["selecciones"]:
            sel["cuota"] = 1.8
        self.assertFalse(modo_sin_cuotas(datos, []))
        self.assertTrue(modo_sin_cuotas(datos, ["--sin-cuotas"]))
        self.assertTrue(pide_sin_cuotas(["--sin-cuotas", "entrada/x.json"]))
        del datos["selecciones"][1]["cuota"]
        errores, _ = validar_combinada(datos, sin_cuotas=False)
        self.assertTrue(any("cuota" in e for e in errores))

    def test_el_flag_no_pisa_la_ruta(self):
        self.assertEqual(
            ruta_entrada(["--sin-cuotas", "carpeta/mia.json"]).as_posix(),
            "carpeta/mia.json",
        )

    def test_la_mesa_no_calcula_cuota_ni_valor(self):
        ctx = Director().ejecutar(_sin_cuotas_lista(), {}, modo_sin_cuotas=True)
        self.assertIsNone(ctx["cuota_total"])
        self.assertIsNone(ctx["valor_esperado"])
        self.assertEqual(ctx["veredicto"], "SIN CUOTA")
        self.assertTrue(any("sin cuota" in op.resumen.lower() for op in ctx["opiniones"]))

    def test_el_debate_no_filtra_por_valor_ni_arma_rango(self):
        os.environ["DEBATE_SIMULADO"] = "1"
        combinada = _sin_cuotas_lista()
        contexto = {
            "datos": {},
            "probabilidades": {},
            "opiniones": [],
            "cuota_total": None,
            "valor_esperado": None,
            "veredicto": "SIN CUOTA",
            "modo_sin_cuotas": True,
        }
        catalogo = preparar_catalogo(combinada, contexto)
        texto = "\n".join(m["content"] for m in _mensajes(_proveedores()[0], 1, catalogo, contexto, None, []))
        self.assertIn("NO hay cuotas", texto)
        self.assertIn("probabilidad deportiva", texto)
        self.assertIn("valor negativo", texto)
        jefe = "\n".join(m["content"] for m in _mensajes(_proveedores()[1], 5, catalogo, contexto, None, []))
        self.assertIn("NO hay cuotas", jefe)
        r4 = "\n".join(m["content"] for m in _mensajes(_proveedores()[2], 4, catalogo, contexto, None, []))
        self.assertIn("no por cuota", r4)
        resultado = ejecutar_debate(combinada, contexto)
        self.assertTrue(resultado["modo_sin_cuotas"])
        self.assertIn("no aplica", resultado["combinada_normal"]["mensaje"])
        self.assertEqual(resultado["combinada_normal"]["ids"], [])
        self.assertIsNone(resultado["combinada_final"]["cuota_total"])
        self.assertIsNone(resultado["combinada_final"]["valor_esperado"])
        self.assertTrue(resultado["consenso"]["ids"])

    def test_valor_negativo_no_saca_el_pick(self):
        os.environ["GEMINI_API_KEY"] = SECRETO_GEMINI
        os.environ["GROQ_API_KEY"] = SECRETO_GROQ

        def transporte(proveedor, mensajes):
            if proveedor["clave"] == "groq":
                return json.dumps({
                    "combinada": ["s1", "s2"],
                    "razones": {"s1": "entra", "s2": "valor negativo, no lo apoyo"},
                    "argumentos": [],
                })
            return json.dumps({
                "combinada": ["s1", "s2"],
                "razones": {"s1": "ok", "s2": "ok"},
                "argumentos": [],
            })

        combinada = combinada_ejemplo()
        for sel in combinada["selecciones"]:
            sel.pop("cuota")
        contexto = {
            "datos": {},
            "probabilidades": {},
            "opiniones": [],
            "cuota_total": None,
            "valor_esperado": None,
            "modo_sin_cuotas": True,
        }
        resultado = ejecutar_debate(combinada, contexto, transporte=transporte)
        self.assertGreater(resultado["consenso"]["votos"].get("s2", 0), 0)
        self.assertIn("s2", resultado["consenso"]["ids"])


if __name__ == "__main__":
    unittest.main()

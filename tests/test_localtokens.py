"""Pruebas de LocalTokens: sin red ni stdio reales. `python3 -m unittest`."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from localtokens.nucleo import OllamaError, Red  # noqa: E402
from localtokens.servidor import PREDETERMINADA, LocalTokens, atender  # noqa: E402


class NodoFalso:
    def __init__(self, url, modelos, falla=False):
        self.base_url = url
        self._modelos = modelos
        self.falla = falla
        self.llamadas = 0

    def tags(self):
        if self.falla:
            raise OllamaError("nodo caído")
        return self._modelos

    def chat(self, model, messages, temperature=0.7):
        self.llamadas += 1
        if self.falla:
            raise OllamaError("nodo caído")
        return f"respuesta de {self.base_url}"


def red_falsa(nodos, local=None):
    red = Red([])
    red.nodos = nodos
    red.local = local
    return red


class TestRed(unittest.TestCase):
    def test_el_nodo_local_va_ultimo(self):
        local = NodoFalso("http://localhost", ["m"])
        w1 = NodoFalso("http://w1", ["m"])
        w2 = NodoFalso("http://w2", ["m"])
        red = red_falsa([local, w1, w2], local)
        for _ in range(4):
            red.chat("m", [])
        self.assertEqual(local.llamadas, 0)
        self.assertEqual((w1.llamadas, w2.llamadas), (2, 2))

    def test_el_local_sirve_si_es_el_unico_con_el_modelo(self):
        local = NodoFalso("http://localhost", ["solo-local"])
        w1 = NodoFalso("http://w1", ["m"])
        red = red_falsa([local, w1], local)
        self.assertEqual(red.chat("solo-local", []),
                         "respuesta de http://localhost")

    def test_failover_y_marca_de_caido(self):
        a = NodoFalso("http://a", ["m"])
        b = NodoFalso("http://b", ["m"])
        red = red_falsa([a, b])
        a.falla = True
        red._tags["http://a"] = (9e12, {"m"})
        red._tags["http://b"] = (9e12, {"m"})
        red._turno["m"] = 0
        self.assertEqual(red.chat("m", []), "respuesta de http://b")
        self.assertEqual(red._tags["http://a"][1], set())

    def test_alias(self):
        w = NodoFalso("http://w", ["llama3.2:3b"])
        red = red_falsa([w])
        red.alias = {"eco": "llama3.2:3b"}
        self.assertEqual(red.chat("eco", []), "respuesta de http://w")

    def test_paralelo_no_reparte_al_local(self):
        local = NodoFalso("http://localhost", ["m"])
        w1 = NodoFalso("http://w1", ["m"])
        w2 = NodoFalso("http://w2", ["m"])
        red = red_falsa([local, w1, w2], local)
        respuestas = red.paralelo("m", list("abcdef"))
        self.assertEqual(len(respuestas), 6)
        self.assertEqual(local.llamadas, 0)
        self.assertEqual(w1.llamadas + w2.llamadas, 6)

    def test_sin_nodos_con_el_modelo(self):
        red = red_falsa([NodoFalso("http://a", ["otro"])])
        with self.assertRaises(OllamaError):
            red.chat("m", [])


class RedFalsaTareas:
    def __init__(self):
        self.chats, self.lotes = [], []

    def chat(self, model, messages, temperature=0.7):
        self.chats.append((model, messages[0]["content"]))
        return f"hecho con {model}"

    def paralelo(self, model, prompts, temperature=0.7):
        self.lotes.append((model, list(prompts)))
        return [f"salida {i}" for i in range(len(prompts))]

    def estado(self):
        return [("http://w1", ["m"]), ("http://caido", [])]


class TestLocalTokens(unittest.TestCase):
    def _localtokens(self):
        registro = tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False)
        registro.close()
        os.unlink(registro.name)
        self.addCleanup(lambda: os.path.exists(registro.name)
                        and os.unlink(registro.name))
        return LocalTokens(config=dict(PREDETERMINADA), red=RedFalsaTareas(),
                       registro=registro.name)

    def test_procesar_lee_archivos_y_anota_ahorro(self):
        c = self._localtokens()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py",
                                         delete=False) as f:
            f.write("def suma(a, b):\n    return a + b\n")
        try:
            salida = c.procesar("documenta", archivos=[f.name])
        finally:
            os.unlink(f.name)
        self.assertIn("generados localmente", salida)
        self.assertIn("return a + b", c.red.chats[0][1])
        with open(c.registro) as reg:
            anotado = json.loads(reg.readline())
        self.assertGreater(anotado["tokens_lectura"], 0)
        self.assertGreater(anotado["tokens_generacion"], 0)

    def test_rutas_prohibidas(self):
        c = self._localtokens()
        for ruta in ("~/.ssh/config", "/etc/shadow", "~/p/.env",
                     "~/x/api_key.txt", "~/certs/server.key"):
            with self.assertRaises(ValueError, msg=ruta):
                c.procesar("lee", archivos=[ruta])

    def test_rutas_legitimas_no_bloqueadas(self):
        c = self._localtokens()
        with tempfile.TemporaryDirectory(suffix=".envs") as d:
            ruta = Path(d) / "informe_secretaria.py"
            ruta.write_text("x = 1\n")
            salida = c.procesar("revisa", archivos=[str(ruta)])
        self.assertIn("hecho con", salida)

    def test_lote_una_sola_llamada_paralela(self):
        c = self._localtokens()
        salida = c.lote(["a", "b", "c"])
        self.assertEqual(len(c.red.lotes), 1)
        self.assertEqual(len(c.red.lotes[0][1]), 3)
        self.assertIn("3 tareas en paralelo", salida)

    def test_respuesta_acotada(self):
        c = self._localtokens()
        c.red.paralelo = lambda m, ps, temperature=0.7: ["x" * 30_000
                                                         for _ in ps]
        salida = c.lote(["a", "b"])
        self.assertLess(len(salida), c.cfg["max_respuesta"] + 300)
        self.assertIn("acotado", salida)

    def test_protocolo_mcp(self):
        c = self._localtokens()
        r = atender(c, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-03-26"}})
        self.assertEqual(r["result"]["serverInfo"]["name"], "localtokens")
        self.assertEqual(r["result"]["protocolVersion"], "2025-03-26")
        self.assertIsNone(atender(c, {"jsonrpc": "2.0",
                                      "method": "notifications/initialized"}))
        r = atender(c, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual({t["name"] for t in r["result"]["tools"]},
                         {"procesar", "lote", "revisar_archivos",
                          "resumir_archivos", "estado"})
        r = atender(c, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "estado", "arguments": {}}})
        self.assertFalse(r["result"]["isError"])
        self.assertIn("nodos_vivos", r["result"]["content"][0]["text"])

    def test_protocolo_errores_sin_tumbar(self):
        c = self._localtokens()
        r = atender(c, {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                        "params": {"name": "_leer",
                                   "arguments": {"ruta": "/etc/passwd"}}})
        self.assertTrue(r["result"]["isError"])
        r = atender(c, {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                        "params": {"name": "procesar", "arguments": {}}})
        self.assertTrue(r["result"]["isError"])
        r = atender(c, {"jsonrpc": "2.0", "id": 6, "method": "otra/cosa"})
        self.assertIn("error", r)


class TestRecursos(unittest.TestCase):
    def test_recomendacion_por_gpu(self):
        from localtokens.recursos import recomendar
        gpu24 = {"vram_gb": 24.0, "ram_gb": 64.0, "gpu": "RTX 4090",
                 "cpu_nucleos": 16}
        codigo, texto, _ = recomendar(gpu24, [])
        self.assertEqual(codigo, "qwen2.5-coder:32b")
        gpu8 = {"vram_gb": 8.0, "ram_gb": 32.0, "gpu": "RTX 3070",
                "cpu_nucleos": 8}
        codigo, _, _ = recomendar(gpu8, [])
        self.assertEqual(codigo, "qwen2.5-coder:7b")

    def test_recomendacion_cpu_modesto(self):
        from localtokens.recursos import recomendar
        viejo = {"vram_gb": 0.0, "ram_gb": 4.0, "gpu": None,
                 "cpu_nucleos": 4}
        codigo, texto, _ = recomendar(viejo, [])
        self.assertEqual(codigo, "qwen2.5-coder:1.5b")
        self.assertEqual(texto, "llama3.2:1b")

    def test_recomendacion_prefiere_lo_presente_en_remotos(self):
        from localtokens.recursos import recomendar
        local = {"vram_gb": 0.0, "ram_gb": 30.0, "gpu": None,
                 "cpu_nucleos": 8}
        remotos = [{"url": "http://w1:11434",
                    "modelos": ["qwen2.5-coder:7b", "llama3.2:3b"]},
                   {"url": "http://w2:11434",
                    "modelos": ["deepseek-coder-v2:16b", "llama3.1:8b"]}]
        codigo, texto, _ = recomendar(local, remotos)
        self.assertEqual(codigo, "qwen2.5-coder:7b")
        self.assertEqual(texto, "llama3.1:8b")

    def test_deteccion_local_no_lanza(self):
        from localtokens.recursos import detectar_local
        info = detectar_local()
        self.assertGreaterEqual(info["cpu_nucleos"], 1)
        self.assertGreaterEqual(info["ram_gb"], 0)

    def test_inicializar_escribe_config(self):
        from localtokens.recursos import inicializar
        with tempfile.TemporaryDirectory() as d:
            destino = Path(d) / "config.json"
            config, informe = inicializar(escanear=False, escribir=True,
                                          destino=destino)
            self.assertTrue(destino.exists())
            leida = json.loads(destino.read_text())
            self.assertIn("modelo_codigo", leida)
            self.assertIn("http://localhost:11434", leida["nodos"])
            self.assertIn("recomendación", informe)


if __name__ == "__main__":
    unittest.main(verbosity=2)

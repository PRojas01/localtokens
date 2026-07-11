"""Núcleo de LocalTokens: cliente ollama y pool de nodos, solo stdlib.

Un nodo = un servidor ollama (la propia máquina o cualquier equipo de la
red local). El pool enruta cada tarea a un nodo vivo que tenga el modelo,
reparte por turnos entre los nodos remotos y usa el local solo como
último recurso: el local suele ser la máquina de trabajo (la más ocupada)
y un rezagado anula el paralelismo.
"""
import http.client
import json
import random
import threading
import time
import urllib.request

FALLOS_RED = (OSError, http.client.HTTPException)


class OllamaError(Exception):
    pass


class Ollama:
    """Un servidor ollama."""

    def __init__(self, base_url="http://localhost:11434", timeout=240,
                 keep_alive="30m"):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.keep_alive = keep_alive

    def chat(self, model, messages, temperature=0.7):
        req = urllib.request.Request(
            self.base_url + "/api/chat",
            data=json.dumps({
                "model": model, "messages": messages, "stream": False,
                "keep_alive": self.keep_alive,
                "options": {"temperature": temperature},
            }).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())["message"]["content"]
        except FALLOS_RED as e:
            raise OllamaError(f"ollama no responde en {self.base_url}: {e}") from e

    def tags(self):
        try:
            with urllib.request.urlopen(self.base_url + "/api/tags",
                                        timeout=10) as r:
                data = json.loads(r.read())
        except FALLOS_RED as e:
            raise OllamaError(f"ollama no responde en {self.base_url}: {e}") from e
        return [m["name"] for m in data.get("models", [])]

    def cargar(self, model):
        """Precalienta el modelo sin generar nada."""
        req = urllib.request.Request(
            self.base_url + "/api/generate",
            data=json.dumps({"model": model,
                             "keep_alive": self.keep_alive}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=600).read()
        except FALLOS_RED:
            pass  # precalentar nunca estorba


class Red:
    """Pool de nodos ollama con reparto, failover y paralelismo real."""

    def __init__(self, urls, ttl_sondeo=300, timeout=240, alias=None):
        self.nodos = [Ollama(u, timeout=timeout) for u in urls]
        # Convención: la primera URL es el ollama de la propia máquina.
        self.local = self.nodos[0] if self.nodos else None
        self.ttl = ttl_sondeo
        self.alias = alias or {}
        self._tags = {}   # base_url -> (ts, set de modelos); vacío = caído
        self._turno = {}  # modelo -> contador round-robin

    def _modelos(self, nodo):
        ts, modelos = self._tags.get(nodo.base_url, (0.0, set()))
        if time.time() - ts > self.ttl:
            try:
                modelos = set(nodo.tags())
            except OllamaError:
                modelos = set()
            self._tags[nodo.base_url] = (time.time(), modelos)
        return modelos

    def _marcar_caido(self, nodo):
        self._tags[nodo.base_url] = (time.time(), set())

    def _resolver(self, nodo, modelo):
        modelos = self._modelos(nodo)

        def tiene(m):
            return m in modelos or (":" not in m and f"{m}:latest" in modelos)

        if tiene(modelo):
            return modelo
        equivalente = self.alias.get(modelo)
        return equivalente if equivalente and tiene(equivalente) else None

    def _candidatos(self, modelo):
        """[(nodo, modelo_real)] vivos: remotos rotados, el local último."""
        vivos = [(n, real) for n in self.nodos
                 if (real := self._resolver(n, modelo))]
        if not vivos:
            raise OllamaError(f"ningún nodo tiene el modelo {modelo!r}")
        remotos = [c for c in vivos if c[0] is not self.local]
        locales = [c for c in vivos if c[0] is self.local]
        if not remotos:
            return locales
        # Arranque aleatorio: varios clientes MCP nacen a la vez y con
        # turno=0 todos golpearían al mismo nodo primero.
        if modelo not in self._turno:
            self._turno[modelo] = random.randrange(len(remotos))
        i = self._turno[modelo] % len(remotos)
        self._turno[modelo] = i + 1
        return remotos[i:] + remotos[:i] + locales

    def chat(self, model, messages, temperature=0.7):
        ultimo = None
        for nodo, real in self._candidatos(model):
            try:
                return nodo.chat(real, messages, temperature)
            except OllamaError as e:
                ultimo = e
                self._marcar_caido(nodo)
        raise ultimo

    def paralelo(self, model, prompts, temperature=0.7):
        """Prompts independientes repartidos entre los nodos remotos y
        ejecutados A LA VEZ. El local solo entra si no hay remotos (o
        como último recurso si caen todos)."""
        candidatos = self._candidatos(model)
        remotos = [c for c in candidatos if c[0] is not self.local]
        locales = [c for c in candidatos if c[0] is self.local]
        reparto = remotos or locales
        respuestas = [None] * len(prompts)

        def trabajar(i, prompt, desde):
            ultimo = None
            orden = [reparto[(desde + j) % len(reparto)]
                     for j in range(len(reparto))]
            if remotos:
                orden += locales
            for nodo, real in orden:
                try:
                    respuestas[i] = nodo.chat(
                        real, [{"role": "user", "content": prompt}],
                        temperature)
                    return
                except OllamaError as e:
                    ultimo = e
                    self._marcar_caido(nodo)
            respuestas[i] = f"[error] {ultimo}"

        hilos = [threading.Thread(target=trabajar, args=(i, p, i))
                 for i, p in enumerate(prompts)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        return respuestas

    def estado(self):
        return [(n.base_url, sorted(self._modelos(n))) for n in self.nodos]

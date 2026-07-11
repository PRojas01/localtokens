"""LocalTokens: servidor MCP que convierte tu máquina (o tu red local de
equipos con ollama) en un generador de tokens locales para agentes de
código como Claude Code, opencode o codex.

El agente cloud delega TAREAS DE PROCESAMIENTO acotadas — no prompts a
modelos concretos: LocalTokens decide modelo, nodo y reparto. Las dos
palancas de ahorro: los archivos se leen aquí (nunca pasan por el
contexto del agente) y la generación de volumen la hacen los nodos
locales.

Configuración (JSON), primera que exista:
  $LOCALTOKENS_CONFIG · ~/.config/localtokens/config.json · ./localtokens.json
Sin configuración funciona igual: un solo nodo en localhost:11434.
"""
import json
import os
import sys
import threading
import time
from fnmatch import fnmatch
from pathlib import Path

from .nucleo import OllamaError, Red

VERSION = "1.2"

# Barandilla contra descuidos (no es una sandbox): directorios sensibles
# por segmento exacto y nombres de archivo por patrón.
DIRS_PROHIBIDOS = {".ssh", ".gnupg", ".aws", ".kube"}
NOMBRES_PROHIBIDOS = ("shadow", "sudoers", ".env", ".env.*", "id_rsa*",
                      "id_ed25519*", "*.pem", "*.key", "credentials*",
                      "secret", "secrets", "secret.*", "secrets.*",
                      "token.*", "tokens.*", "apikey*", "api_key*")

PREDETERMINADA = {
    "nodos": ["http://localhost:11434"],
    "modelo_codigo": "qwen2.5-coder:7b",
    "modelo_texto": "llama3.2:3b",
    "alias_modelos": {},
    "timeout": 240,
    "max_por_archivo": 24_000,
    "max_archivos": 12,
    "max_respuesta": 20_000,
    "registro": "~/.local/state/localtokens/ahorro.jsonl",
    "precalentar": True,
}


def cargar_config():
    rutas = [os.environ.get("LOCALTOKENS_CONFIG"),
             Path.home() / ".config" / "localtokens" / "config.json",
             Path("localtokens.json")]
    cfg = dict(PREDETERMINADA)
    for ruta in rutas:
        if ruta and Path(ruta).expanduser().is_file():
            cfg.update(json.load(open(Path(ruta).expanduser())))
            break
    return cfg


class LocalTokens:
    """Las tareas. Separada del stdio para poder probarla sin él."""

    def __init__(self, config=None, red=None, registro=None):
        cfg = config or cargar_config()
        self.cfg = cfg
        self.modelo_codigo = cfg["modelo_codigo"]
        self.modelo_texto = cfg["modelo_texto"]
        self.red = red if red is not None else Red(
            cfg["nodos"], timeout=cfg["timeout"],
            alias=cfg.get("alias_modelos"))
        self.registro = Path(registro or cfg["registro"]).expanduser()

    # --- archivos (se leen aquí, no en el agente cloud) ---

    def _leer(self, ruta):
        limpia = Path(ruta).expanduser().resolve()
        if set(limpia.parts) & DIRS_PROHIBIDOS or any(
                fnmatch(limpia.name.lower(), p) for p in NOMBRES_PROHIBIDOS):
            raise ValueError(f"lectura prohibida: {ruta}")
        texto = limpia.read_text(errors="replace")
        tope = self.cfg["max_por_archivo"]
        if len(texto) > tope:
            texto = (texto[:tope]
                     + f"\n[... truncado: {len(texto)} caracteres en total]")
        return texto

    # --- contabilidad honesta del ahorro ---

    def _anotar(self, herramienta, entrada, salida, segundos):
        # Dos cuentas DISTINTAS (tokens ≈ caracteres/4): lectura = lo que
        # el agente nunca leyó (ahorro pleno de entrada); generacion = lo
        # que no generó (la salida cuesta ~5x la entrada) PERO la relee
        # como entrada al recibirla — no se suman como si fueran lo mismo.
        lectura, generacion = len(entrada) // 4, len(salida) // 4
        self.registro.parent.mkdir(parents=True, exist_ok=True)
        with open(self.registro, "a") as f:
            f.write(json.dumps({
                "fecha": time.strftime("%F %T"),
                "herramienta": herramienta,
                "tokens_lectura": lectura,
                "tokens_generacion": generacion,
                "segundos": round(segundos, 1),
            }, ensure_ascii=False) + "\n")
        return lectura, generacion

    def _ahorro_total(self):
        lectura, generacion, llamadas = 0, 0, 0
        try:
            for linea in open(self.registro):
                d = json.loads(linea)
                lectura += d.get("tokens_lectura", 0)
                generacion += d.get("tokens_generacion", 0)
                llamadas += 1
        except FileNotFoundError:
            pass
        return lectura, generacion, llamadas

    def _acotar(self, texto):
        tope = self.cfg["max_respuesta"]
        if len(texto) > tope:
            texto = (texto[:tope]
                     + f"\n[... acotado a {tope} caracteres para no gastar "
                       "tu contexto; pide menos archivos/tareas por llamada]")
        return texto

    @staticmethod
    def _pie(lectura, generacion, extra=""):
        return (f"\n\n[localtokens: ~{lectura} tok de lectura evitada, "
                f"~{generacion} tok generados localmente{extra}]")

    # --- las tareas ---

    def procesar(self, instruccion, contexto="", archivos=None,
                 tipo="codigo"):
        """Una tarea acotada. Los archivos (rutas) se leen localmente."""
        partes = [contexto] if contexto else []
        for ruta in (archivos or [])[:self.cfg["max_archivos"]]:
            partes.append(f"--- {ruta} ---\n{self._leer(ruta)}")
        cuerpo = "\n\n".join(partes)
        prompt = (f"Tarea: {instruccion}\n\n{cuerpo}\n\n"
                  if cuerpo else f"Tarea: {instruccion}\n")
        prompt += "Haz SOLO la tarea pedida. Responde con el resultado, " \
                  "sin preámbulos."
        modelo = self.modelo_codigo if tipo == "codigo" else self.modelo_texto
        t0 = time.time()
        salida = self._acotar(
            self.red.chat(modelo, [{"role": "user", "content": prompt}]))
        lec, gen = self._anotar("procesar", cuerpo, salida, time.time() - t0)
        return salida + self._pie(lec, gen)

    def lote(self, tareas, contexto="", tipo="codigo"):
        """Tareas independientes repartidas entre los nodos A LA VEZ."""
        prefijo = f"{contexto}\n\n" if contexto else ""
        prompts = [f"{prefijo}Tarea: {t}\nResponde con el resultado, "
                   "sin preámbulos." for t in tareas]
        modelo = self.modelo_codigo if tipo == "codigo" else self.modelo_texto
        t0 = time.time()
        salidas = self.red.paralelo(modelo, prompts)
        junto = self._acotar(
            "\n\n".join(f"### Tarea {i + 1}: {t}\n{s}"
                        for i, (t, s) in enumerate(zip(tareas, salidas))))
        lec, gen = self._anotar("lote", prefijo * len(tareas), junto,
                                time.time() - t0)
        return junto + self._pie(
            lec, gen, f", {len(tareas)} tareas en paralelo")

    def _mapear_archivos(self, herramienta, rutas, plantilla, tipo="codigo"):
        rutas = rutas[:self.cfg["max_archivos"]]
        contenidos = [self._leer(r) for r in rutas]
        prompts = [plantilla.replace("{ruta}", r) + "\n\n" + c
                   for r, c in zip(rutas, contenidos)]
        modelo = self.modelo_codigo if tipo == "codigo" else self.modelo_texto
        t0 = time.time()
        salidas = self.red.paralelo(modelo, prompts)
        junto = self._acotar(
            "\n\n".join(f"### {r}\n{s}" for r, s in zip(rutas, salidas)))
        lec, gen = self._anotar(herramienta, "".join(contenidos), junto,
                                time.time() - t0)
        return junto + self._pie(
            lec, gen, f", {len(rutas)} archivos en paralelo")

    def revisar_archivos(self, rutas, enfoque=""):
        """Primera pasada de revisión: un nodo por archivo, a la vez."""
        extra = f" Enfócate en: {enfoque}." if enfoque else ""
        return self._mapear_archivos(
            "revisar_archivos", rutas,
            "Revisa este código ({ruta}) y lista los problemas concretos "
            "que veas (bugs, casos borde, errores de lógica), cada uno con "
            "línea aproximada y por qué es un problema. Si no hay nada "
            "grave, dilo en una línea." + extra)

    def resumir_archivos(self, rutas, instruccion=""):
        """Resumen/extracción por archivo, en paralelo."""
        que = instruccion or ("Resume qué hace este archivo y lista sus "
                              "piezas públicas (funciones, clases, claves).")
        return self._mapear_archivos(
            "resumir_archivos", rutas, que + " Archivo: {ruta}.",
            tipo="texto")

    def estado(self):
        lectura, generacion, llamadas = self._ahorro_total()
        vivos = [url for url, m in self.red.estado() if m]
        return json.dumps({
            "nodos_vivos": len(vivos),
            "nodos": vivos,
            "tokens_lectura_evitada": lectura,
            "tokens_generados_localmente": generacion,
            "llamadas": llamadas,
            "modelo_codigo": self.modelo_codigo,
            "modelo_texto": self.modelo_texto,
            "nota": "lectura = ahorro pleno de entrada; generación = "
                    "salida cara evitada, pero releída como entrada",
        }, ensure_ascii=False, indent=1)

    def precalentar(self):
        """Carga los modelos en los nodos remotos ANTES de la primera
        tarea, en un hilo de fondo y en serie (cargas simultáneas del
        mismo modelo por red/NFS se estorban). Código solo en los 3
        primeros; texto (pequeño) en todos."""
        def rutina():
            remotos = [n for n in self.red.nodos if n is not self.red.local]
            try:
                planes = ([(n, self.modelo_texto) for n in remotos]
                          + [(n, self.modelo_codigo) for n in remotos[:3]])
                for nodo, modelo in planes:
                    real = self.red._resolver(nodo, modelo)
                    if real:
                        nodo.cargar(real)
            except OllamaError:
                pass

        threading.Thread(target=rutina, daemon=True).start()


# --- protocolo MCP (stdio, una línea JSON por mensaje) ---

HERRAMIENTAS = [
    {"name": "procesar",
     "description": "Delega UNA tarea de procesamiento acotada al cluster "
        "local (0 tokens cloud). Pasa rutas en `archivos` en vez de pegar "
        "su contenido: se leen localmente. Para: boilerplate, docstrings, "
        "conversiones de formato, mensajes de commit, borradores.",
     "inputSchema": {"type": "object", "properties": {
         "instruccion": {"type": "string"},
         "contexto": {"type": "string"},
         "archivos": {"type": "array", "items": {"type": "string"}},
         "tipo": {"type": "string", "enum": ["codigo", "texto"]}},
         "required": ["instruccion"]}},
    {"name": "lote",
     "description": "Delega VARIAS tareas independientes a la vez: se "
        "reparten entre los nodos del cluster y corren en paralelo.",
     "inputSchema": {"type": "object", "properties": {
         "tareas": {"type": "array", "items": {"type": "string"}},
         "contexto": {"type": "string"},
         "tipo": {"type": "string", "enum": ["codigo", "texto"]}},
         "required": ["tareas"]}},
    {"name": "revisar_archivos",
     "description": "Primera pasada de code review sobre rutas de archivos "
        "(un nodo por archivo, en paralelo). Devuelve solo los hallazgos: "
        "los archivos no pasan por tu contexto.",
     "inputSchema": {"type": "object", "properties": {
         "rutas": {"type": "array", "items": {"type": "string"}},
         "enfoque": {"type": "string"}},
         "required": ["rutas"]}},
    {"name": "resumir_archivos",
     "description": "Resume o extrae información de archivos por ruta "
        "(en paralelo) sin que pasen por tu contexto.",
     "inputSchema": {"type": "object", "properties": {
         "rutas": {"type": "array", "items": {"type": "string"}},
         "instruccion": {"type": "string"}},
         "required": ["rutas"]}},
    {"name": "estado",
     "description": "Salud del cluster y total de tokens cloud ahorrados.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def atender(localtokens, mensaje):
    """Un mensaje JSON-RPC → respuesta (o None para notificaciones)."""
    metodo, mid = mensaje.get("method"), mensaje.get("id")
    if metodo and metodo.startswith("notifications/"):
        return None
    respuesta = {"jsonrpc": "2.0", "id": mid}
    try:
        if metodo == "initialize":
            respuesta["result"] = {
                "protocolVersion": mensaje.get("params", {}).get(
                    "protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "localtokens", "version": VERSION}}
        elif metodo == "ping":
            respuesta["result"] = {}
        elif metodo == "tools/list":
            respuesta["result"] = {"tools": HERRAMIENTAS}
        elif metodo == "tools/call":
            params = mensaje.get("params", {})
            nombre = params.get("name", "")
            fn = getattr(localtokens, nombre, None)
            if nombre.startswith("_") or not callable(fn):
                raise ValueError(f"herramienta desconocida: {nombre}")
            texto = fn(**(params.get("arguments") or {}))
            respuesta["result"] = {
                "content": [{"type": "text", "text": texto}],
                "isError": False}
        else:
            respuesta["error"] = {"code": -32601,
                                  "message": f"método no soportado: {metodo}"}
    except (OllamaError, OSError, TypeError, ValueError) as e:
        if metodo == "tools/call":
            respuesta["result"] = {
                "content": [{"type": "text", "text": f"[error] {e}"}],
                "isError": True}
        else:
            respuesta["error"] = {"code": -32603, "message": str(e)}
    return respuesta


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "init":
        from .recursos import inicializar
        args = sys.argv[2:]
        rango = args[args.index("--rango") + 1] if "--rango" in args else None
        _, informe = inicializar(
            escanear="--sin-escanear" not in args,
            rango=rango,
            escribir="--solo-mostrar" not in args)
        print(informe)
        return
    localtokens = LocalTokens()
    if localtokens.cfg.get("precalentar", True):
        localtokens.precalentar()
    for linea in sys.stdin:
        linea = linea.strip()
        if not linea:
            continue
        try:
            mensaje = json.loads(linea)
        except json.JSONDecodeError:
            continue
        respuesta = atender(localtokens, mensaje)
        if respuesta is not None:
            sys.stdout.write(json.dumps(respuesta, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

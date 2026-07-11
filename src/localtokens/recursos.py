"""Detección de recursos y configuración inicial (`localtokens init`).

Detecta CPU/RAM/GPU del equipo local, descubre nodos ollama en la red
local (escaneo opcional del puerto 11434), inventaría los modelos de
cada nodo y recomienda modelos acordes a la capacidad REAL — un equipo
con GPU de 24GB no debe usar el mismo modelo que un CPU de 2013.

Solo stdlib. La detección remota es deliberadamente humilde: de un nodo
remoto solo sabemos lo que su API de ollama cuenta (modelos, latencia);
no inventamos specs que no podemos ver.
"""
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

PUERTO_OLLAMA = 11434

# Heurística de recomendación: (min_vram_gb, min_ram_gb) → modelos.
# Ordenada de mayor a menor; gana la primera fila que el equipo cumpla.
RECOMENDACIONES = [
    # vram   ram    codigo                   texto
    (20.0,   0,     "qwen2.5-coder:32b",     "llama3.1:8b"),
    (12.0,   0,     "qwen2.5-coder:14b",     "llama3.1:8b"),
    (6.0,    0,     "qwen2.5-coder:7b",      "llama3.2:3b"),
    (0,      12.0,  "qwen2.5-coder:7b",      "llama3.2:3b"),
    (0,      6.0,   "qwen2.5-coder:3b",      "llama3.2:3b"),
    (0,      0,     "qwen2.5-coder:1.5b",    "llama3.2:1b"),
]

# Para elegir entre modelos ya presentes en nodos remotos: mayor primero.
ESCALA_CODIGO = ["qwen2.5-coder:32b", "qwen2.5-coder:14b", "qwen2.5-coder:7b",
                 "deepseek-coder-v2:16b", "codegemma:7b", "qwen2.5-coder:3b",
                 "qwen2.5-coder:1.5b", "codegemma:2b"]
ESCALA_TEXTO = ["llama3.1:8b", "llama3:latest", "llama3.2:3b", "llama3.2:1b"]


def detectar_local():
    """CPU, RAM y GPU del equipo local. Devuelve un dict con lo medido."""
    info = {"cpu_nucleos": os.cpu_count() or 1, "ram_gb": 0.0,
            "gpu": None, "vram_gb": 0.0}
    try:
        for linea in open("/proc/meminfo"):
            if linea.startswith("MemTotal"):
                info["ram_gb"] = round(int(linea.split()[1]) / 1024 / 1024, 1)
                break
    except OSError:
        pass
    # NVIDIA
    if shutil.which("nvidia-smi"):
        try:
            salida = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10)
            if salida.returncode == 0 and salida.stdout.strip():
                nombre, vram = salida.stdout.strip().split("\n")[0].rsplit(",", 1)
                info["gpu"] = nombre.strip()
                info["vram_gb"] = round(float(vram) / 1024, 1)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    # AMD
    if not info["gpu"] and shutil.which("rocm-smi"):
        try:
            salida = subprocess.run(["rocm-smi", "--showmeminfo", "vram"],
                                    capture_output=True, text=True, timeout=10)
            m = re.search(r"Total.*?(\d+)", salida.stdout)
            if m:
                info["gpu"] = "AMD (rocm)"
                info["vram_gb"] = round(int(m.group(1)) / 1024 ** 3, 1)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return info


def sondear_nodo(url, timeout=4):
    """Qué cuenta un nodo ollama de sí mismo: modelos y latencia medida."""
    t0 = time.time()
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=timeout) as r:
            modelos = [m["name"] for m in json.loads(r.read()).get("models", [])]
    except OSError:
        return None
    return {"url": url, "modelos": modelos,
            "latencia_ms": round((time.time() - t0) * 1000)}


def _subred_local():
    """La /24 de la IP local, sin dependencias (truco del socket UDP)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return str(ipaddress.ip_network(f"{ip}/24", strict=False))
    except OSError:
        return None


def escanear_lan(rango=None, puerto=PUERTO_OLLAMA, timeout=1.0, pasadas=2):
    """IPs de la subred con el puerto de ollama abierto (escaneo TCP
    ligero de TU red local, solo el puerto de ollama). Dos pasadas:
    la primera consulta ARP fría pierde hosts — medido en cluster real
    (cada pasada única encontraba un subconjunto distinto)."""
    rango = rango or _subred_local()
    if not rango:
        return []
    abiertos = set()
    candela = threading.Semaphore(64)

    def probar(ip):
        with candela:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(timeout)
            try:
                if s.connect_ex((str(ip), puerto)) == 0:
                    abiertos.add(str(ip))
            finally:
                s.close()

    for _ in range(pasadas):
        hilos = [threading.Thread(target=probar, args=(ip,))
                 for ip in ipaddress.ip_network(rango, strict=False).hosts()
                 if str(ip) not in abiertos]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
    return sorted(abiertos, key=lambda i: tuple(map(int, i.split("."))))


def _mejor_presente(escala, nodos):
    disponibles = {m for n in nodos for m in n["modelos"]}
    for modelo in escala:
        if modelo in disponibles or (modelo.endswith(":latest")
                                     and modelo[:-7] in disponibles):
            return modelo
    return None


def recomendar(local, nodos_remotos):
    """(modelo_codigo, modelo_texto, [avisos]) según capacidad real."""
    avisos = []
    if nodos_remotos:
        codigo = _mejor_presente(ESCALA_CODIGO, nodos_remotos)
        texto = _mejor_presente(ESCALA_TEXTO, nodos_remotos)
        if codigo and texto:
            return codigo, texto, avisos
        avisos.append("los nodos remotos no sirven modelos de la escala "
                      "conocida; recomendando por hardware local")
    for vram, ram, codigo, texto in RECOMENDACIONES:
        if local["vram_gb"] >= vram and local["ram_gb"] >= ram:
            if vram and local["vram_gb"] >= vram:
                avisos.append(f"GPU {local['gpu']} ({local['vram_gb']}GB): "
                              f"puedes permitirte {codigo}")
            return codigo, texto, avisos
    return RECOMENDACIONES[-1][2], RECOMENDACIONES[-1][3], avisos


def inicializar(escanear=True, rango=None, escribir=True, destino=None):
    """El comando `localtokens init`: detecta, descubre, recomienda y
    escribe la configuración. Devuelve (config, informe_texto)."""
    local = detectar_local()
    lineas = ["── equipo local ──",
              f"CPU: {local['cpu_nucleos']} núcleos · RAM: {local['ram_gb']}GB"
              + (f" · GPU: {local['gpu']} ({local['vram_gb']}GB)"
                 if local["gpu"] else " · GPU: no detectada (CPU-only)")]

    nodo_local = sondear_nodo(f"http://localhost:{PUERTO_OLLAMA}")
    if nodo_local:
        lineas.append(f"ollama local: {len(nodo_local['modelos'])} modelos")
    else:
        lineas.append("ollama local: NO responde — instálalo o arranca "
                      "`ollama serve`")

    remotos = []
    if escanear:
        lineas.append("── red local ──")
        ips = escanear_lan(rango)
        for ip in ips:
            url = f"http://{ip}:{PUERTO_OLLAMA}"
            if nodo_local and ip in ("127.0.0.1", "localhost"):
                continue
            sonda = sondear_nodo(url)
            if sonda and not _es_local(ip):
                remotos.append(sonda)
                lineas.append(f"{ip}: ollama vivo · {len(sonda['modelos'])} "
                              f"modelos · {sonda['latencia_ms']}ms")
        if not remotos:
            lineas.append("sin nodos ollama remotos (¿corren con "
                          "OLLAMA_HOST=0.0.0.0?)")

    codigo, texto, avisos = recomendar(local, remotos)
    lineas.append("── recomendación ──")
    lineas.append(f"modelo_codigo: {codigo} · modelo_texto: {texto}")
    lineas.extend(f"nota: {a}" for a in avisos)

    presentes = set(nodo_local["modelos"] if nodo_local else []) | {
        m for n in remotos for m in n["modelos"]}
    for m in (codigo, texto):
        if m not in presentes:
            lineas.append(f"falta {m}: córrele `ollama pull {m}` a los "
                          "nodos que lo servirán")

    config = {
        "nodos": [f"http://localhost:{PUERTO_OLLAMA}"]
                 + [n["url"] for n in remotos],
        "modelo_codigo": codigo,
        "modelo_texto": texto,
        "alias_modelos": {},
        "timeout": 240,
        "precalentar": True,
    }
    if escribir:
        ruta = Path(destino or Path.home() / ".config" / "localtokens"
                    / "config.json").expanduser()
        if ruta.exists():
            respaldo = ruta.with_suffix(f".json.bak-{time.strftime('%Y%m%d%H%M%S')}")
            respaldo.write_text(ruta.read_text())
            lineas.append(f"config previa respaldada en {respaldo.name}")
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with open(ruta, "w") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        lineas.append(f"config escrita: {ruta}")
    return config, "\n".join(lineas)


def _es_local(ip):
    """¿Es una IP de esta máquina? Si podemos hacer bind a ella, es
    nuestra (getaddrinfo(hostname) no sirve: en Ubuntu da 127.0.1.1)."""
    if ip.startswith("127."):
        return True
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((ip, 0))
        return True
    except OSError:
        return False
    finally:
        s.close()

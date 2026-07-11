# Architecture — LocalTokens

## Capas (dependencia unidireccional)

```
servidor.py  (protocolo MCP + tareas + contabilidad)
    │  usa
    ▼
nucleo.py    (Ollama: un nodo · Red: el pool con reparto/failover)
    │  habla
    ▼
ollama HTTP API  (localhost y/o nodos de la LAN)
```

- `nucleo.py` no conoce MCP ni tareas: solo nodos, modelos y reparto.
- `servidor.py` no conoce HTTP: pide `chat`/`paralelo` a la Red.
- `atender()` es una función pura mensaje→respuesta: el bucle stdio es
  trivial y todo el protocolo se prueba sin procesos.

## Decisiones (ADR resumidos)

1. **Stdlib puro** — el sistema debe sobrevivir años sin ecosistema.
2. **Tareas, no prompts** — el agente describe QUÉ; modelo/nodo/reparto
   son del servidor. Evita acoplar al agente con la topología local.
3. **El local al final de la rotación** — medido en cluster real: un
   nodo ocupado tardó 467s lo que un worker hace en 1-3s; un rezagado
   anula el paralelismo. La primera URL de `nodos` es la máquina de
   trabajo por convención.
4. **Round-robin con arranque aleatorio** — varios clientes MCP nacen a
   la vez (claude + opencode + codex); con contador en 0 todos
   golpearían al mismo nodo.
5. **Contabilidad en dos cuentas** — lectura evitada (ahorro pleno) y
   generación local (salida cara evitada pero releída como entrada): no
   se suman porque no valen lo mismo.
6. **Respuesta acotada** — devolver 50KB gastaría el contexto que se
   dice proteger.

## Flujo de una tarea file-aware

1. El agente llama `revisar_archivos(rutas=[a, b, c])`.
2. El servidor valida rutas (barandilla), lee y trunca cada archivo.
3. Arma un prompt por archivo y llama `Red.paralelo` → un nodo por
   archivo, A LA VEZ, failover por tarea.
4. Concatena hallazgos, acota a 20KB, anota lectura/generación en el
   JSONL y devuelve texto + pie con el ahorro de la llamada.

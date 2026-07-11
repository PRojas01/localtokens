# Requirements — LocalTokens

## Funcionales

- RF1: exponer por MCP stdio 5 herramientas de TAREA (no de prompt):
  `procesar`, `lote`, `revisar_archivos`, `resumir_archivos`, `estado`.
- RF2: las herramientas file-aware reciben RUTAS; los archivos se leen
  en el servidor y nunca entran al contexto del agente.
- RF3: reparto de tareas independientes en paralelo entre los nodos
  remotos del pool, con failover por tarea; el nodo local (la máquina de
  trabajo) solo como último recurso.
- RF4: registrar por llamada `tokens_lectura` y `tokens_generacion`
  (estimación caracteres/4) en un JSONL; `estado` acumula.
- RF5: funcionar sin configuración (localhost:11434) y escalar por
  config JSON ($LOCALTOKENS_CONFIG / ~/.config/localtokens/config.json /
  ./localtokens.json).
- RF6: precalentar modelos en nodos remotos al arrancar (configurable).

## No funcionales

- RNF1: Python ≥3.9, stdlib puro, CERO dependencias externas
  (supervivencia a largo plazo sin mantenimiento de paquetes).
- RNF2: respuesta total acotada (20KB def.) y entrada por archivo
  acotada (24KB def.) para proteger el contexto del agente.
- RNF3: timeout por tarea 240s (def.), configurable; nunca colgar una
  tool call interactiva por minutos indefinidos.
- RNF4: barandilla de rutas (segmentos exactos + patrones de nombre)
  contra lectura accidental de secretos — documentada como barandilla,
  NO como sandbox.
- RNF5: los errores vuelven como resultado MCP `isError`, nunca tumban
  el servidor.
- RNF6: pruebas unitarias sin red ni stdio reales (dobles), corribles
  con `python3 tests/test_localtokens.py`.

## Fuera de alcance

- Cifrado del tráfico LAN (HTTP plano asumido en red local propia).
- Enrutado a proveedores cloud (Groq/Cerebras etc.) — posible v2.
- Streaming de respuestas parciales por MCP.

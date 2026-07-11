# Project Brief — LocalTokens

## Qué es

Servidor MCP (stdio, Python stdlib puro, cero dependencias) que convierte
una máquina — o una red local de equipos con ollama — en un generador de
tokens locales para agentes de código (Claude Code, opencode, codex).

## Problema que resuelve

Gran parte del gasto diario de créditos cloud de un agente va a trabajo
que no necesita un modelo frontera: primeras pasadas de code review,
resúmenes de archivos, boilerplate, conversiones, mensajes de commit.
LocalTokens delega esas tareas acotadas a modelos locales con dos
palancas de ahorro reales: los archivos se leen localmente (nunca pasan
por el contexto del agente) y la generación de volumen la hacen los
nodos locales.

## Objetivo medible

Ahorrar ≥50% de los créditos cloud diarios, con el ahorro MEDIDO (no
supuesto) en un registro JSONL de dos cuentas honestas: lectura evitada
y generación local.

## Diferenciador

Los MCP de delegación existentes (houtini-lm, mcp-local-llm,
claude-sidekick) hablan con UN ollama. LocalTokens habla con un pool de
nodos: reparto en paralelo por la LAN, failover por tarea, y la máquina
de trabajo deliberadamente al final de la rotación para no crear un
rezagado.

## Origen

Extraído del proyecto ECO (Pedro & Claude, 2026-07). El órgano interno
de ECO conserva el nombre "Cantera"; este proyecto compartible es
LocalTokens.

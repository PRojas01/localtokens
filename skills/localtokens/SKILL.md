---
name: localtokens
description: Delegate bounded processing tasks to the local cluster (0 cloud tokens) via mcp__localtokens__* tools. Use BEFORE generating boilerplate, docstrings, mechanical tests, file summaries, first-pass code reviews, format conversions or commit messages.
---

# LocalTokens — local tokens from your ollama pool

The local nodes produce; you think, decide and review. If a task is
bounded and self-contained, do NOT do it yourself: delegate it.

## When to delegate (tool → cases)

- `mcp__localtokens__procesar` — boilerplate, docstrings, format conversion,
  commit messages, doc drafts. Pass PATHS in `archivos`, never paste
  content: files are read locally and don't spend your context.
  `tipo`: "codigo" or "texto".
- `mcp__localtokens__lote` — several independent tasks: they fan out across
  the nodes and run AT ONCE. Use instead of N serial calls.
- `mcp__localtokens__revisar_archivos` — ALWAYS as a first pass before you
  review code: you receive only findings and verify the ones that matter.
- `mcp__localtokens__resumir_archivos` — to understand large files you don't
  need to read line by line.
- `mcp__localtokens__estado` — pool health and accumulated savings.

## When NOT to delegate

Architecture decisions, surgical edits on delicate code, anything
touching secrets, and anything whose failure costs more than the tokens
saved. ALWAYS review local output before using it: a 3B-7B model
produces volume, not judgment.

## Operation

- First call after a while may take minutes (cold model load on a
  node). Later calls: seconds. It is not an error.
- If it fails ("ningún nodo"), start ollama on your nodes
  (`OLLAMA_HOST=0.0.0.0:11434 ollama serve`) and retry `estado`.

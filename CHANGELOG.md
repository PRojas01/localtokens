# Changelog

All notable changes to this project are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-07-11

### Added
- MCP stdio server with 5 task-shaped tools: `procesar`, `lote`,
  `revisar_archivos`, `resumir_archivos`, `estado`.
- Multi-node ollama pool: parallel fan-out, per-task failover,
  round-robin with random start, local node deprioritised.
- Honest savings ledger (JSONL): `tokens_lectura` and
  `tokens_generacion` as separate counters.
- File-aware tools: paths in, contents read server-side, per-file 24 KB
  cap, total response 20 KB cap.
- Path guardrail (exact directory segments + filename patterns).
- Background model pre-warm on server start (configurable).
- Config resolution: `$LOCALTOKENS_CONFIG` →
  `~/.config/localtokens/config.json` → `./localtokens.json` → defaults.
- Agent skill (`skills/localtokens/SKILL.md`) teaching when to delegate.
- SP-DevControl governance (policy, docs, git hooks).

### Changed
- Project renamed from `cantera-mcp` to `localtokens`.

## [1.0.0] - 2026-07-11

- Initial extraction from the ECO project ("Cantera").

# Contributing to LocalTokens

Thanks for your interest! Ground rules — they are few but firm:

## The two invariants

1. **Pure stdlib.** No external dependencies, ever. This is the
   project's survival strategy: it must keep working years from now
   without package maintenance. PRs adding dependencies are declined
   regardless of merit.
2. **Tasks, not prompts.** Tools describe *processing tasks*; model,
   node and fan-out decisions belong to the server. Tools that expose
   "send this prompt to that model" break the abstraction.

## Language

Code, comments and tool names are **in Spanish** (the project was born
in the ECO project, Spanish-first by design). User-facing docs (README,
SECURITY, this file) are in English with a Spanish section. PRs in
either language are welcome.

## Workflow

```bash
git clone <your-fork> && cd localtokens
python3 tests/test_localtokens.py     # must pass before and after
```

- Every behaviour change ships with a unit test (fakes, no real
  network/stdio — see `tests/test_localtokens.py` for the pattern).
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`…); versioning is SemVer via `CHANGELOG.md`.
- This repo is governed by [SP-DevControl](https://www.npmjs.com/package/sp-devcontrol):
  destructive commands are blocked by git hooks and protected paths
  require explicit approval.

## Good first contributions

- More task-shaped tools (e.g. `generar_pruebas`, `clasificar`).
- A second escalation tier (free cloud providers) when the pool is cold.
- Response streaming over MCP.

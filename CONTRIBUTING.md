# Contributing to `polyrepo-map`

Thank you for your interest in contributing!

## Core Principles

1. **Zero external runtime dependencies**: Keep runtime code strictly on Python 3.11+ standard library so anyone can run `polyrepo-map` anywhere without dependency conflicts.
2. **Zero LLM calls**: All extractors must be deterministic, fast, and offline.
3. **Secret-safe by default**: Never read `.env` files with live secrets, never parse SOPS encrypted values, and always sanitize URLs before writing output.
4. **2-Tier token discipline**: Keep `SYSTEM_MAP.md` concise (~100 lines) and push large matrices into `index/*.md`.

## Adding a New Extractor or Framework

1. Add static parsing logic under `src/polyrepo_map/extractors/`.
2. Add a synthetic test fixture in `tests/test_core.py` (never use real proprietary code or domains).
3. Run the test suite:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

4. Keep `skills/polyrepo-map/SKILL.md` and `src/polyrepo_map/data/SKILL.md` in sync if you change the agent workflow.

# HANDOFF.md

## Current Status
- **Completed:**
  - Step 0: Repo initialized (`LICENSE`, `.gitignore`, `README.md`, `AGENTS.md`, `HANDOFF.md`).
  - Step 1: `Snapshot` model (`receipts/snapshot.py`) and JSON rule interpreter (`receipts/interpreter.py`) with 20 passing unit tests (`tests/test_interpreter.py`).
- **Next:** Step 2 (claim types `email_sent` and `issue_created` and deterministic witness/mutant/variant test-state builders).

## Decisions Made
- Repository layout uses `pyproject.toml`, `receipts/` package, and `tests/`.
- `Snapshot` validates `source`, `taken_at`, known collections (`emails`, `issues`), known fields per collection, and unique non-empty string `id` per collection.
- `and` / `or` checks use `"checks": [...]` (must be non-empty); `not` checks use `"check": {...}`.
- For `list` fields (`to`, `cc`, `labels`), `contains` checks exact element membership and `contains_ci` checks case-insensitive element membership (`casefold()`); for `str` fields, `contains` and `contains_ci` check substring match.
- `all` allows empty `where` (matching all records in scope) and requires non-empty `require`; returns `False` when 0 records match `(scope, where)`.
- `validate_check` validates the entire check AST upfront so invalid nested branches raise `CheckError` even under `and`/`or` short-circuiting.

## Open Questions / Uncertainties
- None.

# HANDOFF.md

## Current Status
- **Completed:**
  - Step 0: Repo initialized (`LICENSE`, `.gitignore`, `README.md`, `AGENTS.md`, `HANDOFF.md`).
  - Step 1: `Snapshot` model (`receipts/snapshot.py`) and JSON rule interpreter (`receipts/interpreter.py`).
  - Step 2: Claim types and deterministic witness/mutant/variant test-state builders (`receipts/claims.py`).
  - Step 3: `gate(check, claim)` and `GateResult` (`receipts/gate.py`).
  - Step 4: Check fixtures (`tests/fixtures/checks.json`) and gate proof tests (`tests/test_gate_proofs.py`).
  - Step 5: `diff(before, after)`, tool-log attribution (`matches_agent_call` / `no_matching_agent_call`), and `find_unclaimed_changes` (`receipts/diff.py`), 38 passing tests.
- **Next:** Step 6 (`SnapshotSource` interface with in-memory implementation, `verify(...)` JSON receipt, and `python -m receipts demo`).

## Decisions Made
- Repository layout uses `pyproject.toml`, `receipts/` package, and `tests/`.
- `Snapshot` validates `source`, `taken_at`, known collections (`emails`, `issues`), known fields per collection, and unique non-empty string `id` per collection.
- `and` / `or` checks use `"checks": [...]` (must be non-empty); `not` checks use `"check": {...}`.
- For `list` fields (`to`, `cc`, `labels`), `contains` checks exact element membership and `contains_ci` checks case-insensitive element membership (`casefold()`); for `str` fields, `contains` and `contains_ci` check substring match.
- `all` allows empty `where` (matching all records in scope) and requires non-empty `require`; returns `False` when 0 records match `(scope, where)`.
- `validate_check` validates the entire check AST upfront so invalid nested branches raise `CheckError` even under `and`/`or` short-circuiting.
- Synthetic `email_sent` witness uses `subject = f"Update: {claim.subject_contains}"` and `issue_created` witness uses `title = f"Task: {claim.title_contains}"` so substring checks pass while exact-equality checks on title/subject would fail; `address_different_case` uses `.swapcase()`.
- If `issue_created` is constructed with empty `labels=()`, `required_label_missing` is omitted since there is no required label to drop.
- `gate(check, claim)` returns a `GateResult(admitted, failed_cases, error)`; invalid checks (raising `CheckError`) return `admitted=False`, `failed_cases=["invalid_check"]`, and the error message rather than raising, so downstream verification always treats invalid checks as `cannot_tell`.
- Stored Step 4 check fixtures as JSON in `tests/fixtures/checks.json` (`always_true` and `always_false` constructed as tautology/contradiction in the JSON rule language).
- `CheckResult` tracks collection-scoped `matched_records: list[tuple[str, str]]` in addition to `matched_ids: list[str]` so `annotate_changes` / `find_unclaimed_changes` does not conflate identical IDs across `emails` and `issues`.
- `diff(before, after)` returns `SnapshotDiff(added, removed, changed)` with `changed_fields` per modified record; tool-log correlation matches on `entry["record_id"] == change.record_id`.

## Open Questions / Uncertainties
- None.

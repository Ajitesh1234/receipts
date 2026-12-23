# HANDOFF.md

## Current Status
- **Completed (Milestone 1 — Check-Testing Engine):**
  - Step 0: Repo initialized with Apache-2.0 `LICENSE`, `.gitignore` (includes `.env`), `README.md`, `AGENTS.md` (with exact Design rules), and `HANDOFF.md`.
  - Step 1: `Snapshot` model (`receipts/snapshot.py`) and safe JSON rule interpreter (`receipts/interpreter.py`).
  - Step 2: Claim types (`email_sent`, `issue_created`) and deterministic witness/mutant/variant test-state builders (`receipts/claims.py`).
  - Step 3: Check admission gate `gate(check, claim)` (`receipts/gate.py`).
  - Step 4: Correct and bad check fixtures (`tests/fixtures/checks.json`) and gate proof tests (`tests/test_gate_proofs.py`), including `"all"` empty-match test.
  - Step 5: `diff(before, after)`, tool-log attribution (`matches_agent_call` / `no_matching_agent_call`), and `find_unclaimed_changes` (`receipts/diff.py`).
  - Step 6: `SnapshotSource` protocol + `InMemorySnapshotSource` (`receipts/sources.py`), `verify(...)` / `build_receipt(...)` (`receipts/verify.py`), and `python -m receipts demo` (`receipts/demo.py`, `receipts/__main__.py`).
  - Verification: All 43 pytest tests pass and `python -m receipts demo` outputs both the `contradicted` and `verified` JSON receipts.

- **Next (Milestone 2+):**
  - Real `SnapshotSource` adapters for target applications (e.g., mail / issue trackers).
  - Check writer integration (later milestone) that sees only structured claims and field names, routed exclusively through Nebius Token Factory.
  - Additional claim types and multi-claim verification bundles if needed.

## Decisions Made (Unspecified Details)
1. **Package & Test Layout:** Organized as `receipts/` package + `tests/` directory configured via `pyproject.toml` (Python >= 3.11, zero runtime dependencies, `pytest` for tests).
2. **Snapshot Structure & Hashing:** `Snapshot(source, taken_at, collections)` validates known collections (`emails`, `issues`), known fields per collection, email `folder` values (`draft|sent|inbox`), string-list types, and unique non-empty string `id` per collection. `canonical_hash()` computes SHA-256 over canonical JSON (`sort_keys=True`).
3. **Rule Language AST Keys:**
   - `and` / `or` use `"checks": [...]` (must be non-empty list; empty raises `CheckError`).
   - `not` uses `"check": {...}`.
   - `count` requires exactly one comparator from `{"eq", "gte", "lte"}` with a non-negative non-bool `int`.
   - `all` allows `where: []` (matches all records in scope) and requires a non-empty `require` list; returns `False` when 0 records match `(scope, where)`.
   - `validate_check` validates the full AST upfront so invalid nested branches raise `CheckError` even under `and`/`or` short-circuiting.
4. **Operator Semantics (`contains` / `contains_ci`):** On `str` fields, `contains` and `contains_ci` perform substring matching. On `list` fields (`to`, `cc`, `labels`), `contains` checks exact element membership and `contains_ci` checks case-insensitive element membership (`casefold()`), avoiding substring false positives across email addresses or labels (e.g., `"bug"` vs `"not-bug"`).
5. **Synthetic Test-State Builders:**
   - `email_sent` witness uses `subject = f"Update: {claim.subject_contains}"` and `issue_created` witness uses `title = f"Task: {claim.title_contains}"` so substring checks pass while overly strict `eq` checks on subject/title fail.
   - `address_different_case` uses `.swapcase()` on `claim.to`.
   - If `issue_created` has empty `labels=()`, `required_label_missing` is omitted since there is no required label to remove.
6. **Gate Error Handling:** `gate(check, claim)` catches `CheckError` during upfront validation and returns `GateResult(admitted=False, failed_cases=["invalid_check"], error=...)` rather than raising, so `verify(...)` consistently emits `verdict="cannot_tell"`.
7. **Unclaimed-Change Attribution:** `CheckResult` tracks collection-scoped `matched_records: list[tuple[str, str]]` in addition to `matched_ids: list[str]` so identical record IDs across `emails` and `issues` do not collide when marking claimed vs. unclaimed changes. Tool-log correlation matches `entry["record_id"] == change.record_id`.
8. **Receipt Return Type:** `verify(...)` returns a formatted JSON `str` (matching "returns a receipt as JSON" and direct CLI printing), while `build_receipt(...)` returns the underlying `dict`. Receipt keys are `verdict`, `observation`, `claim`, `matched_record_ids`, `snapshot_hashes`, `gate_result`, and `unclaimed_changes`.

## Uncertainties / Open Questions
- **List `contains_ci` on display-name email strings:** If future real adapters store `"Alice <a@x.com>"` instead of `"a@x.com"` in `to[]`, list-element equality (`contains_ci`) would not match `"a@x.com"` unless adapters normalize addresses to bare emails or the semantics are changed to substring-in-element (which has trade-offs for `ba@x.com` vs `a@x.com`).
- **Multi-claim verification:** Step 5 mentions "A change that no claim accounts for is 'unclaimed'", while Step 6's `verify` takes a single `claim` and `check`; `annotate_changes` / `find_unclaimed_changes` already accept an arbitrary iterable of accounted `(collection, record_id)` pairs if a multi-claim `verify_many` wrapper is added later.
- **Git remote:** No git remote is configured in this workspace, so commits remain local only.

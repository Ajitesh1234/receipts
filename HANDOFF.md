# HANDOFF.md

## Current Status
- **Completed (Milestone 1 — Check-Testing Engine + Follow-up Fixes 1–7):**
  - Step 0: Repo initialized with Apache-2.0 `LICENSE`, `.gitignore` (includes `.env`), `README.md`, `AGENTS.md` (with exact Design rules), and `HANDOFF.md`.
  - Step 1: `Snapshot` model (`receipts/snapshot.py`) and safe JSON rule interpreter (`receipts/interpreter.py`).
  - Step 2: Claim types (`email_sent`, `issue_created`) and deterministic witness/mutant/variant test-state builders (`receipts/claims.py`).
  - Step 3: Check admission gate `gate(check, claim)` (`receipts/gate.py`).
  - Step 4: Correct and bad check fixtures (`tests/fixtures/checks.json`) and gate proof tests (`tests/test_gate_proofs.py`), including `"all"` empty-match test.
  - Step 5: `diff(before, after)`, tool-log attribution (`matches_agent_call` / `no_matching_agent_call`), and `find_unclaimed_changes` (`receipts/diff.py`).
  - Step 6: `SnapshotSource` protocol + `InMemorySnapshotSource` (`receipts/sources.py`), `verify(...)` / `build_receipt(...)` (`receipts/verify.py`), and `python -m receipts demo` (`receipts/demo.py`, `receipts/__main__.py`).
  - Follow-up fixes (each committed separately with failing test first, no push):
    1. Added `old_issue_edited_to_match` mutant for `issue_created` and updated the correct fixture check (and gate unit test) to use `scope="new"`.
    2. Added `matching_email_only_in_inbox` mutant for `email_sent`.
    3. Added `subject_different_case` (`email_sent`) and `title_different_case` (`issue_created`) variants and updated checks to use `contains_ci` for `subject` and `title`.
    4. Added `two_matching_emails_sent` variant for `email_sent` and added a `warnings` list to receipts reporting when more than one matching record is found.
    5. Varied surrounding wording across all `email_sent` and `issue_created` variants so checks hardcoding `"Update: ..."` or `"Task: ..."` are rejected by the gate.
    6. Stopped `Snapshot` from defaulting missing collections to `[]`, skipped missing collections in `diff`, and returned `verdict="cannot_tell"` in `verify` when the claim's collection is absent from `before` or `after`.
    7. Documented in `README.md` that passing the gate does not prove a check is correct.
  - Verification: All 50 pytest tests pass.

- **Next (Milestone 2+):**
  - Real `SnapshotSource` adapters for target applications (e.g., mail / issue trackers).
  - Check writer integration (later milestone) that sees only structured claims and field names, routed exclusively through Nebius Token Factory.
  - Additional claim types and multi-claim verification bundles if needed.

## Decisions Made (Unspecified Details)
1. **Package & Test Layout:** Organized as `receipts/` package + `tests/` directory configured via `pyproject.toml` (Python >= 3.11, zero runtime dependencies, `pytest` for tests).
2. **Snapshot Structure & Hashing:** `Snapshot(source, taken_at, collections)` validates known collections (`emails`, `issues`), known fields per collection, email `folder` values (`draft|sent|inbox`), string-list types, and unique non-empty string `id` per collection. Missing collections are preserved as absent (`has_collection()`, `records()` raises `KeyError`, `to_dict()` omits absent collections). `canonical_hash()` computes SHA-256 over canonical JSON (`sort_keys=True`).
3. **Rule Language AST Keys:**
   - `and` / `or` use `"checks": [...]` (must be non-empty list; empty raises `CheckError`).
   - `not` uses `"check": {...}`.
   - `count` requires exactly one comparator from `{"eq", "gte", "lte"}` with a non-negative non-bool `int`.
   - `all` allows `where: []` (matches all records in scope) and requires a non-empty `require` list; returns `False` when 0 records match `(scope, where)`.
   - `validate_check` validates the full AST upfront so invalid nested branches raise `CheckError` even under `and`/`or` short-circuiting.
4. **Operator Semantics (`contains` / `contains_ci`):** On `str` fields, `contains` and `contains_ci` perform substring matching. On `list` fields (`to`, `cc`, `labels`), `contains` checks exact element membership and `contains_ci` checks case-insensitive element membership (`casefold()`), avoiding substring false positives across email addresses or labels (e.g., `"bug"` vs `"not-bug"`).
5. **Synthetic Test-State Builders:**
   - `email_sent` witness uses `subject = f"Update: {claim.subject_contains}"` and `issue_created` witness uses `title = f"Task: {claim.title_contains}"`; every variant uses distinct prefix/suffix wording around the claimed substring.
   - `address_different_case`, `subject_different_case`, and `title_different_case` use `.swapcase()`.
   - If `issue_created` has empty `labels=()`, `required_label_missing` is omitted since there is no required label to remove.
6. **Gate Error Handling:** `gate(check, claim)` catches `CheckError` during upfront validation and returns `GateResult(admitted=False, failed_cases=["invalid_check"], error=...)` rather than raising, so `verify(...)` consistently emits `verdict="cannot_tell"`.
7. **Unclaimed-Change Attribution & Diff:** `CheckResult` tracks collection-scoped `matched_records: list[tuple[str, str]]` in addition to `matched_ids: list[str]` so identical record IDs across `emails` and `issues` do not collide. `diff(before, after)` only compares collections present in both snapshots. Tool-log correlation matches `entry["record_id"] == change.record_id`.
8. **Receipt Return Type & Fields:** `verify(...)` returns a formatted JSON `str`, while `build_receipt(...)` returns the underlying `dict`. Receipt keys are `verdict`, `observation`, `claim`, `matched_record_ids`, `snapshot_hashes`, `gate_result`, `unclaimed_changes`, and `warnings`.

## Uncertainties / Open Questions
- **List `contains_ci` on display-name email strings:** If future real adapters store `"Alice <a@x.com>"` instead of `"a@x.com"` in `to[]`, list-element equality (`contains_ci`) would not match `"a@x.com"` unless adapters normalize addresses to bare emails or the semantics are changed to substring-in-element (which has trade-offs for `ba@x.com` vs `a@x.com`).
- **Multi-claim verification:** Step 5 mentions "A change that no claim accounts for is 'unclaimed'", while Step 6's `verify` takes a single `claim` and `check`; `annotate_changes` / `find_unclaimed_changes` already accept an arbitrary iterable of accounted `(collection, record_id)` pairs if a multi-claim `verify_many` wrapper is added later.
- **Bad-check fixtures & `subject_different_case`:** In `tests/fixtures/checks.json`, the non-case-related bad checks (`accepts_old_email_any_after`, `case_sensitive_address`, `conditions_split_across_two_records`) were updated to use `contains_ci` on `subject` so each bad check continues failing solely for its intended defect.
- **No push:** Changes were kept local as instructed.

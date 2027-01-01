# HANDOFF.md

## Current Status
- **Completed (Milestone 1 — Check-Testing Engine + Follow-up Fixes 1–7):**
  - Steps 0–6 and follow-up Fixes 1–7 complete; 50 baseline tests pass.
- **Completed (Milestone 2 — GitHub issues via Composio), offline only:**
  - Read-only client and tool allowlist, `GitHubSnapshotSource`, failure handling, offline tests, `python -m receipts live-github`.
  - Fixed: the SDK refuses `version="latest"`, so the client now resolves a concrete version first. A UTF-8 BOM in `.env` is now accepted.
- **Live check (23 Dec):** `live-github` returned `verified` after a new issue was created by hand, and `contradicted` when none was created.
- **Gmail source:** `receipts/gmail_source.py` and `live-gmail`, confirmed live on 24 Dec.
- **Live check (24 Dec):** `live-gmail` returned `contradicted` for a saved draft and `verified` after sending it.
- **Several claims:** `receipts/multi.py` and `live`, run live once on 24 Dec.
- **Gate tightened (24 Dec):** it had admitted checks for part of a subject or title, extra `or` branches on invented values, checks that ignored one label, and checks that failed when another email was also sent. All four are now rejected.
- **Gate shape rules (24 Dec):** it had also admitted reads of another app, large counts, `not(and(not, not))`, extra `or` branches and claims split across records. All are now rejected, `or` is refused outright, and one condition must prove the claim on its own.
- **AI parts:** `model_client.py`, `compiler.py`, `writer.py`, `vacuity.py`. Fake model only; no real Token Factory call yet.
- **tau2 data (24 Dec):** 456 retail runs in `bench/data`, split by task into dev and held-out. Design against dev only.
- **Headline changed (24 Dec):** on tau2 dev runs the agent mostly did the wrong thing and said so. The request check (`request_check.py`, `request_compiler.py`) is now the headline; claim checks stay alongside.
- **Ceiling on dev:** 44/44 with answer-key facts (upper limit only). Held-out runs not used.
- **Built without credits (25 Dec):** `preflight`, `benchmark` (saved replies, spending cap, resume, offline replay, held-out lock), `readback.py`, `label`, `source` (Tavily), `publish` (Composio, typed approval), demo page in `docs/`.
- **Label finding (25 Dec):** 3 of the first 4 dev failures read by hand were the agent doing what the simulated customer said. Benchmark failure counts are not yet trustworthy; label before quoting them.
- **Labelling shortened (25 Dec):** `label` now asks A or B on the 44 disputed runs only. Earlier labels were made partly with an AI and are ignored; only a person's answers count.
- **Reply reading (25 Dec, before any model call):** a perfect reply was refused in 3 user-only dev runs ("New York" said, "NY" needed); fixed. A partial `item_ids` list now gives `cannot_tell`, not `contradicted`. Said values must now match whole words (an invented "AK" passed because of "make").
- **Fixed (25 Dec):** a correct change of payment method was compared as wrong whenever only the new method was asked for.
- **When credits work:** `preflight`, `benchmark --limit 5 --max-usd 1`, then `benchmark --max-usd 7`, and `vacuity --n 5`.
- **Baselines:** `judge.py` has a transcript judge and a state-aware judge, scored by the same loop as Receipts.
- **Injected faults:** `faults.py`, 424 runs from the dev split. Report them apart from natural failures. The fair rival there is the state judge.

## Composio SDK Reference (Milestone 2)
- **Package & Version:** `composio` (`0.37.0` latest stable on PyPI; legacy `composio-core` deprecated).
- **Direct Execution API:** `Composio(api_key=...).tools.execute(slug=..., arguments=..., user_id=..., version=<concrete version>)`.
- **Tool Used:** `GITHUB_LIST_REPOSITORY_ISSUES` (toolkit `github`).
- **Input Parameters:** `owner`, `repo`, `state` (`open`/`closed`/`all`), `sort` (`created`/`updated`/`comments`), `direction` (`asc`/`desc`), `per_page` (max 100), `page` (1-based).
- **Issue Fields:** `id` (integer), `number`, `title`, `state`, `labels` (objects with `name`), `pull_request` (present/non-null for PRs).

## Decisions Made (Unspecified Details)
1. **Package & Test Layout:** Organized as `receipts/` package + `tests/` directory configured via `pyproject.toml` (Python >= 3.11, zero runtime dependencies, `pytest` for tests).
2. **Snapshot Structure & Hashing:** `Snapshot(source, taken_at, collections)` validates known collections (`emails`, `issues`), known fields per collection, email `folder` values (`draft|sent|inbox`), string-list types, and unique non-empty string `id` per collection. Missing collections are preserved as absent (`has_collection()`, `records()` raises `KeyError`, `to_dict()` omits absent collections). `canonical_hash()` computes SHA-256 over canonical JSON (`sort_keys=True`), excluding `taken_at`, so identical state gives an identical hash.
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
8. **Receipt Return Type & Fields:** `verify(...)` returns a formatted JSON `str`, while `build_receipt(...)` returns the underlying `dict`. Receipt keys are `verdict`, `observation`, `claim`, `matched_record_ids`, `snapshot_hashes`, `snapshot_times`, `gate_result`, `unclaimed_changes`, and `warnings`.

## Uncertainties / Open Questions
- **List `contains_ci` on display-name email strings:** If future real adapters store `"Alice <a@x.com>"` instead of `"a@x.com"` in `to[]`, list-element equality (`contains_ci`) would not match `"a@x.com"` unless adapters normalize addresses to bare emails or the semantics are changed to substring-in-element (which has trade-offs for `ba@x.com` vs `a@x.com`).
- **Multi-claim verification:** Step 5 mentions "A change that no claim accounts for is 'unclaimed'", while Step 6's `verify` takes a single `claim` and `check`; `annotate_changes` / `find_unclaimed_changes` already accept an arbitrary iterable of accounted `(collection, record_id)` pairs if a multi-claim `verify_many` wrapper is added later.
- **Bad-check fixtures & `subject_different_case`:** In `tests/fixtures/checks.json`, the non-case-related bad checks (`accepts_old_email_any_after`, `case_sensitive_address`, `conditions_split_across_two_records`) were updated to use `contains_ci` on `subject` so each bad check continues failing solely for its intended defect.
- **No push:** Changes were kept local as instructed.

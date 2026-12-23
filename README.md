# Receipts

Receipts verifies whether an AI agent's claimed outcome ("done") matches actual application state read by code, rather than trusting the agent's self-report.

Milestone 1 implements the deterministic check-testing engine (no network, no API keys, no LLM calls):
- Before/after state snapshots (`emails`, `issues`)
- A safe JSON rule interpreter (`exists`, `count`, `all`, `and`, `or`, `not`)
- Claim types (`email_sent`, `issue_created`) with witness, mutant, and variant test states
- A check admission gate (`gate(check, claim)`)
- State diffing and unclaimed-change detection
- Receipt generation (`verify`) and CLI demo (`python -m receipts demo`)

## Limitations
Passing the gate does not prove a check is correct. The gate only rejects checks that fail the current witness, mutant, and variant test cases; untested edge cases or subtle semantic bugs can still slip through.

## Live checks
`live` checks several claims across both apps in one run; `live-github` and `live-gmail` check one. Each takes a snapshot, wait while you act, take another and print a receipt. They only read, and need `COMPOSIO_API_KEY` and `COMPOSIO_USER_ID` in `.env`. Use test accounts.

A record supports at most one claim: two claimed emails with one match give `cannot_tell`.

What `verified` does not mean:
- It does not prove the agent caused the change, only that a matching record appeared between the two snapshots.
- For email it means "in Sent", not "received".
- Title and subject matching is substring matching, so "no login bug here" matches "login bug".

## Requirements
- Python 3.11+
- `pytest` (for running tests)

## Usage
```bash
pytest
python -m receipts demo
```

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

## Requirements
- Python 3.11+
- `pytest` (for running tests)

## Usage
```bash
pytest
python -m receipts demo
```

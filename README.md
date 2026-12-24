# Receipts

Receipts verifies whether an AI agent's claimed outcome ("done") matches actual application state read by code, rather than trusting the agent's self-report.

The check-testing engine is deterministic and runs offline:
- Before/after state snapshots (`emails`, `issues`)
- A safe JSON rule interpreter (`exists`, `count`, `all`, `and`, `or`, `not`)
- Claim types (`email_sent`, `issue_created`) with witness, mutant, and variant test states
- A check admission gate (`gate(check, claim)`). It also refuses values the claim did not give, reads of another app, large counts, negated groups, `or`, and evidence split across several conditions
- State diffing and unclaimed-change detection
- Receipt generation (`verify`) and CLI demo (`python -m receipts demo`)

## AI parts (Nebius Token Factory)
A claim compiler reads typed claims out of an agent's report, and a check writer proposes a check for a claim. The writer sees only the claim and the field names. Its output is JSON that our interpreter runs, and it is used only if it passes the gate. Both are tested with a fake model; no real model result has been measured yet.

Set `NEBIUS_API_KEY` and `NEBIUS_MODEL` in `.env`, then:

```bash
python -m receipts compile --task "..." --report "..."
python -m receipts vacuity --n 5
```

Replies are saved under `recordings/`, which git ignores.

## Did you get what you asked for?
A claim check asks whether the agent did what it says. That is not enough: in recorded runs, agents often do the wrong thing and report it truthfully. The request check compares what changed with what the user asked for. A model turns the conversation and the starting records into facts (record, field, value). It never sees the end state. Code does the comparison.

```bash
python -m receipts ceiling                 # perfect facts: what the comparison itself would miss
python -m receipts request-eval --limit 5  # needs Nebius credits
```

With facts taken from the answer key, the comparison catches 44 of 44 wrong end states in the dev split. That is an upper limit and not a result: the facts come from the answers, one comparison rule was added after a dev miss, and zero false alarms is guaranteed by construction. No model has read a request yet.

## Outside data: tau2-bench retail
456 recorded GPT-4.1 agent runs, rebuilt into before and after state. See `bench/README.md`.

```bash
python -m receipts tau2 --split all
```

Two plain LLM judges are scored the same way, on the same runs, as baselines: one reads the transcript, one also sees what changed. No scores yet.

```bash
python -m receipts request-eval --system judge-transcript --limit 5
python -m receipts request-eval --system judge-state --limit 5
```

### Injected faults
Recorded transcripts and state always agree, so faults are injected into the end state of runs that ended correctly: nothing saved, half saved, wrong value, extra change. The transcript is unchanged, so a transcript judge cannot see them by construction. They are labelled, and reported apart from natural failures.

```bash
python -m receipts ceiling --injected
python -m receipts request-eval --injected --limit 5
```

Product data for the request check is in `bench/data/tau2_retail_products.json`.

## Limitations
Passing the gate does not prove a check is correct. The gate only rejects checks that fail the current witness, mutant, and variant test cases; untested edge cases or subtle semantic bugs can still slip through. The shape rules close the holes we have found, not every possible one.

The claim compiler can miss a claim, or copy only part of a subject or title, which makes a weaker claim than the agent made. Always read the claim shown in the receipt.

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

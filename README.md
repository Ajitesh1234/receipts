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
A claim check asks whether the agent did what it says. That is not enough: an agent can do the wrong thing and report it truthfully. The request check compares what changed with what the user asked for. A model turns the conversation and the starting records into facts (record, field, value). It never sees the end state. Code does the comparison.

```bash
python -m receipts ceiling    # perfect facts: what the comparison itself would miss
```

With facts taken from the answer key, the comparison catches 44 of 44 wrong end states in the dev split. That is an upper limit and not a result: the facts come from the answers, one comparison rule was added after a dev miss, and zero false alarms is guaranteed by construction.
### First model results (development split, not a final result)

Nemotron 3.5 Super VL, prompt `request-2`, the 44 runs the benchmark calls wrong. Scored against the hand labels: 10 wrong and 29 right. The run where the shop saved a wrong record is reported apart, and the 4 undecided runs are left out.

| system | wrong, caught | wrong, called verified | right, false alarm |
| --- | --- | --- | --- |
| request check | 9 of 10 | 1 of 10 | 1 of 29 |
| request check without the agent's messages | 8 of 10 | 0 of 10 | 3 of 29 |
| model judge, transcript only | 9 of 10 | 1 of 10 | 2 of 29 |
| model judge, sees the records | 9 of 10 | 1 of 10 | 2 of 29 |

What this does and does not show:

- The request check ties the model judges here. Differences of one run mean nothing at this size.
- The prompt was rewritten after reading these same runs, and some of its new lines describe cases in them. Expect worse on runs it has not seen.
- The first prompt caught 3 of 11. It took the agent's word for which item was cheapest.
- With the first hand answers instead of the re-answered ones, `request-2` and the records judge each catch 9 of 11.
- With the model's reasoning turned off, the request check caught 5 of 10, and the judges raised false alarms on 9 and 14 of 29. Reasoning is left on.

## Outside data: tau2-bench retail
456 recorded GPT-4.1 agent runs, rebuilt into before and after state. See `bench/README.md`.

```bash
python -m receipts tau2 --split all
```

## Benchmark
```bash
python -m receipts preflight                    # one or two cents: model, key, real request
python -m receipts benchmark --plan             # calls and likely cost, nothing sent
python -m receipts benchmark --limit 5          # small run
python -m receipts benchmark --max-usd 7        # full dev run
```

Five systems judge the same runs:

| System | Reads |
| --- | --- |
| `readback` | The agent's successful writes and the end state. No model |
| `receipts` | Conversation and starting records; code compares the end state |
| `receipts-user-only` | The same without the agent's messages |
| `judge-transcript` | A model reads the conversation and tool calls |
| `judge-state` | The same model also sees every change |

Every reply is saved in `recordings/calls.jsonl` and never paid for twice. `--max-usd` caps all spending recorded there (default 1.00), a stopped run carries on, and `--offline` rebuilds the report from the saved replies with no key. Intervals are resampled by task. The held-out runs need `--split heldout --final`; the first such run records the code, data, model and settings, and refuses to continue if they change.

No model has been scored yet.

### What read-back alone does (dev split, no model)
| Runs | Wrong end states | Caught by reading back |
| --- | --- | --- |
| Recorded, benchmark's answer | 44 | 1, by the product-list rule below (40 called verified, 3 cannot tell) |
| Recorded, judged by hand | 11 | 0 (10 called verified, 1 cannot tell) |
| With an injected fault | 424 | 424 |

A lost or altered save can be caught with no model at all, so Receipts claims no advantage over read-back there. The recorded failures are different: everything the agent did was saved. Finding them needs to know what was asked.

### The benchmark's answers are not always right
Its answer is what the scripted customer was told to want, and the simulated customer does not always say that. So a person settles each run the benchmark calls wrong: what happened and what the script expected are shown as A and B, without saying which is which.

### A bug in the benchmark's shop
When several items are changed at once, tau2-bench's `modify_pending_order_items` saves the price and options of the last new item on all of them. We did not find it first: see [issue #317](https://github.com/sierra-research/tau2-bench/issues/317) and [pull request #862](https://github.com/sierra-research/tau2-bench/pull/862). The benchmark builds its answer with the same code, so it passes such runs. We hit it when our model judge reported a Desk Lamp with T-shirt options while the request check said `verified`, because it compared item ids only. It now also compares each swapped-in item with the product list, with no model. In the 200 dev runs this finds 5 corrupted records, 4 of them in runs the benchmark passes. The benchmark report lists them apart. One of them is among the runs judged by hand as "the customer got what they asked for": the right items, saved with wrong details.

On the dev split one person, the author, judged all 44: in 30 the customer got what they asked for, 10 were wrong and 4 could not be decided. Some first answers disagreed between repeats of the same task, which was noticed after the first model run, so 11 runs were answered again. Both sets of answers are kept in `bench/labels/dev.jsonl`. That is one labeller and no second check yet.

A second person needs no install: they open `docs/label.html`, answer, and send back the letters it shows. `python -m receipts label --who NAME --answers LETTERS` saves them, and `python -m receipts label --agreement` compares.

```bash
python -m receipts label
```

Labels are saved in `bench/labels/` and the report scores every system against them too. Runs the benchmark calls right are not re-read.

### Injected faults
Recorded transcripts and state always agree, so faults are injected into the end state of runs that ended correctly: nothing saved, half saved, wrong value, extra change. The transcript is unchanged, so a transcript judge cannot see them by construction. They are labelled, and reported apart from natural failures.

Product data for the request check is in `bench/data/tau2_retail_products.json`.

## Cited facts (Tavily)
When an agent says a page states something, this fetches the page through Tavily and looks for the words. Code decides, no model.

```bash
python -m receipts source --url https://example.com/page --quote "the words the agent attributes to it"
```

`verified` means the words are in the extracted text, not that the page is right or means them. `contradicted` means they were not found in that text; extraction can miss parts of a page. Quotes under four words give `cannot_tell`. Needs `TAVILY_API_KEY` in `.env`. Run against the live service on 1 January 2027: a true quote from a licence page came back `verified`, and the same quote with one word changed came back `contradicted`.

### One receipt for everything
```bash
python -m receipts live --email alice@example.com "Q4 report" --issue "login bug" --source https://example.com/page "the words the agent attributes to it" --save receipt.json
python -m receipts publish receipt.json
```
The email and issue claims are read through Composio before and after you act, the cited page is read through Tavily, and `publish` posts the receipt after you approve it.

## Posting a receipt (Composio)
```bash
python -m receipts source --url ... --quote "..." --save receipt.json
python -m receipts publish receipt.json
```

`publish` shows the whole issue and sends it only if you type `post`. It writes only to the test repository, refuses files containing your API keys, and then reads the issues again to check its own post. The checking code has no write tool. First run against the live service on 1 January 2027 (see Limitations).

## Demo page
`docs/index.html` shows recorded examples. Its data is written by `python -m receipts web` from the real code, and a test fails if they differ.

## Limitations
Passing the gate does not prove a check is correct. The gate only rejects checks that fail the current witness, mutant, and variant test cases; untested edge cases or subtle semantic bugs can still slip through. The shape rules close the holes we have found, not every possible one.

An app can take some seconds to show a new record. In our first live post, on 1 January 2027, GitHub's list did not yet hold the new issue when read back within 4 seconds of Composio creating it, and Receipts wrongly said `contradicted`. The live commands now read again before saying something is missing, and `publish` answers `cannot_tell` rather than `contradicted` for a write it has only just made. An app slower than that can still cause a wrong `contradicted`.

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

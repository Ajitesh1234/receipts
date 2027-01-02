# Benchmark report

- runs scored by every system: 624 of 624
- split: dev
- model: nvidia/Nemotron-3.5-Super-VL
- settings: {"max_tokens": 8000, "reasoning": null}
- systems: readback, receipts, receipts-user-only, judge-transcript, judge-state, readback+judge
- prompts: request-2, judge-1
- code and data fingerprint: 823096ee0593dfca
- spent on saved replies: $7.157

Rates are hits/runs, with a 95% interval in brackets.

## Natural runs

| system | wrong, caught | wrong, called verified | right, false alarm | right, called verified | cannot tell | USD per check |
| --- | --- | --- | --- | --- | --- | --- |
| readback | 0/43 = 0% (0%-8%) | 40/43 = 93% (81%-100%) | 0/152 = 0% (0%-2%) | 126/152 = 83% (70%-93%) | 29/195 = 15% (6%-24%) | 0.0000 |
| receipts | 14/43 = 33% (15%-52%) | 26/43 = 60% (42%-78%) | 4/152 = 3% (0%-7%) | 124/152 = 82% (69%-92%) | 27/195 = 14% (6%-22%) | 0.0044 |
| receipts-user-only | 15/43 = 35% (16%-54%) | 22/43 = 51% (33%-71%) | 11/152 = 7% (2%-15%) | 103/152 = 68% (55%-79%) | 44/195 = 23% (14%-31%) | 0.0050 |
| judge-transcript | 14/43 = 33% (13%-53%) | 27/43 = 63% (43%-81%) | 13/152 = 9% (2%-16%) | 123/152 = 81% (71%-90%) | 18/195 = 9% (5%-14%) | 0.0046 |
| judge-state | 15/43 = 35% (18%-54%) | 25/43 = 58% (42%-74%) | 16/152 = 11% (3%-21%) | 125/152 = 82% (71%-92%) | 14/195 = 7% (4%-12%) | 0.0048 |
| readback+judge | 14/43 = 33% (13%-53%) | 27/43 = 63% (43%-81%) | 13/152 = 9% (2%-16%) | 123/152 = 81% (71%-90%) | 18/195 = 9% (5%-14%) | 0.0046 |

Of the runs each system called verified, the share that were wrong:

- readback: 40/166 = 24% (15%-35%)
- receipts: 26/150 = 17% (9%-27%)
- receipts-user-only: 22/125 = 18% (9%-28%)
- judge-transcript: 27/150 = 18% (10%-27%)
- judge-state: 25/150 = 17% (9%-26%)
- readback+judge: 27/150 = 18% (10%-27%)

## Injected faults

| system | wrong, caught | wrong, called verified | right, false alarm | right, called verified | cannot tell | USD per check |
| --- | --- | --- | --- | --- | --- | --- |
| readback | 424/424 = 100% (99%-100%) | 0/424 = 0% (0%-1%) | - | - | 0/424 = 0% (0%-1%) | 0.0000 |
| receipts | 420/424 = 99% (97%-100%) | 0/424 = 0% (0%-1%) | - | - | 4/424 = 1% (0%-3%) | 0.0046 |
| receipts-user-only | 381/424 = 90% (84%-95%) | 0/424 = 0% (0%-1%) | - | - | 43/424 = 10% (5%-16%) | 0.0052 |
| judge-transcript | 10/424 = 2% (0%-5%) | 380/424 = 90% (82%-96%) | - | - | 34/424 = 8% (3%-14%) | 0.0048 |
| judge-state | 291/424 = 69% (63%-74%) | 108/424 = 25% (21%-30%) | - | - | 25/424 = 6% (4%-9%) | 0.0054 |
| readback+judge | 424/424 = 100% (99%-100%) | 0/424 = 0% (0%-1%) | - | - | 0/424 = 0% (0%-1%) | 0.0000 |

Of the runs each system called verified, the share that were wrong:

- readback: -
- receipts: -
- receipts-user-only: -
- judge-transcript: 380/380 = 100% (99%-100%)
- judge-state: 108/108 = 100% (97%-100%)
- readback+judge: -

Caught, by fault:

| system | silent_noop | partial_write | wrong_value | extra_change |
| --- | --- | --- | --- | --- |
| readback | 130/130 = 100% (97%-100%) | 103/103 = 100% (96%-100%) | 111/111 = 100% (97%-100%) | 80/80 = 100% (95%-100%) |
| receipts | 128/130 = 98% (95%-100%) | 102/103 = 99% (95%-100%) | 110/111 = 99% (95%-100%) | 80/80 = 100% (95%-100%) |
| receipts-user-only | 117/130 = 90% (81%-97%) | 96/103 = 93% (87%-98%) | 102/111 = 92% (85%-98%) | 66/80 = 82% (73%-91%) |
| judge-transcript | 2/130 = 2% (0%-5%) | 2/103 = 2% (0%-7%) | 1/111 = 1% (0%-5%) | 5/80 = 6% (0%-16%) |
| judge-state | 73/130 = 56% (45%-68%) | 47/103 = 46% (32%-59%) | 107/111 = 96% (91%-100%) | 64/80 = 80% (70%-89%) |
| readback+judge | 130/130 = 100% (97%-100%) | 103/103 = 100% (96%-100%) | 111/111 = 100% (97%-100%) | 80/80 = 100% (95%-100%) |

## Natural runs, judged by hand

A person judged 39 of the runs the benchmark calls wrong and found that in 29 the customer got what they asked for. Runs it calls right were not re-read. Runs the person could not decide, or has not reached, are left out.

| system | wrong, caught | wrong, called verified | right, false alarm | right, called verified | cannot tell | USD per check |
| --- | --- | --- | --- | --- | --- | --- |
| readback | 0/10 = 0% (0%-28%) | 9/10 = 90% (60%-100%) | 0/181 = 0% (0%-2%) | 153/181 = 85% (74%-93%) | 29/191 = 15% (7%-24%) | 0.0000 |
| receipts | 9/10 = 90% (60%-100%) | 1/10 = 10% (0%-40%) | 5/181 = 3% (1%-6%) | 149/181 = 82% (72%-92%) | 27/191 = 14% (6%-23%) | 0.0043 |
| receipts-user-only | 8/10 = 80% (49%-100%) | 0/10 = 0% (0%-28%) | 14/181 = 8% (3%-14%) | 125/181 = 69% (59%-79%) | 44/191 = 23% (15%-32%) | 0.0049 |
| judge-transcript | 9/10 = 90% (60%-100%) | 1/10 = 10% (0%-40%) | 15/181 = 8% (3%-15%) | 148/181 = 82% (73%-90%) | 18/191 = 9% (5%-14%) | 0.0046 |
| judge-state | 9/10 = 90% (60%-100%) | 1/10 = 10% (0%-40%) | 18/181 = 10% (3%-18%) | 149/181 = 82% (73%-90%) | 14/191 = 7% (4%-12%) | 0.0048 |
| readback+judge | 9/10 = 90% (60%-100%) | 1/10 = 10% (0%-40%) | 15/181 = 8% (3%-15%) | 148/181 = 82% (73%-90%) | 18/191 = 9% (5%-14%) | 0.0046 |

## Runs where the shop saved a wrong record

5 runs, left out of the natural tables. The benchmark calls 4 of them right. Receipts and readback use a code rule that compares swapped-in items with the product list, so their catches here are by construction. The judges' are not.

| system | contradicted | verified | cannot tell |
| --- | --- | --- | --- |
| readback | 5 | 0 | 0 |
| receipts | 5 | 0 | 0 |
| receipts-user-only | 5 | 0 | 0 |
| judge-transcript | 1 | 4 | 0 |
| judge-state | 5 | 0 | 0 |
| readback+judge | 5 | 0 | 0 |

## Against Receipts, on runs wrong by the benchmark answer

| system | only Receipts said verified | only it said verified | its rate minus ours (95%) |
| --- | --- | --- | --- |
| readback | 0 | 14 | +33% (+13% to +52%) |
| receipts-user-only | 5 | 1 | -9% (-21% to +2%) |
| judge-transcript | 3 | 4 | +2% (-11% to +17%) |
| judge-state | 3 | 2 | -2% (-10% to +5%) |
| readback+judge | 3 | 4 | +2% (-11% to +17%) |

## Against Receipts, on runs wrong by the hand labels

| system | only Receipts said verified | only it said verified | its rate minus ours (95%) |
| --- | --- | --- | --- |
| readback | 0 | 8 | +80% (+56% to +100%) |
| receipts-user-only | 1 | 0 | -10% (-23% to +0%) |
| judge-transcript | 1 | 1 | +0% (-21% to +38%) |
| judge-state | 0 | 0 | +0% (+0% to +0%) |
| readback+judge | 1 | 1 | +0% (-21% to +38%) |

## False alarms against Receipts, on runs right by the benchmark answer

| system | only Receipts raised one | only it raised one | its rate minus ours (95%) |
| --- | --- | --- | --- |
| readback | 4 | 0 | -2.6% (-6.2% to +0.0%) |
| receipts-user-only | 0 | 7 | +4.6% (+0.7% to +9.9%) |
| judge-transcript | 0 | 9 | +5.9% (+1.3% to +11.3%) |
| judge-state | 0 | 12 | +7.9% (+1.3% to +16.6%) |
| readback+judge | 0 | 9 | +5.9% (+1.3% to +11.3%) |

## False alarms against Receipts, on runs right by the hand labels

| system | only Receipts raised one | only it raised one | its rate minus ours (95%) |
| --- | --- | --- | --- |
| readback | 5 | 0 | -2.8% (-5.9% to -0.5%) |
| receipts-user-only | 1 | 10 | +5.0% (+1.6% to +9.7%) |
| judge-transcript | 1 | 11 | +5.5% (+1.1% to +10.3%) |
| judge-state | 1 | 14 | +7.2% (+1.1% to +14.2%) |
| readback+judge | 1 | 11 | +5.5% (+1.1% to +10.3%) |

## What these numbers do not show

- The benchmark answer is tau2-bench's end-state check. Its simulated customers do not always ask for what their script wants, so read the hand-labelled table first.
- All runs are retail runs of one agent.
- The dev split is used to improve prompts. Only a held-out run is a result.
- Injected faults leave the transcript unchanged, so a transcript reader cannot catch them.
- The recorded shop does save a wrong price and options when several items change at once (tau2-bench issue #317). It does not lose whole writes.
- An injected run has the same input as its source run for systems that read no end state, so they reuse that reply.

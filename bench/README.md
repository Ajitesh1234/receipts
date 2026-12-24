# Outside test data

`data/tau2_retail_gpt41.jsonl.gz` holds 456 recorded agent runs from
[tau2-bench](https://github.com/sierra-research/tau2-bench) (MIT licence, copy in
`data/LICENSE-tau2`), rebuilt into before and after records.

- Source file: `data/tau2/results/final/gpt-4.1-2025-04-14_retail_default_gpt-4.1-2025-04-14_4trials.json`
- tau2-bench commit used to replay: `9daa383`
- The export stops if any replayed run disagrees with the recorded end-state result.
- `data/tau2_retail_products.json` is the shop's product list before any run.
- Records kept: the users a conversation mentions, their orders, and anything the run changed.

To rebuild (Python 3.12 or 3.13; 3.13 also needs `audioop-lts`):

```bash
git clone https://github.com/sierra-research/tau2-bench && cd tau2-bench
git checkout 9daa383 && pip install . audioop-lts
TAU2_DATA_DIR=$PWD/data python <receipts>/bench/tau2_export.py <source file> <receipts>/bench/data/tau2_retail_gpt41.jsonl.gz
```

## Rules for using it
- Design and tune on the `dev` split only. `heldout` is for the final run.
- `truth` is for scoring. Code that produces a verdict must not read it.
- Whole-set failure counts were looked at before the split was made. No check was designed on them.

## What it does not show
One agent model, one domain. The "right answer" is the benchmark's, which Receipts
would not have in real use, so these counts are not a catch rate.

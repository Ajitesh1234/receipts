# AGENTS.md

## Design rules
1. Never exec or eval model output. A check is JSON in the small rule language below, run by our interpreter.
2. A check writer (added later) sees only the structured claim and the field names. It never sees the agent's report or observed values.
3. Snapshots of app state are collected by code only, before and after the task.
4. Verdicts are verified, contradicted or cannot_tell. Invalid check, rejected check or missing data means cannot_tell. Never guess.
5. Report only what was observed: "in the Sent folder", never "the recipient received it".

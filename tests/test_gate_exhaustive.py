"""Attack the gate with every small check, judged against an independent answer.

Every one-part check, and every "and" of two, is tried. Those that pass the
gate's test states are run on random app states. None may say yes when the
reference answer says the claimed action did not happen.
"""

from itertools import combinations
import random

from receipts.claims import build_test_cases, email_sent, issue_created
from receipts.gate import gate
from receipts.interpreter import evaluate
from receipts.snapshot import Snapshot

WORLDS = 800


def _pred(field, value, op="contains_ci"):
    return {"field": field, "is": op, "value": value}


def _leaves(collection, predicates):
    wheres = [list(c) for n in range(len(predicates) + 1)
              for c in combinations(predicates, n)
              if sum(p["field"] == "folder" for p in c) <= 1]
    for scope in ("new", "became_true", "any_after"):
        for where in wheres:
            base = {"collection": collection, "scope": scope, "where": where}
            yield {"op": "exists", **base}
            yield {"op": "not", "check": {"op": "exists", **base}}
            for comparator in ("eq", "gte", "lte"):
                for number in (0, 1, 2):
                    yield {"op": "count", **base, comparator: number}


def _bits(check, states):
    """One bit per state on which the check is true."""
    return sum(1 << n for n, (b, a) in enumerate(states) if evaluate(check, b, a))


def _states(collection, record, change, seed=7):
    rng = random.Random(seed)
    for _ in range(WORLDS):
        before = [record(rng, f"r{n}") for n in range(rng.randint(0, 4))]
        after = [change(rng, r) for r in before if rng.random() > 0.1]
        after += [record(rng, f"n{n}") for n in range(rng.randint(0, 3))]
        yield (Snapshot("s", "t0", {collection: before}),
               Snapshot("s", "t1", {collection: after}))


def _attack(claim, collection, predicates, states, happened):
    cases = build_test_cases(claim)
    case_states = [(c.before, c.after) for c in cases]
    wanted = sum(1 << n for n, c in enumerate(cases) if c.expected)
    truth = sum(1 << n for n, (b, a) in enumerate(states) if happened(b, a))
    assert 0 < bin(truth).count("1") < len(states)

    parts = [(c, _bits(c, case_states), _bits(c, states))
             for c in _leaves(collection, predicates)]
    admitted, wrong = 0, []
    for i, (first, cases_1, worlds_1) in enumerate(parts):
        # j == i stands for the single part on its own.
        for j in range(i, len(parts)):
            second, cases_2, worlds_2 = parts[j]
            # The gate's rule: the pair passes, and one part passes alone.
            if cases_1 & cases_2 != wanted or wanted not in (cases_1, cases_2):
                continue
            admitted += 1
            if worlds_1 & worlds_2 & ~truth:
                wrong.append(first if i == j else {"op": "and", "checks": [first, second]})
    return parts, admitted, wrong


def test_no_admitted_email_check_verifies_something_that_did_not_happen():
    claim = email_sent("a@x.com", "Q4 report")

    def record(rng, rec_id):
        return {"id": rec_id, "folder": rng.choice(["sent", "draft", "inbox"]),
                "to": [rng.choice(["a@x.com", "b@x.com"])], "cc": [],
                "subject": rng.choice(["Q4 report", "Re: q4 REPORT", "Q4", "hello"]),
                "labels": []}

    def change(rng, rec):
        send = rec["folder"] == "draft" and rng.random() < 0.2
        return {**rec, "folder": "sent"} if send else rec

    def matches(r):
        return (r["folder"] == "sent" and "a@x.com" in r["to"]
                and "q4 report" in r["subject"].casefold())

    def happened(before, after):
        old = before.by_id("emails")
        return any(matches(r) and not (r["id"] in old and matches(old[r["id"]]))
                   for r in after.records("emails"))

    predicates = [_pred("folder", "sent", "eq"), _pred("folder", "draft", "eq"),
                  _pred("folder", "inbox", "eq"), _pred("to", "a@x.com"),
                  _pred("subject", "Q4 report")]
    states = list(_states("emails", record, change))
    parts, admitted, wrong = _attack(claim, "emails", predicates, states, happened)
    assert admitted > 0 and wrong == []
    # The shortcut above must agree with the real gate on single parts.
    want = [(c.before, c.after, c.expected) for c in build_test_cases(claim)]
    for check, _, _ in parts:
        assert gate(check, claim).admitted == all(
            evaluate(check, b, a) == e for b, a, e in want)


def _assert_shortcut_matches_gate(claim, parts, sample=1500):
    rng = random.Random(1)
    for _ in range(sample):
        (a, cases_a, _), (b, cases_b, _) = rng.choice(parts), rng.choice(parts)
        cases = build_test_cases(claim)
        wanted = sum(1 << n for n, c in enumerate(cases) if c.expected)
        expected = cases_a & cases_b == wanted and wanted in (cases_a, cases_b)
        assert gate({"op": "and", "checks": [a, b]}, claim).admitted == expected


def test_no_admitted_issue_check_verifies_something_that_did_not_happen():
    claim = issue_created("o/r", "login bug", ["bug", "p1"])

    def record(rng, rec_id):
        return {"id": rec_id, "repo": rng.choice(["o/r", "o/r", "other/repo"]),
                "title": rng.choice(["login bug", "New Login Bug", "login", "typo"]),
                "state": rng.choice(["open", "closed"]),
                "labels": rng.choice([[], ["bug"], ["p1"], ["bug", "p1"]])}

    def change(rng, rec):
        return {**rec, "title": "login bug"} if rng.random() < 0.2 else rec

    def happened(before, after):
        old = before.by_id("issues")
        return any(r["id"] not in old and r["repo"] == "o/r"
                   and "login bug" in r["title"].casefold()
                   and {"bug", "p1"} <= set(r["labels"])
                   for r in after.records("issues"))

    predicates = [_pred("repo", "o/r", "eq"), _pred("title", "login bug"),
                  _pred("labels", "bug", "contains"), _pred("labels", "p1", "contains")]
    states = list(_states("issues", record, change))
    parts, admitted, wrong = _attack(claim, "issues", predicates, states, happened)
    assert admitted > 0 and wrong == []
    _assert_shortcut_matches_gate(claim, parts)

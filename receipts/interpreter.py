"""Safe JSON rule interpreter for evaluating checks on (before, after) snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from receipts.snapshot import COLLECTION_FIELDS, Snapshot

VALID_SCOPES = frozenset({"new", "became_true", "any_after"})
VALID_MATCH_OPS = frozenset({"eq", "contains", "contains_ci"})
VALID_OPS = frozenset({"exists", "count", "all", "and", "or", "not"})
COUNT_COMPARATORS = frozenset({"eq", "gte", "lte"})


class CheckError(ValueError):
    """Raised when a check specification has invalid syntax, keys, fields, or operators."""


@dataclass(frozen=True)
class CheckResult:
    """Result of evaluating a check, including matched record IDs."""

    passed: bool
    matched_ids: list[str]
    matched_records: list[tuple[str, str]] = ()  # type: ignore[assignment]


def _is_non_bool_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_predicate(pred: Any, collection: str) -> None:
    if not isinstance(pred, dict):
        raise CheckError("Predicate must be a dict")

    expected_keys = {"field", "is", "value"}
    keys = set(pred.keys())
    if keys != expected_keys:
        unknown = keys - expected_keys
        missing = expected_keys - keys
        raise CheckError(
            f"Invalid predicate keys (unknown={sorted(unknown)}, missing={sorted(missing)})"
        )

    field_name = pred["field"]
    if not isinstance(field_name, str) or field_name not in COLLECTION_FIELDS[collection]:
        raise CheckError(
            f"Unknown field {field_name!r} for collection {collection!r}"
        )

    match_op = pred["is"]
    if not isinstance(match_op, str) or match_op not in VALID_MATCH_OPS:
        raise CheckError(f"Unknown match operator {match_op!r}")

    value = pred["value"]
    if match_op in {"contains", "contains_ci"} and not isinstance(value, str):
        raise CheckError(
            f"Operator {match_op!r} requires a string value, got {type(value).__name__}"
        )


def _validate_predicates(preds: Any, collection: str, key_name: str, *, allow_empty: bool) -> None:
    if not isinstance(preds, list):
        raise CheckError(f"{key_name!r} must be a list of predicates")
    if not allow_empty and len(preds) == 0:
        raise CheckError(f"{key_name!r} must not be empty")
    for pred in preds:
        _validate_predicate(pred, collection)


def _validate_scope_and_collection(check: dict[str, Any]) -> tuple[str, str]:
    collection = check.get("collection")
    if not isinstance(collection, str) or collection not in COLLECTION_FIELDS:
        raise CheckError(f"Unknown collection {collection!r}")
    scope = check.get("scope")
    if not isinstance(scope, str) or scope not in VALID_SCOPES:
        raise CheckError(f"Unknown scope {scope!r}")
    return collection, scope


def validate_check(check: Any) -> None:
    """Recursively validate a check AST, raising CheckError on any invalid construct."""
    if not isinstance(check, dict):
        raise CheckError("Check must be a JSON object (dict)")

    op = check.get("op")
    if not isinstance(op, str) or op not in VALID_OPS:
        raise CheckError(f"Unknown check op {op!r}")

    keys = set(check.keys())

    if op == "exists":
        expected = {"op", "collection", "scope", "where"}
        if keys != expected:
            raise CheckError(f"Invalid keys for 'exists': {sorted(keys)}")
        collection, _ = _validate_scope_and_collection(check)
        _validate_predicates(check["where"], collection, "where", allow_empty=True)

    elif op == "count":
        comp_keys = keys & COUNT_COMPARATORS
        if len(comp_keys) != 1:
            raise CheckError(
                "'count' requires exactly one comparator from ('eq', 'gte', 'lte')"
            )
        expected = {"op", "collection", "scope", "where"} | comp_keys
        if keys != expected:
            raise CheckError(f"Invalid keys for 'count': {sorted(keys)}")
        comp_key = next(iter(comp_keys))
        comp_val = check[comp_key]
        if not _is_non_bool_int(comp_val) or comp_val < 0:
            raise CheckError(f"'count' comparator {comp_key!r} must be a non-negative int")
        collection, _ = _validate_scope_and_collection(check)
        _validate_predicates(check["where"], collection, "where", allow_empty=True)

    elif op == "all":
        expected = {"op", "collection", "scope", "where", "require"}
        if keys != expected:
            raise CheckError(f"Invalid keys for 'all': {sorted(keys)}")
        collection, _ = _validate_scope_and_collection(check)
        _validate_predicates(check["where"], collection, "where", allow_empty=True)
        _validate_predicates(check["require"], collection, "require", allow_empty=False)

    elif op in {"and", "or"}:
        expected = {"op", "checks"}
        if keys != expected:
            raise CheckError(f"Invalid keys for {op!r}: {sorted(keys)}")
        subchecks = check["checks"]
        if not isinstance(subchecks, list) or len(subchecks) == 0:
            raise CheckError(f"{op!r} requires a non-empty 'checks' list")
        for sub in subchecks:
            validate_check(sub)

    elif op == "not":
        expected = {"op", "check"}
        if keys != expected:
            raise CheckError(f"Invalid keys for 'not': {sorted(keys)}")
        validate_check(check["check"])


def _match_predicate(record: dict[str, Any], pred: dict[str, Any]) -> bool:
    field_name = pred["field"]
    if field_name not in record:
        return False
    actual = record[field_name]
    op = pred["is"]
    target = pred["value"]

    if op == "eq":
        return actual == target

    if isinstance(actual, str):
        if op == "contains":
            return target in actual
        if op == "contains_ci":
            return target.casefold() in actual.casefold()

    if isinstance(actual, list):
        if op == "contains":
            return target in actual
        if op == "contains_ci":
            target_cf = target.casefold()
            return any(isinstance(item, str) and item.casefold() == target_cf for item in actual)

    return False


def _matches_all(record: dict[str, Any], predicates: list[dict[str, Any]]) -> bool:
    return all(_match_predicate(record, pred) for pred in predicates)


def _select_scoped_records(
    collection: str,
    scope: str,
    where: list[dict[str, Any]],
    before: Snapshot,
    after: Snapshot,
) -> list[dict[str, Any]]:
    before_by_id = before.by_id(collection)
    selected: list[dict[str, Any]] = []

    for rec_after in after.records(collection):
        if not _matches_all(rec_after, where):
            continue
        rec_id = rec_after["id"]
        if scope == "any_after":
            selected.append(rec_after)
        elif scope == "new":
            if rec_id not in before_by_id:
                selected.append(rec_after)
        elif scope == "became_true":
            rec_before = before_by_id.get(rec_id)
            if rec_before is None or not _matches_all(rec_before, where):
                selected.append(rec_after)

    return selected


def _dedupe_ids(id_lists: list[list[str]]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for ids in id_lists:
        for rec_id in ids:
            if rec_id not in seen:
                seen.add(rec_id)
                out.append(rec_id)
    return out


def _dedupe_records(record_lists: list[list[tuple[str, str]]]) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for recs in record_lists:
        for item in recs:
            if item not in seen:
                seen.add(item)
                out.append(item)
    return out


def _eval_node(check: dict[str, Any], before: Snapshot, after: Snapshot) -> CheckResult:
    op = check["op"]

    if op == "exists":
        col = check["collection"]
        matched = _select_scoped_records(
            col, check["scope"], check["where"], before, after
        )
        return CheckResult(
            passed=len(matched) > 0,
            matched_ids=[r["id"] for r in matched],
            matched_records=[(col, r["id"]) for r in matched],
        )

    if op == "count":
        col = check["collection"]
        matched = _select_scoped_records(
            col, check["scope"], check["where"], before, after
        )
        n = len(matched)
        if "eq" in check:
            passed = n == check["eq"]
        elif "gte" in check:
            passed = n >= check["gte"]
        else:
            passed = n <= check["lte"]
        return CheckResult(
            passed=passed,
            matched_ids=[r["id"] for r in matched] if passed else [],
            matched_records=[(col, r["id"]) for r in matched] if passed else [],
        )

    if op == "all":
        col = check["collection"]
        matched = _select_scoped_records(
            col, check["scope"], check["where"], before, after
        )
        if not matched:
            return CheckResult(passed=False, matched_ids=[], matched_records=[])
        passed = all(_matches_all(r, check["require"]) for r in matched)
        return CheckResult(
            passed=passed,
            matched_ids=[r["id"] for r in matched] if passed else [],
            matched_records=[(col, r["id"]) for r in matched] if passed else [],
        )

    if op == "and":
        results = [_eval_node(sub, before, after) for sub in check["checks"]]
        passed = all(r.passed for r in results)
        return CheckResult(
            passed=passed,
            matched_ids=_dedupe_ids([r.matched_ids for r in results]) if passed else [],
            matched_records=_dedupe_records([list(r.matched_records) for r in results]) if passed else [],
        )

    if op == "or":
        results = [_eval_node(sub, before, after) for sub in check["checks"]]
        passed = any(r.passed for r in results)
        return CheckResult(
            passed=passed,
            matched_ids=_dedupe_ids([r.matched_ids for r in results if r.passed]),
            matched_records=_dedupe_records([list(r.matched_records) for r in results if r.passed]),
        )

    # op == "not"
    inner = _eval_node(check["check"], before, after)
    return CheckResult(passed=not inner.passed, matched_ids=[], matched_records=[])


def evaluate_check(check: Any, before: Snapshot, after: Snapshot) -> CheckResult:
    """Validate and evaluate a check on (before, after), returning a CheckResult."""
    validate_check(check)
    return _eval_node(check, before, after)


def evaluate(check: Any, before: Snapshot, after: Snapshot) -> bool:
    """Validate and evaluate a check on (before, after), returning True or False."""
    return evaluate_check(check, before, after).passed

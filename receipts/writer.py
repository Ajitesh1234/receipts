"""AI check writer. Its output is data, and is used only if it passes the gate."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

from receipts.claims import Claim
from receipts.gate import GateResult, gate
from receipts.model_client import Messages, ModelClient, ModelReply
from receipts.model_json import parse_object
from receipts.verify import claim_collection

# Bump when the prompt changes: measured rates belong to one prompt.
PROMPT_VERSION = "writer-1"

_FIELDS = {
    "emails": (
        "id (string), folder (string: draft, sent or inbox), to (list of addresses), "
        "cc (list of addresses), subject (string), labels (list of strings)"
    ),
    "issues": (
        "id (string), repo (string: owner/name), title (string), "
        "state (string: open or closed), labels (list of strings)"
    ),
}

_LANGUAGE = """A check is one JSON object. It is evaluated on the records that existed
before a task and the records that exist after it, and returns true or false.

Forms (use exactly these keys):
{"op": "exists", "collection": C, "scope": S, "where": [P, ...]}
{"op": "count", "collection": C, "scope": S, "where": [P, ...], "eq": N}  ("gte" or "lte" may replace "eq")
{"op": "all", "collection": C, "scope": S, "where": [P, ...], "require": [P, ...]}
{"op": "and", "checks": [CHECK, ...]}
{"op": "not", "check": CHECK}

Scope S selects records that match every predicate in "where":
"new": the record did not exist before.
"became_true": the record matches after, and did not exist or did not match before.
"any_after": every matching record that exists after.

Predicate P: {"field": F, "is": M, "value": V}
M is "eq", "contains" or "contains_ci" (ignores case).
On a string field, contains means substring. On a list field, it means one whole element.

Limits:
- Read only the collection named for the claim.
- N is 0, 1 or 2.
- "not" may wrap only an "exists" check.
- There is no "or".
- With "and", one part alone must already decide the claim. Other parts may only add conditions."""


def build_writer_messages(claim: Claim) -> Messages:
    """The writer's whole input: the structured claim and the field names."""
    collection = claim_collection(claim)
    system = (
        "You write checks that decide from application state whether a claim is true.\n\n"
        f"{_LANGUAGE}\n\n"
        "The check must be true if the claimed action really happened during the task, "
        "in any reasonable way it could have happened, and false otherwise.\n"
        "Compare only with values given in the claim or with the folder and state values "
        "listed for the fields.\n"
        "Reply with the check as one JSON object and nothing else."
    )
    user = (
        f"Collection: {collection}\n"
        f"Fields: {_FIELDS[collection]}\n"
        f"Claim: {json.dumps(claim.to_dict(), ensure_ascii=False)}"
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


@dataclass(frozen=True)
class WrittenCheck:
    """One attempt by the model to write a check for a claim."""

    claim: Claim
    proposed: dict[str, Any] | None
    gate_result: GateResult
    reply: ModelReply

    @property
    def check(self) -> dict[str, Any] | None:
        """The check to use, or None, which makes the verdict cannot_tell."""
        return self.proposed if self.gate_result.admitted else None


def write_check(claim: Claim, model: ModelClient) -> WrittenCheck:
    """Ask for a check and test it. Raises ModelError if there is no reply."""
    reply = model.complete(build_writer_messages(claim))
    try:
        proposed = parse_object(reply.content)
    except ValueError as exc:
        rejected = GateResult(
            admitted=False, failed_cases=["unusable_reply"], error=str(exc)
        )
        return WrittenCheck(claim, None, rejected, reply)
    return WrittenCheck(claim, proposed, gate(proposed, claim), reply)

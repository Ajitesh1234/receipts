"""Does the cited page say what the agent says it says?

Tavily fetches the page; code looks for the quoted words. No model decides.
"verified" means the words are in the extracted text, not that the page is
right, and not that the page means them.
"""

from __future__ import annotations

from datetime import datetime, timezone
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, Mapping
import unicodedata
from urllib.parse import urlsplit

from receipts.composio_client import ConfigError, _read_env_keys, redact_secret
from receipts.model_client import _http_post

# Fixed, so the key is never sent anywhere else.
EXTRACT_URL = "https://api.tavily.com/extract"
MIN_QUOTE_WORDS = 4
MIN_PAGE_WORDS = 30
_CHARACTERS = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-",
    "\u2212": "-",
})


class SourceError(RuntimeError):
    """The page could not be fetched."""


def load_tavily_key(
    env: Mapping[str, str] | None = None, env_path: Path | None = None
) -> str:
    key = (os.environ if env is None else env).get("TAVILY_API_KEY", "").strip()
    if not key:
        path = Path(".env") if env_path is None else env_path
        key = _read_env_keys(path, frozenset({"TAVILY_API_KEY"})).get("TAVILY_API_KEY", "")
    if not key:
        raise ConfigError("Missing TAVILY_API_KEY (set in environment or .env)")
    return key


def extract(
    url: str, key: str,
    post: Callable[[str, dict[str, str], bytes, float], bytes] = _http_post,
) -> str:
    """The page's text as Tavily returns it."""
    body = json.dumps({"urls": [url], "extract_depth": "basic", "format": "text"})
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    try:
        data = json.loads(post(EXTRACT_URL, headers, body.encode("utf-8"), 90.0))
        results = data.get("results") or []
        if not results:
            failed = data.get("failed_results") or [{}]
            raise SourceError(f"Tavily could not extract the page: {failed[0].get('error')}")
        text = results[0]["raw_content"]
    except SourceError as exc:
        raise SourceError(redact_secret(str(exc), key)) from None
    except Exception as exc:
        raise SourceError(redact_secret(f"Tavily request failed: {exc!r}", key)) from None
    if not isinstance(text, str):
        raise SourceError("Tavily returned no text")
    return text


def normalise(text: str) -> str:
    """Ignore differences of typing, never differences of words or digits."""
    text = unicodedata.normalize("NFKC", text).translate(_CHARACTERS)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)    # markdown links
    text = re.sub(r"[*`]|(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])", "", text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)           # 1,000 is 1000
    return " ".join(text.split()).casefold()


def contains(page: str, quote: str) -> bool:
    """Whole words only: "500" is not found inside "1500", "1.500" or "500%"."""
    start = r"(?<![\w\-])(?<!\d\.)" if quote[:1].isalnum() else ""
    end = r"(?![\w\-%]|\.\d)" if quote[-1:].isalnum() else ""
    return re.search(start + re.escape(quote) + end, page) is not None


def closest(page: str, quote: str) -> str | None:
    """The passage most like the quote, to help a person see what differs."""
    words, wanted = page.split(), quote.split()
    size = len(wanted)
    vocabulary = set(wanted)
    starts = range(max(1, len(words) - size + 1))
    likely = sorted(starts, key=lambda i: -len(vocabulary & set(words[i:i + size])))[:50]
    scored = [(SequenceMatcher(None, words[i:i + size], wanted).ratio(), -i) for i in likely]
    score, start = max(scored, default=(0.0, 0))
    return " ".join(words[-start:-start + size]) if score >= 0.5 else None


def check_source(url: str, quote: str, page: str | None, problem: str = "") -> dict[str, Any]:
    """A receipt for "this page says these words"."""
    receipt: dict[str, Any] = {
        "verdict": "cannot_tell", "claim": {"type": "page_says", "url": url, "quote": quote},
        "observation": "", "closest_text": None,
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    wanted = normalise(quote).strip(' ."')
    if len(wanted.split()) < MIN_QUOTE_WORDS:
        receipt["observation"] = (
            f"The quote is under {MIN_QUOTE_WORDS} words, too short to mean anything if found.")
    elif "..." in wanted:
        receipt["observation"] = "The quote has a gap (...). Give one unbroken passage."
    elif page is None:
        receipt["observation"] = problem or "The page could not be read."
    elif len(page.split()) < MIN_PAGE_WORDS:
        receipt["observation"] = "Too little text was extracted from the page to judge."
    elif contains(normalise(page), wanted):
        receipt["verdict"] = "verified"
        receipt["observation"] = "These words are in the text Tavily extracted from the page."
    else:
        receipt["verdict"] = "contradicted"
        receipt["observation"] = (
            "These words were not found in the text Tavily extracted from the page.")
        receipt["closest_text"] = closest(normalise(page), wanted)
    return receipt


def valid_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.netloc) and not parts.username


def receipt_for(url: str, quote: str, key: str,
                fetch: Callable[[str, str], str]) -> dict[str, Any]:
    """Fetch the page and check the quote. A failed fetch is cannot_tell."""
    try:
        return check_source(url, quote, fetch(url, key))
    except SourceError as exc:
        return check_source(url, quote, None, str(exc))


def run_source(
    url: str, quote: str, save: Path | None = None,
    out: Callable[[str], object] = print,
    fetch: Callable[[str, str], str] = extract,
    env: Mapping[str, str] | None = None,
) -> int:
    if not valid_url(url):
        out("--url must be a plain http or https address")
        return 2
    try:
        key = load_tavily_key(env)
    except ConfigError as exc:
        out(f"Could not start: {exc}")
        return 2
    receipt = receipt_for(url, quote, key, fetch)
    text = json.dumps(receipt, indent=2)
    out(text)
    if save is not None:
        save.parent.mkdir(parents=True, exist_ok=True)
        save.write_text(text + "\n", encoding="utf-8")
    return 0

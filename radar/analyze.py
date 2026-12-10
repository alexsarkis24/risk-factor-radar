"""Ask the LLM to judge each changed risk, then check its answer.

The LLM only sees what changed (added/removed sentences), never the full
filing. It must return JSON with a severity score and a quote. We then check
that the quote really appears in the filing, so every claim can be traced
back to the source text.
"""

import hashlib
import json
import re

from radar import llm
from radar.edgar import CACHE_DIR

SYSTEM_PROMPT = """You are a senior credit and equity analyst reviewing changes in a
company's 10-K Risk Factors section versus the prior year.

You will get one risk factor and the sentences that were added or removed.
Reply with a JSON object with exactly these keys:

"summary": one plain-English sentence saying what changed (max 30 words).
"severity": integer 1-5, how much an investor should care about this change:
    1 = wording or housekeeping change, no new information
    2 = minor update to a known risk
    3 = meaningful update (new detail, new numbers, new region or product)
    4 = significant new exposure or a clear escalation of an existing risk
    5 = major new threat to revenue, liquidity or the business model
"direction": "higher" if the company now signals more risk, "lower" if less, "neutral" otherwise.
"why_it_matters": one or two sentences on why an investor should care.
"evidence_quote": ONE sentence copied word for word from the ADDED text (or from the
    REMOVED text if nothing was added). Do not paraphrase or shorten it.

Removed risks usually mean the risk went away (e.g. a deal closed), which can be
"lower" risk. Base your answer only on the text given. Do not invent facts."""

MAX_CHARS = 6000  # cap the text we send per risk to keep cost predictable


def build_prompt(company, change):
    added = "\n".join(f"+ {s}" for s in change["added"]) or "(none)"
    removed = "\n".join(f"- {s}" for s in change["removed"]) or "(none)"
    return (
        f"Company: {company}\n"
        f"Change type: {change['status'].upper()} risk factor\n"
        f"Category: {change['category']}\n"
        f"Risk heading: {change['heading']}\n\n"
        f"ADDED TEXT:\n{added[:MAX_CHARS]}\n\n"
        f"REMOVED TEXT:\n{removed[:MAX_CHARS]}"
    )


def normalize(text):
    """Lowercase, unify curly quotes and collapse spaces so quote matching is fair."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_is_verified(quote, change):
    """True if the quote appears word for word in the text that CHANGED.

    The evidence must come from the added sentences (or the removed ones when
    nothing was added). A sentence that was there both years cannot be
    evidence of a change, even though it is in the filing.
    """
    # Drop the "+ " / "- " diff markers the model sometimes copies from the prompt.
    quote = normalize(quote).lstrip("+- ").strip('"').rstrip(".")
    if len(quote) < 20:
        return False
    changed_text = " ".join(change["added"] or change["removed"])
    return quote in normalize(changed_text)


def parse_reply(reply):
    """Turn the model's text reply into a clean dict, or raise ValueError."""
    match = re.search(r"\{.*\}", reply, re.DOTALL)  # tolerate text around the JSON
    if not match:
        raise ValueError("LLM reply contained no JSON object")
    data = json.loads(match.group(0))

    severity = int(data["severity"])
    direction = str(data.get("direction", "neutral")).lower()
    return {
        "summary": str(data["summary"]).strip(),
        "severity": min(max(severity, 1), 5),  # clamp to 1-5
        "direction": direction if direction in ("higher", "lower", "neutral") else "neutral",
        "why_it_matters": str(data.get("why_it_matters", "")).strip(),
        "evidence_quote": str(data.get("evidence_quote", "")).strip(),
    }


def _cache_path(prompt):
    key = hashlib.sha256((llm.provider_name() + llm.model_name() + SYSTEM_PROMPT + prompt).encode())
    return CACHE_DIR / "llm" / (key.hexdigest()[:24] + ".json")


def analyze_change(company, change):
    """Return the LLM's judgment for one change, with a quote check.

    Results are cached on disk by prompt, so re-running a ticker is free.
    If the reply cannot be parsed it returns a record with an "error" message.
    API problems (bad key, no credit, outage) raise llm.LLMError so the caller
    can stop instead of failing the same way for every risk.
    """
    prompt = build_prompt(company, change)
    path = _cache_path(prompt)
    if path.exists():
        result = json.loads(path.read_text())
    else:
        reply = llm.ask(SYSTEM_PROMPT, prompt)  # may raise llm.LLMError
        try:
            result = parse_reply(reply)
        except (ValueError, KeyError, TypeError) as error:
            return {"error": f"Could not parse the LLM reply ({error})."}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result))

    # The check runs every time (not cached), so improving it needs no new LLM calls.
    result["quote_verified"] = quote_is_verified(result["evidence_quote"], change)
    return result

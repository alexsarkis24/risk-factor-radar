"""Pull "Item 1A. Risk Factors" out of a 10-K and split it into individual risks.

How a 10-K is laid out (for almost every filer):
  * "Item 1A" appears twice: once in the table of contents, once as the real
    section heading. The real one is followed by the longest stretch of text
    before the next item, so we pick that one.
  * Each individual risk starts with a heading written in bold and/or
    italics (a full sentence such as "We depend on a limited number of
    suppliers..."). Usually the heading is its own paragraph; some filers
    (Chevron, Ford, Microsoft) put it in bold at the start of the first body
    paragraph instead. We handle both.
  * Short bold lines like "Risks Related to Our Industry" group the risks
    into categories.
"""

import re

from bs4 import BeautifulSoup

ITEM_1A = re.compile(r"^item\s*1a\b", re.IGNORECASE)
NEXT_ITEM = re.compile(r"^item\s*(1b|1c|2)\b", re.IGNORECASE)

# Page furniture that shows up in the middle of the text on every page.
PAGE_JUNK = re.compile(
    r"^(\d{1,3}|table of contents|t able of contents|page \d+|part i{1,3}|"
    r"item 1a\.? risk factors \(continued\)|\d{1,3}\s*\|.*|.*\|\s*\d{1,3})$",
    re.IGNORECASE,
)

# Italic intro sentences that look like headings but are boilerplate.
BOILERPLATE = re.compile(
    r"^(the following|you should|set forth below|the above summary|"
    r"the risks (described|discussed)|investing in|an investment in)",
    re.IGNORECASE,
)


class ExtractionError(Exception):
    """Raised when we cannot find the Risk Factors section."""


def clean(text):
    """Collapse whitespace (including non-breaking spaces) into single spaces."""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _is_emphasized(text_node, block):
    """True if this piece of text is bold or italic."""
    for parent in text_node.parents:
        if parent.name in ("b", "strong", "i", "em"):
            return True
        style = (parent.get("style") or "").replace(" ", "").lower()
        if "font-weight:700" in style or "font-weight:bold" in style \
                or "font-weight:600" in style or "font-style:italic" in style:
            return True
        if parent is block:
            return False
    return False


def html_to_paragraphs(html):
    """Turn filing HTML into a list of (text, is_emphasized) paragraphs."""
    soup = BeautifulSoup(html, "html.parser")
    for hidden in soup.find_all(["script", "style", "ix:header"]):
        hidden.decompose()

    paragraphs = []
    for block in soup.find_all(["p", "div"]):
        if block.find(["p", "div"]):  # only keep innermost blocks
            continue
        text = clean(block.get_text(" "))
        if not text or PAGE_JUNK.match(text):
            continue

        total = emphasized = 0
        lead = []        # the bold/italic words at the very start of the block
        in_lead = True
        for node in block.find_all(string=True):
            n = len(node.strip())
            if not n:
                continue
            total += n
            if _is_emphasized(node, block):
                emphasized += n
                if in_lead:
                    lead.append(node)
            else:
                in_lead = False
        is_emphasized = emphasized / total >= 0.9

        # Run-in heading: "<bold heading> <normal body text>" in one block.
        # Split it into a heading paragraph and a body paragraph.
        lead_text = clean(" ".join(lead))
        if not is_emphasized and len(lead_text.split()) >= 8 and text.startswith(lead_text):
            paragraphs.append((lead_text, True))
            paragraphs.append((text[len(lead_text):].strip(), False))
            continue

        # A paragraph starting in lowercase is the rest of a sentence that was
        # cut by a page break, so glue it back onto the previous paragraph.
        if paragraphs and text[0].islower() and paragraphs[-1][1] == is_emphasized:
            previous_text = paragraphs[-1][0]
            paragraphs[-1] = (previous_text + " " + text, is_emphasized)
        else:
            paragraphs.append((text, is_emphasized))
    return paragraphs


def find_risk_section(paragraphs):
    """Return the paragraphs between the real 'Item 1A' heading and the next item."""
    best = []
    for i, (text, _) in enumerate(paragraphs):
        if not ITEM_1A.match(text):
            continue
        for j in range(i + 1, len(paragraphs)):
            if NEXT_ITEM.match(paragraphs[j][0]):
                if j - i > len(best):
                    best = paragraphs[i + 1:j]
                break
    if len(best) < 5:
        raise ExtractionError("Could not find the Item 1A Risk Factors section.")
    return best


def is_category_label(text):
    """Tell a category label ("Risks Related to Our Industry", "Legal") apart
    from a risk heading ("We depend on a small number of suppliers.").

    Category labels start with "Risks ..." or are short phrases that are not
    full sentences. Risk headings are longer and usually end with a period.
    """
    is_sentence = text.rstrip("”’\"' ").endswith((".", "?", "!"))
    short = len(text.split()) < 8
    return text.lower().startswith("risks ") or (short and not is_sentence)


def split_into_risks(section):
    """Group the section's paragraphs into a list of risks.

    Each risk is a dict: {"category", "heading", "body"}.
    Text before the first risk heading (intro, summary bullets) is skipped.
    """
    risks = []
    category = "General"
    for text, emphasized in section:
        if emphasized and is_category_label(text):
            category = text.rstrip(":")
        elif emphasized and not BOILERPLATE.match(text):
            risks.append({"category": category, "heading": text, "body": ""})
        elif risks:
            risks[-1]["body"] = (risks[-1]["body"] + " " + text).strip()

    # Merge headings that are split across two paragraphs (a heading with no body
    # directly followed by another heading).
    merged = []
    for risk in risks:
        if merged and not merged[-1]["body"] and merged[-1]["category"] == risk["category"]:
            merged[-1]["heading"] += " " + risk["heading"]
            merged[-1]["body"] = risk["body"]
        else:
            merged.append(risk)
    return merged


def extract_risks(html):
    """Full pipeline: filing HTML in, list of risk dicts out."""
    risks = split_into_risks(find_risk_section(html_to_paragraphs(html)))
    if len(risks) < 3:
        raise ExtractionError(
            "Found the Risk Factors section but could not split it into individual "
            "risks (this filer may not use bold/italic headings)."
        )
    return risks

"""Compare last year's risks with this year's. No LLM here: plain Python.

Steps:
  1. Score every (old risk, new risk) pair two ways: how similar the
     headings are, and how many words the full texts share.
  2. Pair them up greedily, best score first. A pair needs a minimum score
     on at least one of the two measures.
  3. Label each risk:
       new        - in this year's filing, no match last year
       removed    - in last year's filing, no match this year
       modified   - matched, but the wording changed meaningfully
       unchanged  - matched, (almost) identical
  4. For modified risks, list the sentences that were added and removed,
     so the LLM only has to read what actually changed.
"""

import re
from difflib import SequenceMatcher

HEADING_THRESHOLD = 0.6     # heading similarity that makes two risks "the same risk"
OVERLAP_THRESHOLD = 0.45    # ...or full-text word overlap that does
UNCHANGED_THRESHOLD = 0.97  # text similarity above this counts as unchanged


def words(text):
    return re.findall(r"[a-z0-9']+", text.lower())


def word_overlap(a, b):
    """Jaccard similarity: shared words / all distinct words (0 to 1)."""
    set_a, set_b = set(words(a)), set(words(b))
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def text_similarity(a, b):
    """How similar two texts are in order and wording (0 to 1)."""
    return SequenceMatcher(None, words(a), words(b), autojunk=False).ratio()


def split_sentences(text):
    """Rough sentence splitter: break after . ? or ! followed by a space and a capital."""
    parts = re.split(r"(?<=[.?!])\s+(?=[A-Z“\"(])", text)
    return [p.strip() for p in parts if len(p.strip()) > 20]


def full_text(risk):
    return risk["heading"] + " " + risk["body"]


def match_risks(old_risks, new_risks):
    """Return a list of (old_index, new_index) pairs for risks that match."""
    scored = []
    for i, old in enumerate(old_risks):
        for j, new in enumerate(new_risks):
            heading_score = text_similarity(old["heading"], new["heading"])
            overlap_score = word_overlap(full_text(old), full_text(new))
            if heading_score >= HEADING_THRESHOLD or overlap_score >= OVERLAP_THRESHOLD:
                scored.append((max(heading_score, overlap_score), i, j))

    scored.sort(reverse=True)  # best matches first
    pairs, used_old, used_new = [], set(), set()
    for score, i, j in scored:
        if i not in used_old and j not in used_new:
            pairs.append((i, j))
            used_old.add(i)
            used_new.add(j)
    return pairs


def compare(old_risks, new_risks):
    """Return one record per risk, each labelled new/removed/modified/unchanged."""
    pairs = match_risks(old_risks, new_risks)
    matched_old = {i for i, _ in pairs}
    matched_new = {j for _, j in pairs}
    changes = []

    for i, j in pairs:
        old, new = old_risks[i], new_risks[j]
        similarity = text_similarity(full_text(old), full_text(new))
        old_sentences = split_sentences(full_text(old))
        new_sentences = split_sentences(full_text(new))
        changes.append({
            "status": "unchanged" if similarity >= UNCHANGED_THRESHOLD else "modified",
            "category": new["category"],
            "heading": new["heading"],
            "old_heading": old["heading"],
            "similarity": round(similarity, 3),
            "added": [s for s in new_sentences if s not in old_sentences],
            "removed": [s for s in old_sentences if s not in new_sentences],
            "old_text": full_text(old),
            "new_text": full_text(new),
        })

    for j, new in enumerate(new_risks):
        if j not in matched_new:
            changes.append({
                "status": "new", "category": new["category"], "heading": new["heading"],
                "old_heading": "", "similarity": 0.0,
                "added": split_sentences(full_text(new)), "removed": [],
                "old_text": "", "new_text": full_text(new),
            })

    for i, old in enumerate(old_risks):
        if i not in matched_old:
            changes.append({
                "status": "removed", "category": old["category"], "heading": old["heading"],
                "old_heading": old["heading"], "similarity": 0.0,
                "added": [], "removed": split_sentences(full_text(old)),
                "old_text": full_text(old), "new_text": "",
            })
    return changes

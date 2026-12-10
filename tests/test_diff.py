"""Tests for radar/diff.py (no network, no LLM)."""

from radar.diff import compare, split_sentences, word_overlap


def risk(heading, body, category="General"):
    return {"category": category, "heading": heading, "body": body}


OLD = [
    risk("We depend on a few suppliers.", "A supplier failure would delay shipments. This would hurt revenue."),
    risk("Our pending acquisition may not close.", "Regulators may block the deal."),
    risk("Interest rates could rise.", "Higher rates raise our borrowing costs."),
]
NEW = [
    risk("We depend on a few suppliers.", "A supplier failure would delay shipments. This would hurt revenue."),
    risk("Interest rates could rise.", "Higher rates raise our borrowing costs. Our new debt is floating rate."),
    risk("New export controls could block sales to China.", "The government restricted chip exports."),
]


def by_status(changes, status):
    return [c for c in changes if c["status"] == status]


def test_labels_each_kind_of_change():
    changes = compare(OLD, NEW)
    assert [c["heading"] for c in by_status(changes, "unchanged")] == ["We depend on a few suppliers."]
    assert [c["heading"] for c in by_status(changes, "modified")] == ["Interest rates could rise."]
    assert [c["heading"] for c in by_status(changes, "new")] == ["New export controls could block sales to China."]
    assert [c["heading"] for c in by_status(changes, "removed")] == ["Our pending acquisition may not close."]


def test_modified_risk_lists_only_the_added_sentence():
    modified = by_status(compare(OLD, NEW), "modified")[0]
    assert modified["added"] == ["Our new debt is floating rate."]
    assert modified["removed"] == []


def test_identical_inputs_produce_no_changes():
    changes = compare(OLD, OLD)
    assert all(c["status"] == "unchanged" for c in changes)


def test_word_overlap_bounds():
    assert word_overlap("a b c", "a b c") == 1.0
    assert word_overlap("a b c", "x y z") == 0.0
    assert word_overlap("", "a") == 0.0


def test_split_sentences():
    text = "Rates rose sharply last year. Our costs went up as well. Ok."
    assert split_sentences(text) == ["Rates rose sharply last year.", "Our costs went up as well."]

"""Tests for the LLM-output checks in radar/analyze.py (no API calls)."""

import pytest

from radar.analyze import parse_reply, quote_is_verified

CHANGE = {
    "new_text": "Our chips are complex to make. We now rely on a single foundry in Taiwan "
                "for all advanced chips. Costs may rise.",
    "old_text": "Our chips are complex to make. We rely on several foundries for our chips.",
    "added": ["We now rely on a single foundry in Taiwan for all advanced chips."],
    "removed": ["We rely on several foundries for our chips."],
}


def test_parse_reply_cleans_and_clamps():
    reply = 'Sure, here it is: {"summary": " Added Taiwan reliance. ", "severity": 9, ' \
            '"direction": "UP", "why_it_matters": "Concentration.", "evidence_quote": "x"}'
    parsed = parse_reply(reply)
    assert parsed["summary"] == "Added Taiwan reliance."
    assert parsed["severity"] == 5          # clamped from 9
    assert parsed["direction"] == "neutral"  # unknown value replaced


def test_parse_reply_rejects_non_json():
    with pytest.raises(ValueError):
        parse_reply("I cannot help with that.")


def test_exact_quote_is_verified_even_with_curly_quotes_and_spacing():
    quote = "We now rely on a single   foundry in Taiwan for all advanced chips."
    assert quote_is_verified(quote, CHANGE)


def test_paraphrased_quote_is_not_verified():
    assert not quote_is_verified("We depend on one Taiwanese foundry for every chip.", CHANGE)


def test_too_short_quote_is_not_verified():
    assert not quote_is_verified("Costs may rise", CHANGE)


def test_diff_marker_copied_from_prompt_is_ignored():
    assert quote_is_verified("+ We now rely on a single foundry in Taiwan for all advanced chips.",
                             CHANGE)


def test_unchanged_sentence_is_not_evidence_of_a_change():
    # This sentence is in the filing, but it was there both years.
    assert not quote_is_verified("Our chips are complex to make.", CHANGE)


def test_removed_risk_is_checked_against_removed_text():
    removed_risk = {"added": [], "removed": ["Our pending acquisition of Acme may not close."]}
    assert quote_is_verified("Our pending acquisition of Acme may not close.", removed_risk)

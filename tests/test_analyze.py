"""Tests for the LLM-output checks in radar/analyze.py (no API calls)."""

import pytest

from radar.analyze import parse_reply, quote_is_verified

CHANGE = {
    "new_text": "We now rely on a single foundry in Taiwan for all advanced chips. Costs may rise.",
    "old_text": "We rely on several foundries for our chips.",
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
    assert quote_is_verified("- We rely on several foundries for our chips.", CHANGE)

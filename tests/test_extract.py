"""Tests for radar/extract.py using a tiny hand-written filing (no network)."""

import pytest

from radar.extract import ExtractionError, extract_risks, is_category_label

BOLD = 'style="font-weight:700"'

FAKE_10K = f"""
<html><body>
  <div>Table of Contents</div>
  <div>Item 1A. Risk Factors</div>
  <div>Item 1B. Unresolved Staff Comments</div>
  <div>Item 2. Properties</div>

  <div><span {BOLD}>Item 1A. Risk Factors</span></div>
  <div><span style="font-style:italic">The following risk factors should be read carefully.</span></div>
  <div><span {BOLD}>Risks Related to Our Business</span></div>
  <div><span {BOLD}>We depend on a small number of suppliers for key components.</span></div>
  <div>If a supplier fails, we may not be able to make our products on</div>
  <div>12</div>
  <div>time, which would hurt revenue.</div>
  <div><span {BOLD}>Competition could reduce our market share and margins.</span></div>
  <div>Our competitors are larger than us.</div>
  <div><span {BOLD}>Legal</span></div>
  <div><span {BOLD}>We face litigation that could be costly and distracting.</span></div>
  <div>Lawsuits are expensive.</div>

  <div><span {BOLD}>Item 1B. Unresolved Staff Comments</span></div>
  <div>None.</div>
</body></html>
"""


def test_finds_real_section_not_table_of_contents():
    risks = extract_risks(FAKE_10K)
    assert len(risks) == 3


def test_headings_categories_and_bodies():
    first, second, third = extract_risks(FAKE_10K)
    assert first["heading"].startswith("We depend on a small number of suppliers")
    assert first["category"] == "Risks Related to Our Business"
    assert third["category"] == "Legal"
    assert "Lawsuits are expensive." in third["body"]


def test_page_break_is_rejoined_and_page_number_dropped():
    first = extract_risks(FAKE_10K)[0]
    assert "make our products on time, which would hurt revenue." in first["body"]
    assert "12" not in first["body"]


def test_boilerplate_intro_is_not_a_risk():
    headings = [r["heading"] for r in extract_risks(FAKE_10K)]
    assert not any(h.startswith("The following") for h in headings)


def test_category_label_rule():
    assert is_category_label("Risks Related to Regulatory, Legal, Our Stock, and Other Matters")
    assert is_category_label("Macroeconomic and Industry Risks")
    assert not is_category_label("Climate change may have a long-term impact on our business.")
    assert not is_category_label("We operate in a highly competitive and evolving environment")


def test_missing_section_raises_clear_error():
    with pytest.raises(ExtractionError):
        extract_risks("<html><body><div>No risk factors here.</div></body></html>")


RUN_IN_10K = f"""
<html><body>
  <div><span {BOLD}>Item 1A. Risk Factors</span></div>
  <div><span {BOLD}>Our business depends on the price of oil and natural gas</span>
       <span>Prices are volatile and outside our control.</span></div>
  <div>Low prices reduce our cash flow.</div>
  <div><span {BOLD}>Our operations could be disrupted by events beyond our control</span>
       <span>Storms and accidents can stop production.</span></div>
  <div><span {BOLD}>Cyberattacks could disrupt our digital systems and harm our business</span>
       <span>Attacks are increasing.</span></div>
  <div>Filler paragraph one.</div>
  <div>Filler paragraph two.</div>
  <div><span {BOLD}>Item 1B. Unresolved Staff Comments</span></div>
</body></html>
"""


def test_run_in_headings_are_split_from_their_body():
    risks = extract_risks(RUN_IN_10K)
    assert len(risks) == 3
    assert risks[0]["heading"] == "Our business depends on the price of oil and natural gas"
    assert risks[0]["body"].startswith("Prices are volatile")
    assert "Low prices reduce our cash flow." in risks[0]["body"]

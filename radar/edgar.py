"""Fetch 10-K filings from SEC EDGAR, with a simple on-disk cache.

EDGAR is free and needs no API key, but the SEC asks every automated
request to send a User-Agent with a name and contact email, and to stay
under 10 requests per second.
"""

import json
import os
import time
from pathlib import Path

import requests

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"


class EdgarError(Exception):
    """Raised when we cannot get what we need from EDGAR."""


def _headers():
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent:
        user_agent = "RiskFactorRadar research-tool contact@example.com"
    return {"User-Agent": user_agent}


def _get(url):
    """GET a URL from the SEC and return the response text."""
    try:
        response = requests.get(url, headers=_headers(), timeout=30)
    except requests.RequestException as error:
        raise EdgarError(f"Could not reach the SEC ({error}).") from error
    if response.status_code != 200:
        raise EdgarError(f"SEC returned HTTP {response.status_code} for {url}")
    time.sleep(0.2)  # be polite: well under the SEC's 10 requests/second limit
    return response.text


def _cached_get(url, cache_name):
    """Return the text at `url`, downloading it only if it is not cached yet."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / cache_name
    if path.exists():
        return path.read_text(encoding="utf-8")
    text = _get(url)
    path.write_text(text, encoding="utf-8")
    return text


def lookup_company(ticker):
    """Turn a ticker like 'NVDA' into (cik, company_name)."""
    ticker = ticker.strip().upper()
    data = json.loads(_cached_get(TICKERS_URL, "company_tickers.json"))
    for company in data.values():
        if company["ticker"] == ticker:
            return company["cik_str"], company["title"]
    raise EdgarError(f"Ticker '{ticker}' was not found in the SEC's ticker list.")


def list_10k_filings(cik):
    """Return the company's 10-K filings, newest first.

    Each filing is a dict with the filing date, the fiscal period it covers
    and the URL of the main HTML document.
    """
    # The filing list changes over time, so we always download it fresh.
    data = json.loads(_get(SUBMISSIONS_URL.format(cik=cik)))
    recent = data["filings"]["recent"]
    filings = _find_10ks(recent, cik)

    # Foreign companies (e.g. TSMC, Alibaba) file a 20-F or 40-F instead.
    if not filings and any(form in ("20-F", "40-F") for form in recent["form"]):
        raise EdgarError(
            f"{data['name']} is a foreign issuer that files a 20-F/40-F annual report, "
            "not a 10-K. Only 10-K filers are supported for now."
        )

    # Very active filers (e.g. big banks) only have ~1,000 filings in the
    # "recent" block; older ones live in extra pages listed under "files".
    for page in data["filings"].get("files", []):
        if len(filings) >= 2:
            break
        older = json.loads(_get("https://data.sec.gov/submissions/" + page["name"]))
        filings += _find_10ks(older, cik)
    return filings


def _find_10ks(block, cik):
    """Pick out the 10-K rows from one block of EDGAR's filing table."""
    filings = []
    for i, form in enumerate(block["form"]):
        if form != "10-K":  # skip amendments (10-K/A) and other forms
            continue
        accession = block["accessionNumber"][i]
        document = block["primaryDocument"][i]
        filings.append({
            "accession": accession,
            "filing_date": block["filingDate"][i],
            "period": block["reportDate"][i],
            "url": ARCHIVE_URL.format(
                cik=cik, accession=accession.replace("-", ""), document=document
            ),
        })
    return filings


def download_filing(filing):
    """Return the HTML of a filing (cached after the first download)."""
    return _cached_get(filing["url"], filing["accession"] + ".htm")


def get_last_two_10ks(ticker):
    """Convenience function: company name plus the two most recent 10-Ks."""
    cik, name = lookup_company(ticker)
    filings = list_10k_filings(cik)
    if len(filings) < 2:
        raise EdgarError(f"{ticker} has fewer than two 10-K filings on EDGAR.")
    new, old = filings[0], filings[1]
    new["html"] = download_filing(new)
    old["html"] = download_filing(old)
    return name, new, old

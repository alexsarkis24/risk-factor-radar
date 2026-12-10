# Risk Factor Radar

[![tests](https://github.com/alexsarkis24/risk-factor-radar/actions/workflows/tests.yml/badge.svg)](https://github.com/alexsarkis24/risk-factor-radar/actions/workflows/tests.yml)

**What changed in a company's 10-K risk factors this year, ranked by how much it matters, with a cited source for every claim.**

![Risk Factor Radar screenshot](docs/screenshot.png)

## The problem

Every US public company publishes a 10-K each year with an "Item 1A. Risk Factors" section. It is long (Tesla's runs to 40 separate risks, JPMorgan's to over 40 pages) and most of it is copied from the year before. The useful information is in what changed: a new risk that appeared, an existing one that got worse, or one that quietly disappeared because a deal closed or a lawsuit settled.

Analysts usually find these changes by putting two PDFs side by side or running a generic redline that flags every reworded sentence. Both are slow, and neither tells you which changes matter.

## What it does

Type a ticker. The app:

1. Downloads the company's two most recent 10-K filings from SEC EDGAR.
2. Pulls out the Risk Factors section and splits it into individual risks.
3. Matches each risk to last year's version and labels it **new**, **removed**, **modified** or **unchanged**.
4. Sends only the changed text to an LLM, which returns a one-line summary, a severity score from 1 to 5, the direction of the risk (higher, lower or neutral) and a supporting quote.
5. Checks that each quote appears word for word in the text that changed. Quotes that don't match are flagged, so you know which judgments to double-check.
6. Shows a ranked table, a redline of the old and new text for any risk, and a downloadable Markdown memo.

![Detail view with verified quote and redline](docs/detail.png)

Examples from the latest filings (as of December 2026):

- **Boeing** removed its "pending acquisition of Spirit AeroSystems" risk after the deal closed.
- **Tesla** added new risks about its Optimus humanoid robots and its 2025 CEO Performance Award, and dropped a risk about ESG scrutiny.
- **NVIDIA** added a new risk, "Commercial arrangements expose us to counterparty risks", and expanded its investment risk with: "There is no assurance that we will enter into an investment and partnership agreement with OpenAI or that a transaction will be completed."
- **Boeing** added detail on $8.4 billion of losses on the 777X program and on two major strikes in 2024 and 2025.
- **Apple** and **MercadoLibre** each added a new, stand-alone risk factor on artificial intelligence.
- **Chevron** added a new risk on its liability as general partner of Hess Midstream, and dropped specific net-zero targets in favour of broader language about its climate ambitions.

## Which companies it works for

I tested 34 large companies (the original six plus 28 more across tech, consumer, energy, healthcare, banks and industrials):

- **28 worked**, including Microsoft, Amazon, Alphabet, Meta, Coca-Cola, Walmart, Chevron, Ford, J&J, Goldman Sachs, Bank of America, Visa, Netflix, Uber and Shopify.
- **2 are foreign issuers** (TSMC, Alibaba). They file a 20-F instead of a 10-K, and the app says so.
- **4 could not be read.** Pfizer labels its risks with short capitalised titles rather than sentences. Morgan Stanley and GE use a non-standard 10-K layout without the usual "Item 1A" heading. Exxon's current EDGAR record lists no 10-K filings. The app shows a clear error for each.

The app also warns when a filing yields fewer than 10 risks, so a formatting problem can't pass silently as a thin result.

## How to run it

You need Python 3.10+ and a Mistral API key (the free "Experiment" plan at [console.mistral.ai](https://console.mistral.ai) is enough).

```bash
git clone https://github.com/alexsarkis24/risk-factor-radar.git
cd risk-factor-radar
pip install -r requirements.txt
cp .env.example .env        # then add your MISTRAL_API_KEY and SEC_USER_AGENT
streamlit run app.py
```

Run the tests (no network or API key needed):

```bash
pytest
```

To use Claude instead of Mistral, set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `.env`.

## Architecture

```
ticker
  │
  ▼
edgar.py    ticker → CIK → last two 10-K filings (cached in data/cache/)
  │
  ▼
extract.py  HTML → "Item 1A" section → list of {category, heading, body}
  │
  ▼
diff.py     match old vs new risks → new / removed / modified / unchanged
  │         + the exact sentences added and removed            (no LLM)
  ▼
analyze.py  changed risks only → LLM → JSON {summary, severity, direction,
  │         why_it_matters, evidence_quote} → quote check against the filing
  ▼
report.py   rank by severity, build the memo
  │
  ▼
app.py      Streamlit UI
```

| File | Lines | What it does |
|---|---|---|
| `radar/edgar.py` | ~130 | Calls the SEC's free JSON APIs and caches downloads |
| `radar/extract.py` | ~170 | Finds Item 1A and splits it into risks using bold/italic headings |
| `radar/diff.py` | ~110 | Matches risks year over year and lists sentence-level changes |
| `radar/llm.py` | ~90 | Plain HTTP calls to Mistral or Claude, with retries |
| `radar/analyze.py` | ~110 | Prompt, JSON parsing, quote verification, result cache |
| `radar/report.py` | ~110 | Runs the pipeline end to end and writes the memo |
| `app.py` | ~200 | The Streamlit interface |

## Design choices

- **The LLM only judges; Python does the diffing.** Finding what changed is a deterministic text problem, so it is done with Python's built-in `difflib` and word overlap. It is free, fast, testable and gives the same answer every time. The LLM is used only for the part that needs judgment: does this change matter, and why?
- **Send less text.** The model sees only the sentences that were added or removed, not the full 60-page filing. A typical company needs 8 to 25 short calls and roughly 10,000 to 30,000 input tokens (JPMorgan, which rewrote almost everything, is about 70,000). On Mistral Small that is around one cent or less per company at list prices when this was written; check current pricing.
- **Every claim points at its source.** The model must quote a sentence, and the code checks that the quote appears word for word in the text that changed (the added sentences, or the removed ones for a dropped risk). A sentence that was in both years' filings doesn't count as evidence of a change. This is a cheap guard against hallucination, and it lets a reader verify any judgment in one click. Across nine companies, 179 of 181 quotes passed. Both failures were real catches: the model stitched two NVIDIA sentences into one and reworded a Ford sentence, and the app flags both.
- **Graceful failure.** If the LLM call fails (bad key, no credit, outage) the app stops calling it and still shows the full diff, with a warning.
- **No SDKs or frameworks.** LLM calls are plain `requests.post` calls, so the full request is visible in about 40 lines. Dependencies are `requests`, `beautifulsoup4`, `python-dotenv`, `streamlit`, `pandas` (for table colouring) and `pytest`.
- **Caching.** Filings and LLM answers are cached on disk, so re-running a ticker is instant and costs nothing. That also makes demos reliable.
- **Mistral by default.** Mistral Small is cheap, supports a JSON output mode, and is fast enough for interactive use. Claude is a one-line switch.

## Limitations

- **Heading detection relies on formatting.** Risk headings are found from bold or italic text, either as their own paragraph or at the start of a body paragraph (Chevron, Ford and Microsoft do the latter). It worked for 28 of the 34 companies I tested; see "Which companies it works for" above.
- **Heavily rewritten risks can look like a removal plus an addition.** Matching uses heading similarity and word overlap. When a company rewrites both the heading and the body of a risk (JPMorgan did this for several risks in its latest 10-K), the tool may label it "removed" and "new" instead of "modified".
- **Severity is an LLM judgment, not a fact.** Temperature is set to 0 and the rubric is written into the prompt, but two models can still disagree. The quote check verifies the evidence, not the conclusion. The model also leans toward calling changes "higher" risk, because companies mostly add text to this section; a removed or softened risk is rarer and gets less attention.
- **10-K only.** It does not read 10-Qs (which only list changes to risk factors), 20-Fs from foreign issuers, or 8-Ks.
- **No evaluation set yet.** I checked the output by hand for six companies. A proper evaluation would compare the tool's labels with an analyst's labels across many filings.

## Next steps

- Build a small labelled evaluation set (20 to 30 filings) and measure match accuracy and how often the model's severity agrees with a human's.
- Support 20-F filings so it covers foreign issuers such as Latin American banks and sovereign-linked corporates.
- Watchlist mode: check a list of tickers each day and send an alert when a new 10-K lands with a severity 4 or 5 change.
- Use embeddings to match heavily rewritten risks better.
- Handle the remaining layouts: a plain "Risk Factors" heading without "Item 1A" (Morgan Stanley, GE) and short title-style risk labels (Pfizer).
- Compare a company's new risks against its peers' ("NVIDIA added counterparty risk; did AMD?").

## Data and usage notes

Data comes from [SEC EDGAR](https://www.sec.gov/edgar), which is free and public. The SEC asks automated tools to send a User-Agent with a contact email and to stay under 10 requests per second; set `SEC_USER_AGENT` in `.env`. This is a research tool, not investment advice.

# Gratuity valuation agent

Checks member data, values an Indian gratuity plan, drafts Ind AS 19 and AS 15 tables, explains the result
in plain English, and waits for an actuary to sign. All data here is synthetic.

## Web app

A web page for both countries that needs no Claude account, no installation and no server:
**https://cardemperor.github.io/gratuity-valuation-agent/** (works once GitHub Pages is turned on for this repository).
It runs the same Python engines inside the visitor's browser. See [the web app notes](docs/WEB_APP.md).

To run it on your own computer, start this in the project folder and open http://localhost:8123:

```powershell
python -m http.server 8123 --bind 127.0.0.1
```

## Law and rate checker

Every Monday, GitHub reads official Indian and US sources and opens an issue when a law, rule or rate has changed. It drafts
corrections for a person to approve and never changes the live site. See [what it covers and what it can miss](docs/LAW_WATCH.md).

## Run it

```powershell
python run_agent.py all
```

This runs the checks, the valuation and the report. To have Claude run it and answer questions, open Claude Code
in this folder and ask for the `gratuity-valuation` agent. No API key is needed for the Python commands.

| Command | What it does |
|---|---|
| `generate` | Remakes the synthetic data (same data every time) |
| `check` | Lists data problems. Blocking ones stop the valuation |
| `value` | Values the obligation. Refuses while a blocking problem is open |
| `report` | Writes the Word report, workbook and explanation |
| `verify FILE` | Checks that every number in a text comes from the results |
| `status` | DRAFT, APPROVED, REJECTED, or STALE if anything signed has changed |
| `signoff` | The actuary's decision, typed at a terminal |

The US pension version (ASC 715, minimum funding, PBGC premiums) is in [us_pension](us_pension/README.md).

## Where things are

| Folder | Contents |
|---|---|
| `config/` | Every assumption and benefit rule, with its source |
| `data/synthetic/` | Two censuses, exits, fund movements, HR decisions, and the answer key of planted errors |
| `data/reference/` | IALM 2012-14 mortality rates, ages 18 to 70 |
| `gratuity/` | The engine: `data_checks`, `valuation`, `movement`, `disclosures`, `explain`, `report`, `signoff`, `synthetic` |
| `output/` | Report, workbook, explanation, findings, per-member results, `results.json` |
| `webapp/` | The web page, its chat, and `app_layer.py`, which connects the page to both engines |
| `docs/` | [Assumptions and references](docs/ASSUMPTIONS_AND_REFERENCES.md), [US version](docs/US_VERSION.md), [web app](docs/WEB_APP.md), [law and rate checker](docs/LAW_WATCH.md) |
| `law_watch/` | The law and rate checker, run weekly by `.github/workflows/law-watch.yml` |
| `references/documents/` | Copies of the laws, standards and tables used. Kept out of Git; the assumptions file links to each source |
| `tests/` | Code tests: `python -m pytest` |
| `evals/` | Agent evals. See the [India report](docs/EVAL_REPORT.md) and the [US report](us_pension/docs/EVAL_REPORT.md) |

## Using real data

1. Replace the files in `data/synthetic/`, keeping the column names. Member data is personal data: keep it off shared folders.
2. Replace every value marked `SYNTHETIC` in `config/`.
3. Run `check`. Record each decision in `data_decisions.csv` with a reason and the name of who decided.
4. Run `value` and `report`, then have a qualified actuary review and sign.

## Limits

- The sign-off records what is typed. It does not verify identity or membership, and it is not a digital signature.
- Seasonal and piece-rated workers, working journalists, forfeiture, better-than-statutory terms, transfers and
  foreign currency are not covered.
- The checks test consistency. They cannot show that a plausible record is true.

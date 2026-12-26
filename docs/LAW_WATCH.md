# Law and rate checker

It reads official sources every Monday and opens a GitHub issue when something new appears. It never changes the live site.
It uses no AI and needs no Claude account.

## What it does with each kind of change

| Found | What happens |
|---|---|
| A US setting differs from the official figure for the same period | Issue, plus a draft fix on a separate branch with the valuation rerun |
| US figures for the next valuation year | Issue with the exact settings and the effect. Not applied, because this valuation has a fixed date |
| Bond yields have moved more than 0.25 points since the valuation date | Issue with the effect. Not applied, for the same reason |
| A new law, rule or FAQ | Issue with a link. A person has to read it: formulas are never changed automatically |
| A source is down or its page has changed | Issue saying it was not checked, at most once a month per source |

Each item is raised once. Closing the issue settles it.

## Sources it reads

| India | United States |
|---|---|
| Labour Ministry, Labour Codes page: codes, rules, notifications, FAQs | PBGC premium rates |
| Reserve Bank of India: ten-year government bond yield | IRS pay and benefit limits, funding rates and spot rates |
| Institute of Actuaries of India: mortality tables | US Treasury corporate bond curve |
| | Federal Register: IRS and PBGC rules on defined benefit plans |
| | US Code sections 401, 411, 415, 417, 430, 436 and ERISA 4006 (Cornell's copy) |

## What it can miss

- **Sources checked by hand.** The Gazette of India, State rules, Ind AS 19 and AS 15, the FBIL curve, FASB, the Society of Actuaries and
  IRS mortality tables. An issue lists them once a quarter.
- **The gratuity ceiling.** No official page gives it in a form a program can read. A change should show up as a new document, not as a drafted figure.
- **Meaning.** It lists new documents by title and date. It does not judge whether they matter.
- **Late or renamed pages.** It sees a change only once the source's page shows it.

## Approving a correction

1. Open the link in the issue and read the change against the official source.
2. Create the pull request and merge it. The live site updates within a few minutes.
3. Update the notes under `sources:` in the settings file if they quote the old figure.
4. Ask the actuary to sign again: an earlier sign-off does not cover new results.

## Running it

GitHub: Actions, then "Law and rate check", then "Run workflow". GitHub stops scheduled runs after 60 days without activity in a public
repository, and emails the owner first. On your own computer:

```powershell
pip install -r requirements.txt -r law_watch/requirements.txt
python -m law_watch check
```

This writes `law_watch/report.md` and changes nothing else. After reading the new documents, move the dates in `law_watch/watch.yaml` forward.

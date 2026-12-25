# US pension valuation agent

Values one US plan that has final-average-pay pension members and cash balance members. It produces ASC 715 accounting tables,
the IRC 430 minimum contribution and PBGC premiums, explains them in plain English, and waits for an actuary to sign.
The employer, plan, members and assets are synthetic. Interest rates, mortality tables and legal limits are official.

```powershell
python run_agent.py all
```

Run it from this folder. The commands are the same as in the [gratuity version](../README.md): `generate`, `check`, `value`,
`report`, `verify FILE`, `status`, `signoff` and `all`. Or open Claude Code in the parent folder and ask for the
`us-pension-valuation` agent.

| Part | Where |
|---|---|
| Plan terms, assumptions, limits, funding and PBGC inputs | `config/plan.yaml` |
| Projection engine, discount curves, mortality | `pension/engine.py` |
| ASC 715 | `pension/accounting.py` |
| Minimum funding, benefit restrictions, PBGC premiums | `pension/funding.py` |
| Member-data checks | `pension/checks.py`, with the shared gate in `../gratuity/data_checks.py` |
| Sign-off | `../gratuity/signoff.py` (shared) |
| Official curve and mortality tables | `data/reference/` |
| Tests | `python -m pytest tests` |
| Agent evals | See the [eval report](docs/EVAL_REPORT.md) |

[Assumptions and references](docs/ASSUMPTIONS_AND_REFERENCES.md) lists every rule, rate and source, and what was not verified.

## Not covered

- Settlement and curtailment accounting. The run stops if lump sums pass the settlement threshold.
- At-risk liabilities, 417(e) lump sums, smoothed assets, waivers, PBGC 4010 reports, tax deduction limits.
- Discrimination, coverage and top-heavy tests. The two-group design would need them in real life.
- Disability benefits, small cash-outs, multiemployer plans, retiree medical, deferred tax.

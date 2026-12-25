# Assumptions and references: US plan

Measurement dates: December 31, 2024 and 2025. Funding valuation and PBGC premiums: January 1, 2026.

## Who sets the rules

| Subject | Governed by |
|---|---|
| Accounting | FASB, ASC 715 (US GAAP) |
| Minimum funding, vesting, benefit limits | Internal Revenue Code and ERISA; Treasury and IRS |
| Plan insurance and premiums | Pension Benefit Guaranty Corporation (PBGC) |
| Actuarial work | Actuarial Standards Board; Enrolled Actuaries are licensed by the Joint Board (IRS and Department of Labor) |

## Assumptions

| Assumption | Value | Basis |
|---|---|---|
| Accounting discount rate | Full spot curve; equal to 5.72% (2024) and 5.68% (2025) | Official: Treasury HQM end-of-month curve, semiannual compounding |
| Accounting mortality | Pri-2012 total dataset, amount-weighted, with Scale MP-2021 | Official SOA tables. The choice is mine |
| Funding rates | 4.75%, 5.25%, 5.74% | Official: IRS segment rates, January 2026 |
| Funding mortality | Generational table, Treas. Reg. 1.430(h)(3)-1, with the IRS adjusted MP-2021 scale | Official. Plans with more than 500 participants cannot use the static table |
| PBGC rates | 4.03%, 5.17%, 6.11% | Official: IRS December 2025 spot segment rates (standard method) |
| Pay growth | 3.5% | **Synthetic** |
| Growth in IRS limits | 2.5% | **Synthetic** |
| Turnover: under 30 / 30-39 / 40+ | 13% / 8% / 4.5% | **Synthetic** |
| Retirement | 5% a year at 55-59, rising to 25% at 62; everyone by 65 | **Synthetic** |
| Married at death or retirement | 75%; husbands two years older | **Synthetic** |
| Expected return on assets | 6.5% | **Synthetic** |
| Plan assets, contributions, opening AOCI, earlier shortfall instalments, prefunding balance | See `config/plan.yaml` | **Synthetic** |

## Plan terms (synthetic) and the limits they respect

| Term | Value | Limit |
|---|---|---|
| Pension formula | 1.25% of five-year average pay per year, up to 35 years | IRC 415(b): $290,000 a year for 2026. Cannot be reached under this formula |
| Pay counted | Up to $350,000 (2025), $360,000 (2026) | IRC 401(a)(17), IRS notices |
| Pension vesting | 5 years | IRC 411(a)(2)(A)(ii) |
| Cash balance vesting | 3 years | IRC 411(a)(13)(B) |
| Pay credits | 5%, then 6.5% from 10 years | 133 1/3% rule, IRC 411(b)(1)(B) |
| Interest credits | 4.5%, fixed | Up to 6% if fixed, Treas. Reg. 1.411(b)(5)-1(d) |

## How the figures are built

- **PBO:** pension members by projected unit credit. Cash balance members by traditional unit credit, because a fixed credit is not
  treated as pay-related (EITF 03-4, as described in the Conference of Consulting Actuaries paper).
- **ABO:** the same benefits without future pay rises. **Funding target:** the ABO benefit on IRS mortality and segment rates.
- **Timing:** exits fall mid-year; pensions are spread evenly through each half-year; accounts are paid at exit.
- **Service cost** is measured at the start of the year. Its interest is in interest cost.
- **Interest cost** uses the single equivalent rate, not the spot-rate method.
- **Net loss** outside a corridor of 10% of the larger of PBO and assets is spread over average remaining service. Market value is the
  market-related value.
- **Funded percentage and funding shortfall:** plan assets are reduced by the prefunding balance first (IRC 430(f)(4)(B)). The accounting
  figures do not deduct it.
- **Assumption changes:** any assumption can differ between the two year ends. Last year's figures keep last year's assumptions, and the
  effect of a change is a separate actuarial gain or loss.
- **Minimum contribution:** target normal cost plus 15-year instalments of the shortfall (IRC 430(a)-(c)). Quarterly payments are 25% of the
  smaller of 90% of this year's minimum and 100% of last year's (IRC 430(j)(3)).
- **PBGC 2026:** $111 a participant, plus $52 per $1,000 of unfunded vested benefits, capped at $751 a participant.
- **Death benefits:** a 50% pension for a surviving spouse; the account for cash balance members. The account paid on death is
  included in the PBGC liability, which slightly overstates it.

## Checked against

| Check | Result |
|---|---|
| Separate simulation of each member's future life, by group | Agrees within sampling error; see `test_engine_matches_a_simulation` |
| Treasury regulation's worked mortality projection | Matches |
| Hand calculations: curve, segments, corridor, minimum contribution, quarterly payments, PBGC premium and cap | Match |
| Reconciliations in every run | 7 of 7 |

## Not verified

- **The FASB Codification itself is behind a login.** I read ASU 2018-14 and ASU 2017-07 in full text, and secondary sources for the rest.
  Paragraph letters are given only where those documents or the codification extracts confirm them. The corridor (715-30-35-24) and settlement
  (715-30-35-79 to 83) references come from search summaries of Deloitte material. The rule for the amortization period is from general knowledge.
- ASOP 4, ASOP 27 and the Enrolled Actuary rules were not read in full.
- The 133 1/3% rule comes from general knowledge.
- Whether a real plan with these two groups would pass IRC 401(a)(26) and 410(b) was not tested.

## Sources

| Source | Used for |
|---|---|
| [Treasury HQM curve](https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve), [file](https://home.treasury.gov/system/files/226/hqmeom_24_28.xls), [method slides](https://home.treasury.gov/system/files/226/hqm_pres.pdf) | Accounting discount rates; compounding |
| [IRS funding segment rates](https://www.irs.gov/retirement-plans/pension-plan-funding-segment-rates) | Funding rates and corridor |
| [IRS spot segment rates](https://www.irs.gov/retirement-plans/minimum-present-value-segment-rates) | PBGC liability |
| [IRC 430](https://www.law.cornell.edu/uscode/text/26/430), [436](https://www.law.cornell.edu/uscode/text/26/436), [411](https://www.law.cornell.edu/uscode/text/26/411), [415](https://www.law.cornell.edu/uscode/text/26/415), [417](https://www.law.cornell.edu/uscode/text/26/417) | Funding, restrictions, vesting, limits |
| [Treas. Reg. 1.430(h)(3)-1](https://www.law.cornell.edu/cfr/text/26/1.430(h)(3)-1), [IRS mortality page](https://www.irs.gov/retirement-plans/pension-plan-mortality-tables) | Funding mortality |
| [Treas. Reg. 1.411(b)(5)-1](https://www.law.cornell.edu/cfr/text/26/1.411(b)(5)-1) | Interest credit limit |
| [IRS Notice 2025-67](https://www.irs.gov/pub/irs-drop/n-25-67.pdf), [2024-80](https://www.irs.gov/pub/irs-drop/n-24-80.pdf), [2023-75](https://www.irs.gov/pub/irs-drop/n-23-75.pdf), [2022-55](https://www.irs.gov/pub/irs-drop/n-22-55.pdf), [2021-61](https://www.irs.gov/pub/irs-drop/n-21-61.pdf), [2020-79](https://www.irs.gov/pub/irs-drop/n-20-79.pdf) | Pay and benefit limits |
| [IRS Notice 2025-40](https://www.irs.gov/pub/irs-drop/n-25-40.pdf) | Confirms that large plans need generational tables |
| [PBGC 2026 premium instructions](https://www.pbgc.gov/sites/default/files/documents/2026-premium-payment-instructions.pdf), [rates](https://www.pbgc.gov/prac/prem/premium-rates) | Premiums, participant count |
| [SOA Pri-2012](https://www.soa.org/resources/experience-studies/2019/pri-2012-private-mortality-tables/), [MP-2021](https://www.soa.org/resources/experience-studies/2021/mortality-improvement-scale-mp-2021/) | Accounting mortality |
| [ASU 2018-14](https://storage.fasb.org/ASU%202018-14.pdf), [ASU 2017-07](https://storage.fasb.org/ASU%202017-07.pdf) | Disclosure list; where cost components are shown |
| [Conference of Consulting Actuaries paper](https://www.ccactuaries.org/docs/default-source/papers/Financial-Accounting-Treatment-of-Market-Return-CBs_final_02162024_.pdf) | Cash balance method |
| [Deloitte on ASC 715](https://dart.deloitte.com/USDART/home/publications/deloitte/financial-reporting-alerts/2025/asc-715-pension-postretirement-benefits-reporting-considerations) | Corridor and settlement references (search summary only) |

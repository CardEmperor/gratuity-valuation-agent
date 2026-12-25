# Can this be built for the United States?

**Built.** See [us_pension](../us_pension/README.md): one plan with final-pay and cash balance members, ASC 715, section 430
funding and PBGC premiums. The note below is the original scoping comparison.

Yes, but not as a gratuity valuation: US law has no equivalent payment. The closest match is a **defined benefit pension
or cash balance plan**. Retiree medical and some severance plans would need their own benefit rules.

| Part | India (built) | United States |
|---|---|---|
| Benefit rule | One formula set by law | Each employer's plan document |
| Law | Code on Social Security, 2020 | ERISA and the Internal Revenue Code |
| Accounting | Ind AS 19 / AS 15 | ASC 715 (US GAAP) |
| Discount rate | Government bond yields | High-quality corporate bond yields |
| Obligation reported | One figure | Two: with future pay rises (PBO) and without (ABO) |
| Gains and losses | OCI, never moved to profit (Ind AS 19) | Usually OCI, then moved to profit over time |
| Past service cost | Charged at once (Ind AS 19) | Usually OCI first, then spread |
| Mortality | IALM 2012-14 | Pri-2012 with an improvement scale such as MP-2021 |
| Funding | Insurance or an approved fund | Minimum funding under IRC section 430, a separate valuation |
| Forms of payment | Lump sum | Lifetime pension or lump sum (IRC section 417(e)) |
| Actuarial standards | APS 27 | ASOP 4 and ASOP 27 (ASOP 35 was folded into it) |
| Who signs | Fellow of the IAI | Enrolled Actuary for ERISA funding; a qualified actuary for ASC 715 |

**Carries over:** the data gate, projection engine, sensitivities, reconciliations, number check and sign-off.

**New work:** plan formulas and early retirement terms, payments for life, ASC 715 tables, a yield curve,
section 430 funding, and PBGC premiums.

A sensible first version is one cash balance or final-pay plan, ASC 715 only, with funding added later.

This comparison is a scoping note from general knowledge and search summaries. The US rules were not read in full.

Sources: [IRC section 430](https://www.law.cornell.edu/uscode/text/26/430),
[IRS funding segment rates](https://www.irs.gov/retirement-plans/pension-plan-funding-segment-rates),
[Deloitte on ASC 715](https://dart.deloitte.com/USDART/home/publications/deloitte/financial-reporting-alerts/2025/asc-715-pension-postretirement-benefits-reporting-considerations),
[ASOP 27 revision](https://www.actuarialstandardsboard.org/asb-adopts-asop-no-27-revision/).

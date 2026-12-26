# Assumptions and references

## Who regulates gratuity

Not PFRDA. The PFRDA Act 2013 covers the National Pension System and pension schemes not regulated by another law.
Private-sector gratuity falls under the **Code on Social Security, 2020** (sections 53 to 58), in force since
21 November 2025, which replaced the Payment of Gratuity Act, 1972.

| Subject | Governed by |
|---|---|
| Right to gratuity and its amount | Ministry of Labour and Employment; State governments where they are the appropriate government |
| Insuring or funding it | Section 57: an IRDAI-regulated insurer, or an approved gratuity fund |
| Accounting | Ind AS 19, or AS 15 for entities outside Ind AS |
| Actuarial work | Institute of Actuaries of India, APS 27 |

## Actuarial assumptions

| Assumption | 31 Mar 2025 | 21 Nov 2025 | 31 Mar 2026 | Basis |
|---|---|---|---|---|
| Discount rate | 6.55% | 6.50% | 7.00% | Government bond yields: 10-year at 6.58%, 6.53% and 7.04%. Press reports, not the FBIL curve |
| Salary growth | 7.0% | 7.0% | 7.5% | **Synthetic** |
| Attrition: under 30 / 30-44 / 45+ | 12/7/3% | 12/7/3% | 14/8/3% | **Synthetic** |
| Mortality | IALM 2012-14 Ult. | same | same | Official table: male insured lives, used for everyone |
| Disability | 5% on top of mortality | same | same | **Synthetic** |
| Retirement age | 60 | 60 | 60 | **Synthetic** |
| Return on fund (AS 15 only) | 7.0% | | | **Synthetic** |

## Benefit rules

| Rule | Before 21 Nov 2025 | From 21 Nov 2025 | Source for the new rule |
|---|---|---|---|
| Formula | 15/26 of monthly wages per year | Same | s.53(2), Explanation 3 |
| Wages | Basic + DA | Basic + DA + retaining allowance, plus other pay above half of the total | s.2(88); FAQs 24, 98, 102, 106 |
| Ceiling | Rs 20 lakh | Rs 20 lakh | s.53(3); FAQs 71, 129 |
| Qualifying service | 5 years | 5 years; 1 year for fixed-term staff | s.53(1); Central Rules 2026, rule 33(1)(a); FAQs 76, 99 |
| Death | No minimum service | No minimum service, paid pro rata | s.53(1)-(2) |
| Part-years | Over six months counts as a year | Same | s.53(2) |

## Modelling choices

- Projected Unit Credit method. Yearly steps, exits mid-year, retirement and contract expiry on their actual dates.
- Pay rises every 1 April. The mix of basic and allowances stays the same. The ceiling is never raised.
- Benefit builds up by the plan formula until it reaches the ceiling. Spreading it evenly instead is shown as a sensitivity.
- Five years means five full years. The 240-day rule in section 54 is shown as a sensitivity.
- Fixed-term contracts are not renewed. Members past 60 are treated as payable now.
- The law change is a plan amendment. Its cost is the obligation under the new rules less the old, on 21 November 2025.
  Ind AS 19 charges it all to profit at once. AS 15 spreads the unvested part until it vests.
- No fund statement exists for 21 November 2025, so the fund is rolled forward to that date.
- The fund pays all benefits. The opening surplus is treated as fully recoverable.

## Documents used

Copies are in `references/documents/` where a file name is shown. They are not in the Git repository, because some are
copyrighted; use the links.

| Document | File | Source |
|---|---|---|
| Code on Social Security, 2020 | `Code_on_Social_Security_2020.pdf` | [Gazette](https://egazette.gov.in/WriteReadData/2020/222111.pdf) |
| S.O. 5319(E), Code in force | `SO_5319E_Code_commencement_2025-11-21.pdf` | [Gazette](https://egazette.gov.in/WriteReadData/2025/267882.pdf) |
| Social Security (Central) Rules, 2026, G.S.R. 344(E) | `GSR_344E_Social_Security_Central_Rules_2026.pdf` | [Gazette](https://egazette.gov.in/WriteReadData/2026/272366.pdf) |
| Labour Ministry FAQs | `MoLE_FAQ_compilation_2026.pdf` | [Ministry](https://www.labour.gov.in/static/uploads/2026/11/da640b1558a315e81e22ce5ac12f463f.pdf) |
| Payment of Gratuity Act, 1972 | `Payment_of_Gratuity_Act_1972.pdf` | [Ministry](https://www.labour.gov.in/static/uploads/2025/06/23e3be0e31de495acd1698ed85007ec1.pdf) |
| Ind AS 19 | `IndAS19_text_ca2013.html` | [ca2013.com copy](https://ca2013.com/rule/indian-accounting-standard-ind-19-2/) |
| AS 15 (Revised 2005) | `ICAI_AS15_Revised_2005.pdf` | [IAI copy](https://www.actuariesindia.org/sites/default/files/2022-08/accounting_standards_as15new.pdf) |
| Labour Ministry additional FAQs, 22 Dec 2026 | | [Ministry](https://www.labour.gov.in/static/uploads/2026/12/c04cb2d8b2c5c0cf867ffa37f23f7f43.pdf) |
| ICAI FAQs on the Labour Codes | | [Taxguru copy](https://taxguru.in/corporate-law/faqs-key-accounting-implications-arising-labour-codes.html) |
| APS 27, Employee Benefits | `IAI_APS27_Employee_Benefits.pdf` | [IAI](https://actuariesindia.org/sites/default/files/inline-files/APS-27-Employee-Benefits.pdf) |
| IALM 2012-14 Ultimate | `IAI_IALM_2012_14_Ult.pdf` | [IAI](https://actuariesindia.org/mortality-table) |
| Income-tax Act, 2025 (background; tax is not modelled) | `Income_tax_Act_2025.pdf` | [Gazette](https://egazette.gov.in/WriteReadData/2025/265620.pdf) |
| KPMG on Labour Code disclosures (background) | `KPMG_labour_codes_disclosure.pdf` | [KPMG](https://assets.kpmg.com/content/dam/kpmgsites/in/pdf/2026/03/chapter-2-disclosure-and-financial-reporting-trends-arising-from-impact-of-new-labour-codes.pdf.coredownload.pdf) |
| Worked example on the two wage readings (used in tests) | | [CA Saurabh Khatri](https://casaurabhkhatri.com/analysis/gratuity-new-labour-codes-calculation-fixed-term-employees/) |
| PFRDA Act, 2013, section 12 | | [Official PDF](https://lddashboard.legislative.gov.in/sites/default/files/A2013-23.pdf) |
| Bond yield, 28 Mar 2025 | | [Informist](https://informistmedia.com/MoneyWire/27747/FY25-Show-Ten-year-gilt-yield-falls-47-bps-in-FY25-as-rate-cuts-begin-most-since-FY20), [Business Standard (5-year)](https://www.business-standard.com/amp/economy/news/india-bond-yield-curve-may-steepen-further-on-10-yr-supply-spike-analysts-125032800847_1.html) |
| Bond yield, 21 Nov 2025 | | [Business Recorder](https://www.brecorder.com/news/amp/40393571) |
| Bond yield, 31 Mar 2026 | | [ICRA](https://www.icra.in/Research/ViewResearchReport/bond-issuance-rose-sequentially-in-q4-fy2026-bringing-full-year-volumes-in-line-with-icra-s-estimates/6896) |

## Not verified

- **Special allowance.** The Code does not list it as excluded, so it may count as wages in full. The Ministry's FAQs do
  not treat it that way (the FAQs of 22 December 2026 repeat this, wages question 10), and say the Code prevails over them. This is the largest judgement in the valuation.
- **PFRDA Act and bond yields.** Read through search summaries. The official PFRDA PDF would not download.
- **Bond yield on 31 March 2026.** ICRA quotes one for that day; another source says the market was closed.
- **ICAI FAQs.** Read on Taxguru, not on ICAI's own site.
- **State rules.** Not reviewed. They apply where the State is the appropriate government.

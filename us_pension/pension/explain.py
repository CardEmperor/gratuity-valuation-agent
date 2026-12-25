"""Plain-English explanation in dollars, and the check that every number comes from the results."""
import re

from gratuity.explain import SKIP, _leaves


def m(x):
    return f"${abs(x) / 1e6:,.1f} million"


def moved(x):
    return "added" if x > 0 else "took off"


def explain(r):
    a, f, b = r["asc_715"], r["funding"], r["pbgc"]
    p, s, c, fs, aoci = a["pbo"], a["assets"], a["pension_cost"], a["funded_status"], a["aoci"]
    sens = {x["scenario"]: x for x in r["sensitivities"]}
    other = (f"Changes to the other assumptions {moved(p['loss_assumptions'])} {m(p['loss_assumptions'])}. "
             if abs(p["loss_assumptions"]) >= 1 else "")
    down, d = sens["Discount rate down 0.5 points"], r["data"]
    return [
        ("The result", f"On {r['closing_date_text']} the plan owed its {a['closing']['members']:,} members pensions worth {m(p['closing'])} "
         f"in today's money. The trust held {m(s['closing'])}, or {fs['percent']:.1%} of that. The {m(fs['shortfall'])} "
         f"{'shortfall' if fs['shortfall'] > 0 else 'surplus'} goes on the company's balance sheet."),
        ("What the figure means", "It is not a bill due today. We estimate when each member will leave, retire and die, what they will be paid, "
         f"and what those payments are worth now. The accumulated benefit obligation, {m(a['closing']['abo'])}, is the same figure "
         "without future pay rises."),
        ("Why it changed", f"Another year of service added {m(p['service_cost'])} and interest added {m(p['interest_cost'])}. The plan paid "
         f"{m(p['benefits_paid'])} in benefits. A change in bond yields {moved(p['loss_discount_rate'])} {m(p['loss_discount_rate'])}: the average "
         f"discount rate went from {a['opening']['discount_rate']:.2%} to {a['closing']['discount_rate']:.2%}. Members' actual pay, retirements and deaths "
         f"{moved(p['loss_experience'])} {m(p['loss_experience'])}. {other}Investments earned {m(s['actual_return'])}, against the {m(c['expected_return'])} expected."),
        ("Effect on profit", f"The pension cost for the year is {m(c['total'])}. Of this, {m(c['service_cost'])} is service cost, shown with "
         f"other pay costs. The rest is shown separately, outside operating profit where one is reported. Gains and losses not yet charged to profit stand at "
         f"{m(aoci['closing_total'])} in accumulated other comprehensive income."),
        ("Cash the company must pay", f"Funding uses different legal rules and rates. The minimum contribution for 2026 is {m(f['minimum'])}, before interest for "
         f"payment dates. The plan is {f['funded_percentage']:.1%} funded on that basis, so "
         f"{'lump sums and accruals continue without limits' if f['funded_percentage'] >= 0.8 else 'benefit restrictions apply'}. "
         f"PBGC insurance premiums for 2026 come to {m(b['total'])}."),
        ("What could move it", f"The discount rate matters most. Half a point lower would raise the obligation by {down['percent']:.1%}, or {m(down['change'])}."),
        ("How good the data was", f"We checked {d['rows_received']:,} records and found {d['blocking']} problems that had to be settled first, plus "
         f"{d['queries']} point{'s' if d['queries'] != 1 else ''} to query. Every serious problem has a recorded decision."),
    ]


def allowed_numbers(results):
    ok = {"1", "2", "3", "5", "10", "15", "65", "80%", "60%", "10%", "0.5", "4", "90%", "25%"}     # plan terms and the law
    for v in _leaves(results):
        ok |= {f"{v:,.0f}", f"{v:.0f}", f"{v:.1f}", f"{v:.2f}"} if v < 1e5 else {f"{v:,.0f}"}
        ok |= {f"{v / 1e6:,.{n}f}" for n in (1, 2, 3)} if v >= 1e4 else set()
        ok |= {f"{v:.0%}", f"{v:.1%}", f"{v:.2%}"} if v <= 5 else set()
    return ok


def untraced_numbers(text, results):
    for pattern in SKIP + [r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Apr|Jul|Sep|Oct|Dec)"
                           r" \d{1,2}(?:, \d{4})?\b", r"ASC \d+(?:-\d+)*", r"IRC \d+\S*", r"\b20\d\d\b", r"\bPri-2012\b", r"\bMP-2021\b", r"\bM\d{5}\b"]:
        text = re.sub(pattern, " ", text)
    ok = allowed_numbers(results)
    return [n for n in re.findall(r"\d[\d,]*(?:\.\d+)?%?", text) if n.rstrip(",") not in ok]

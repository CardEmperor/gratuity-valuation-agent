"""Plain-English explanation, and a check that every number in a text comes from the results."""
import re


def crore(x):
    return f"Rs {abs(x) / 1e7:,.2f} crore"


def _moved(x):
    return "added" if x > 0 else "took off"


def explain(r):
    o, f, i = r["movement"]["obligation"], r["movement"]["fund"], r["ind_as_19"]
    am, s, c = r["movement"]["amendment"], r["sensitivities"], r["closing_summary"]
    a = r["assumptions"]["closing"]
    top = {x["scenario"]: x for x in s["assumptions"]}
    keys = list(top)
    literal = s["judgements"][0]
    net = i["balance_sheet"]["net_liability"]
    wage_rise = am["monthly_wage_new_rules"] / am["monthly_wage_old_rules"] - 1
    rows = r["data"]
    return [
        ("The result",
         f"On {r['closing_date_text']} the company owed its {c['members']:,} employees gratuity worth "
         f"{crore(o['closing'])} in today's money, for the service they have already given. The gratuity "
         f"fund held {crore(f['closing'])}. The {'shortfall' if net > 0 else 'surplus'} of {crore(net)} goes on "
         f"the balance sheet."),
        ("What the figure means",
         f"Nobody is owed this whole sum today. Gratuity is paid when someone leaves, so we estimate when each "
         f"person will leave, what their pay will be then, and what that payment is worth now. On average the "
         f"payments fall {c['duration']:.1f} years from now."),
        ("Why it changed over the year",
         f"The obligation started the year at {crore(o['opening'])}. Another year of service added "
         f"{crore(o['service_cost'])}, and interest added {crore(o['interest'])} because the payments are a year "
         f"closer. The fund paid {crore(o['benefits_paid'])} to people who left. Updating the assumptions "
         f"{_moved(o['loss_demographic'] + o['loss_financial'])} "
         f"{crore(o['loss_demographic'] + o['loss_financial'])}. Differences between what we expected and what "
         f"happened (pay rises, leavers, new joiners) {_moved(o['loss_experience'])} {crore(o['loss_experience'])}."),
        ("The new labour law",
         f"From 21 November 2025 gratuity is based on a wider definition of wages: if allowances are more than "
         f"half of total pay, the excess now counts. That raised the monthly wages used for gratuity by "
         f"{wage_rise:.1%} and the obligation by {crore(o['past_service_cost'])}. Fixed-term staff also qualify "
         f"after one year instead of five. Under Ind AS 19 the whole cost is charged to this year's profit."),
        ("Effect on profit",
         f"Under Ind AS 19 the charge to profit is {crore(i['profit_and_loss']['total'])}, of which "
         f"{crore(o['past_service_cost'])} is the one-off cost of the new law. A further "
         f"{crore(i['oci']['total'])} {'loss' if i['oci']['total'] > 0 else 'gain'} goes to other comprehensive "
         f"income. Under AS 15 there is no such split, and the charge to profit is "
         f"{crore(r['as_15']['profit_and_loss']['total'])}."),
        ("What could move it",
         f"The discount rate ({a['discount_rate']:.2%}) and pay growth ({a['salary_growth']:.2%}) matter most. A "
         f"discount rate one point lower would raise the obligation by {top[keys[1]]['percent']:.1%}; pay growth "
         f"one point higher would raise it by {top[keys[2]]['percent']:.1%}."),
        ("What the actuary needs to decide",
         f"The law does not say clearly whether a 'special allowance' counts as wages in full. We followed the "
         f"Labour Ministry's published answers, which bring it in only through the half-of-pay test. Counting it "
         f"in full would raise the obligation by {literal['percent']:.1%}, or {crore(literal['change'])}."),
        ("How good the data was",
         f"We checked {rows['rows_received']:,} records and found {rows['blocking']} problems serious enough to "
         f"stop the calculation, plus {rows['queries']} points to query. Every serious problem was corrected, "
         f"removed or accepted with a recorded reason before anything was calculated."),
    ]


# ---------------------------------------------------------------- number check

RULE_NUMBERS = {"15", "26", "5", "1", "50%", "20", "240", "4", "2", "10"}  # stated in the law itself
SKIP = [r"\b\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December)"
        r"(?: \d{4})?", r"\b(?:19|20)\d{2}(?:-\d{2,4})*\b", r"Ind AS \d+", r"\bAS 15\b", r"APS 27",
        r"(?:para|paras|paragraph|section|s\.|rule|FAQs?)\s*\d+[\w()]*(?:[-, ]+\d+)*"]


def _leaves(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _leaves(v)
    elif isinstance(x, list):
        for v in x:
            yield from _leaves(v)
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        yield abs(float(x))


def allowed_numbers(results):
    """Every figure in the results, in the ways a person would write it."""
    ok = set(RULE_NUMBERS)
    values = list(_leaves(results))
    am = results["movement"]["amendment"]
    values.append(abs(am["monthly_wage_new_rules"] / am["monthly_wage_old_rules"] - 1))
    o = results["movement"]["obligation"]
    values.append(abs(o["loss_demographic"] + o["loss_financial"]))
    for v in values:
        ok |= {f"{v:,.0f}", f"{v:.0f}", f"{v:.1f}", f"{v:.2f}"} if v < 1e5 else {f"{v:,.0f}"}
        ok |= {f"{v / 1e7:,.2f}", f"{v / 1e7:,.1f}", f"{v / 1e5:,.1f}", f"{v / 1e5:,.2f}"} if v >= 1e5 else set()
        ok |= {f"{v:.0%}", f"{v:.1%}", f"{v:.2%}"} if v <= 5 else set()
    return ok


def untraced_numbers(text, results):
    """Numbers in the text that do not appear in the results."""
    for pattern in SKIP:
        text = re.sub(pattern, " ", text)
    ok = allowed_numbers(results)
    return [n for n in re.findall(r"\d[\d,]*(?:\.\d+)?%?", text) if n.rstrip(",") not in ok]

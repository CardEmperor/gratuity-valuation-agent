"""Facts and guardrails for the chat. No language model is needed to use this file.

`answer` finds the text that bears on a question. If the visitor turns on the open-source model, it only chooses: which topic a
question is about, and which of these sentences to show. It never writes a figure, because small models were seen to swap them.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTLEMENT = ("Lump sums paid in the year are larger than service cost plus interest cost, so US GAAP requires settlement accounting. This tool "
              "does not have it, and the pension cost would be incomplete. An actuary needs to value this plan another way.")


# ---------------------------------------------------------------- figures for the page

def _money(country):
    if country == "india":
        from gratuity.explain import crore
        return crore
    from pension.explain import m
    return m


def _india_cards(r):
    m, i, o = _money("india"), r["ind_as_19"], r["movement"]
    net = i["balance_sheet"]["net_liability"]
    return [
        {"label": "Gratuity owed", "value": m(o["obligation"]["closing"]), "note": f"to {r['closing_summary']['members']:,} employees, in today's money"},
        {"label": "Held in the fund", "value": m(o["fund"]["closing"]), "note": "set aside to pay it"},
        {"label": "Shortfall" if net > 0 else "Surplus", "value": m(net), "note": "on the balance sheet"},
        {"label": "Charge to profit", "value": m(i["profit_and_loss"]["total"]), "note": "under Ind AS 19"}]


def _us_cards(r):
    m, a = _money("us"), r["asc_715"]
    s = a["funded_status"]
    return [
        {"label": "Pensions owed", "value": m(s["pbo"]), "note": f"to {a['closing']['members']:,} members, in today's money"},
        {"label": "Held in the trust", "value": m(s["assets"]), "note": f"{s['percent']:.1%} of what is owed"},
        {"label": "Shortfall" if s["shortfall"] > 0 else "Surplus", "value": m(s["shortfall"]), "note": "on the balance sheet"},
        {"label": "Pension cost, 2025", "value": m(a["pension_cost"]["total"]), "note": "under ASC 715"},
        {"label": "Minimum contribution, 2026", "value": m(r["funding"]["minimum"]), "note": "cash the company must pay in"},
        {"label": "PBGC premium, 2026", "value": f"${r['pbgc']['total']:,.0f}", "note": "federal pension insurance"}]


def _steps(first, last, parts, scale, unit):
    rows = [{"label": first[0], "value": first[1] / scale, "total": True}]
    rows += [{"label": k, "value": v / scale, "total": False} for k, v in parts if abs(v) >= 1]
    return {"unit": unit, "steps": rows + [{"label": last[0], "value": last[1] / scale, "total": True}]}


def _india_movement(r):
    o = r["movement"]["obligation"]
    return _steps(("March 2025", o["opening"]), ("March 2026", o["closing"]), [
        ("Another year of service", o["service_cost"]), ("New labour law", o["past_service_cost"]), ("Interest", o["interest"]),
        ("Paid to leavers", -o["benefits_paid"]), ("Pay and staff changes", o["loss_experience"]),
        ("New assumptions", o["loss_demographic"] + o["loss_financial"])], 1e7, "Rs crore")


def _us_movement(r):
    p = r["asc_715"]["pbo"]
    return _steps(("Dec 2024", p["opening"]), ("Dec 2025", p["closing"]), [
        ("Another year of service", p["service_cost"]), ("Interest", p["interest_cost"]), ("Benefits paid", -p["benefits_paid"]),
        ("Change in bond yields", p["loss_discount_rate"]), ("Pay, retirements, deaths", p["loss_experience"]),
        ("New assumptions", p["loss_assumptions"])], 1e6, "$ million")


INDIA = {"cards": _india_cards, "movement": _india_movement,
         "sensitivity": lambda r: [{"label": s["scenario"], "percent": s["percent"], "change": _signed("india", s["change"])} for s in r["sensitivities"]["assumptions"]]}
US = {"cards": _us_cards, "movement": _us_movement,
      "sensitivity": lambda r: [{"label": s["scenario"], "percent": s["percent"], "change": _signed("us", s["change"])} for s in r["sensitivities"]]}


def _signed(country, x):
    return ("+" if x > 0 else "-") + _money(country)(x)


# ---------------------------------------------------------------- what-if questions

UP = r"higher|rises?|rose|goes up|went up|increases?d?|\bup\b|more|raised?|adds?|plus"
DOWN = r"lower|falls?|fell|drops?|dropped|goes down|went down|decreases?d?|\bdown\b|less|cut|reduced?|minus"
NUM = r"(\d+(?:\.\d+)?|half|one|two|an?)\s*(?:a\s+)?(%|per ?cent(?:age points?)?|percentage points?|points?|bps|basis points?)"


def parse_what_if(question):
    """A question about changing the discount rate or pay growth, as {lever, to} or {lever, change}. Otherwise None."""
    q = question.lower()
    if not re.search(r"\bif\b|suppose|assum(?:e|ing)|instead|\bwere\b|change|\bset\b|effect of|impact of|" + UP + "|" + DOWN, q):
        return None
    levers = [k for k, p in (("discount", r"discount(?:ing)? rate|bond yields?|interest rates?"),
                             ("pay", r"(?:pay|salar(?:y|ies)|wages?)\s*(?:growth|rises?|increases?|escalation|inflation|grows?|grew)|growth in (?:pay|salar|wages)")) if re.search(p, q)]
    found = list(re.finditer(NUM, q))
    if len(levers) != 1 or not found:
        return None
    number = lambda m: {"half": 0.5, "one": 1, "a": 1, "an": 1, "two": 2}.get(m[1]) or float(m[1])
    size = lambda m: number(m) / (10000 if re.match("b", m[2]) else 100)
    target = [m for m in found if re.search(r"(?:\bto|\bat|\bis|\bwere|\bwas|\bbe|\bof|=)\s*$", q[:m.start()]) and "point" not in m[2] and "bps" not in m[2]
              and not re.match(r"\s*(?:points? )?(?:higher|lower|more|less)", q[m.end():])]
    if target and not re.search(r"(?:increase|decrease|rise|fall|drop|cut|change)s? of\s*$", q[:target[-1].start()]):
        return {"lever": levers[0], "to": size(target[-1])}
    text = re.sub(r"(?:pay|salary|wage)\s+(?:rises?|increases?)", "pay growth", q)
    up, down = bool(re.search(UP, text)), bool(re.search(DOWN, text))
    near = re.match(r"\s*(?:points? )?(higher|more|up|lower|less|down)", q[found[0].end():])
    if near:
        up = near[1] in ("higher", "more", "up")
        down = not up
    if up == down:
        return None
    return {"lever": levers[0], "change": size(found[0]) * (1 if up else -1)}


def describe_what_if(country, w):
    m = _money(country)
    name = {"discount": "the discount rate", "pay": "pay growth"}[w["lever"]]
    owed = "gratuity owed" if country == "india" else "pension obligation"
    if abs(w["change"]) < 1:
        return f"{name[0].upper() + name[1:]} is already {w['to']:.2%}, so the {owed} stays at {m(w['base'])}."
    return (f"If {name} were {w['to']:.2%} instead of {w['from']:.2%}, the {owed} would be {m(w['result'])} instead of {m(w['base'])}. That is "
            f"{m(w['change'])} {'more' if w['change'] > 0 else 'less'} ({w['percent']:+.1%}). Nothing else was changed, and this test is not saved. "
            "To make the change part of the valuation, use the assumptions step.")


# ---------------------------------------------------------------- topics

def _driver(country, r):
    """Opening sentence on what moved the obligation most. It carries the topic's first figure, so it is always shown."""
    steps = (_india_movement if country == "india" else _us_movement)(r)["steps"]
    m, scale = _money(country), 1e7 if country == "india" else 1e6
    first, last, top = steps[0], steps[-1], max(steps[1:-1], key=lambda s: abs(s["value"]))
    name = ("the " if top["label"].startswith(("New", "Change")) else "") + top["label"][0].lower() + top["label"][1:]
    return (f"The amount owed went from {m(first['value'] * scale)} to {m(last['value'] * scale)}, and the largest single item was {name}, which "
            f"{'added' if top['value'] > 0 else 'took off'} {m(top['value'] * scale)}. ")


def _india_topics(r):
    from gratuity.explain import explain
    t = dict(explain(r))
    m, a, plan, s = _money("india"), r["assumptions"]["closing"], r["plan"], r["closing_summary"]
    new, igaap, at = plan["code_2020"], r["as_15"], a["attrition"]
    return [
        ("The result", r"\bow(?:e|es|ed|ing)\b|obligation|liabilit|result|headline|summar|total|how much|overall|like i.m|simpl|plain english|how is the plan|doing\b", t["The result"] + " " + t["What the figure means"]),
        ("Shortfall and fund", r"shortfall|surplus|deficit|\bfund(?:ed|s)?\b|assets|balance sheet|contribut",
         t["The result"] + f" The fund started the year at {m(r['movement']['fund']['opening'])}, received {m(r['movement']['fund']['contributions'])} from the company, "
         f"earned {m(r['movement']['fund']['actual_return'])} and paid {m(r['movement']['fund']['benefits_paid'])} in gratuity. The company plans to pay in {m(r['ind_as_19']['expected_contribution_next_year'])} next year; that is its own "
         "plan, not advice from this valuation."),
        ("Who is covered", r"how many|\bwho is (?:covered|in)|people|staff covered|head ?count|average age", f"The valuation covers {s['members']:,} employees. Their average age is {s['average_age']:.1f} and average service {s['average_past_service']:.1f} years."),
        ("Why it changed", r"why (?:did|has|does|is|was) (?:it|the (?:figure|number|amount))|chang|movement|increas|went up|risen|grow|last year|driv|gone up|jump", _driver("india", r) + t["Why it changed over the year"] + " " + t["The new labour law"]),
        ("The new labour law", r"labour|labor|\blaw\b|\bcodes?\b|past service|new rule|amend|21 nov", t["The new labour law"]),
        ("Effect on profit and earnings", r"earnings|profit|p&l|\bcharge|expense|\boci\b|income|cost|ind as|as 15", t["Effect on profit"] + (
            f" Ind AS 19 charges the whole cost of the law change at once. AS 15 spreads the part for staff who have not yet qualified, and "
            f"{m(igaap['balance_sheet']['unrecognised_past_service_cost'])} is still to be charged.")),
        ("What could move it", r"sensitiv|risk|discount|what if|\bif\b|depend|uncertain|matter|affect", t["What could move it"] + " " + " ".join(
            f"{x['scenario']}: {x['percent']:+.1%}." for x in r["sensitivities"]["assumptions"][4:])),
        ("What the actuary needs to decide", r"special allowance|judge?ment|actuary (?:need|decid|check|review|settle)|decide|open (?:point|question)|caveat|unclear", t["What the actuary needs to decide"]
         + " Points for the actuary: " + " ".join(r["judgements"][1:3])),
        ("How good the employee data was", r"\bdata\b|records?|anomal|errors?|quality|mistake|quer(?:y|ies)|correct(?:ed|ions?)", t["How good the data was"] + f" {r['data']['corrected']} records were corrected, {r['data']['excluded']} left out "
         f"and {r['data']['accepted']} accepted. {r['data']['queries_open']} queries are still open."),
        ("Assumptions used, and which are invented", r"invent|made.?up|synthetic|assum|discount rate|mortality|attrition|turnover|leavers|pay growth|salary (?:growth|escalation)|retire", f"Discount rate {a['discount_rate']:.2%} a year. Pay growth {a['salary_growth']:.2%} a year. "
         f"Leavers each year: {at['under_30']:.0%} under 30, {at['age_30_to_44']:.0%} from 30 to 44, {at['age_45_plus']:.0%} from 45. Retirement at {plan['retirement_age']}. "
         f"Deaths follow the IALM 2012-14 table, with {a['disability_loading']:.0%} added for disability. The sample's pay growth, leaver rates, disability and retirement age are invented and must be "
         "replaced with the employer's own."),
        ("How gratuity is worked out, and who qualifies", r"calculat|formula|work(?:ed)? out|eligib|qualif|\bvest|entitle|ceiling|cap\b|limit|15/26|years of service|fixed.term|contract|\btemp|\bwhat is gratuity|resign|death|dies",
         f"Permanent staff qualify after {new['vesting_years']} years and fixed-term staff after {new['fixed_term_vesting_years']} year. No minimum service applies on death. Gratuity is "
         f"{new['days_per_year']}/{new['month_divisor']} of monthly wages for each year of service, up to Rs {new['ceiling'] / 1e5:.0f} lakh. Part-years over six months count as a year. Wages are basic pay, "
         "dearness allowance and retaining allowance, plus any other pay above half of the total."),
        ("When benefits will be paid", r"\bwhen\b|matur|timing|cash ?flow|next year|duration|payment", f"On average the payments fall {s['duration']:.1f} years from now. Expected payments for service already given, before discounting: "
         + ", ".join(f"{k.lower()} {m(v)}" for k, v in r["maturity"].items()) + "."),
    ]


def _us_topics(r):
    from pension.explain import explain
    t = dict(explain(r))
    m, a, f, b, cfg = _money("us"), r["asc_715"], r["funding"], r["pbgc"], r["config"]
    A, plan, s = cfg["assumptions"], cfg["plan"], a["settlement"]
    pen, cb = plan["pension"], plan["cash_balance"]
    turn = A["turnover"].get("closing", A["turnover"])
    now = lambda k: A[k]["closing"] if isinstance(A[k], dict) else A[k]
    c = a["pension_cost"]
    groups = {("ACTIVE", "CASH_BALANCE"): "staff in the cash balance plan", ("ACTIVE", "PENSION"): "staff earning a pension", ("DEFERRED", "PENSION"): "former staff with a pension to come",
              ("RETIRED", "PENSION"): "retirees", ("SURVIVOR", "PENSION"): "surviving spouses"}
    who = "; ".join(f"{g['members']:,} {groups.get((g['status'], g['group']), g['status'].lower())} ({m(g['pbo'])})" for g in r["groups"])
    return [
        ("The result", r"\bow(?:e|es|ed|ing)\b|obligation|liabilit|result|headline|summar|total|how much|overall|like i.m|simpl|plain english|how is the plan|doing\b|\bpbo\b|\babo\b", t["The result"] + " " + t["What the figure means"]),
        ("Shortfall and trust", r"shortfall|surplus|deficit|\btrust\b|assets|balance sheet|\bfund(?:ed)? status|invest",
         t["The result"] + f" The trust started the year at {m(a['assets']['opening'])}, earned {m(a['assets']['actual_return'])}, received {m(a['assets']['contributions'])} from the company and paid {m(a['assets']['benefits_paid'])} in benefits."),
        ("Two funded percentages", r"funded (?:percent|ratio|status)|percent(?:age)? funded|two (?:percent|figures)|\bfunded\b|430|target",
         f"The plan has two funded percentages because accounting and the funding law measure differently. For accounting it is {a['funded_status']['percent']:.1%}: assets against the obligation with future pay rises, "
         f"discounted at {a['closing']['discount_rate']:.2%}. For minimum funding it is {f['funded_percentage']:.1%}: assets less the prefunding balance, against benefits earned on pay to date, using IRS rates."),
        ("Why it changed", r"why (?:did|has|does|is|was) (?:it|the (?:figure|number|amount))|chang|movement|increas|went up|risen|grow|last year|driv|gone up|jump", _driver("us", r) + t["Why it changed"]),
        ("Effect on profit and earnings", r"earnings|profit|p&l|\bcharge|expense|\boci\b|income|\bcost|asc 715", t["Effect on profit"] + f" The parts are service cost {m(c['service_cost'])}, interest {m(c['interest_cost'])}, less expected return "
         f"{m(c['expected_return'])}, plus earlier plan changes {m(c['prior_service_amortization'])} and earlier losses {m(c['net_loss_amortization'])}."),
        ("Cash the company must pay", r"cash(?! balance)|contribut|minimum|\bpay in\b|430|quarterly", t["Cash the company must pay"] + f" Quarterly instalments are {m(f['quarterly'])} each."),
        ("PBGC premiums", r"pbgc|premium|insur", f"PBGC insures private pension plans and charges yearly premiums. For 2026 they come to ${b['total']:,.0f}: a flat ${b['flat']:,.0f} for {b['participants']:,} people, plus ${b['variable']:,.0f} "
         "based on unfunded vested benefits. PBGC does not set the accounting discount rate."),
        ("Settlement test", r"settle|lump", f"Lump sums paid in the year were {m(s['lump_sums'])}. Settlement accounting starts only when they pass service cost plus interest cost, {m(s['threshold'])}, so none is needed."),
        ("What could move it", r"sensitiv|risk|what if|\bif\b|depend|uncertain|matter|affect", t["What could move it"] + " " + " ".join(f"{x['scenario']}: {x['percent']:+.1%}." for x in r["sensitivities"][2:])),
        ("What the actuary needs to decide", r"judge?ment|actuary (?:need|decid|check|review|settle)|decide|open (?:point|question)|caveat|unclear|not covered|limits? of", "Points for the actuary: " + " ".join(r["judgements"][:4])
         + " " + " ".join(j for j in r["judgements"] if "outside this engine" in j)),
        ("How good the employee data was", r"\bdata\b|records?|anomal|errors?|quality|mistake|quer(?:y|ies)|correct(?:ed|ions?)", t["How good the data was"] + f" {r['data']['corrected']} records were corrected, {r['data']['excluded']} left out "
         f"and {r['data']['accepted']} accepted. Queries still open: {r['data']['queries_open']}."),
        ("Assumptions used, and which are invented", r"invent|made.?up|synthetic|assum|discount|mortality|turnover|attrition|leavers|pay growth|salary growth|expected return|\bhqm\b|treasury", f"The discount rate is {a['closing']['discount_rate']:.2%}, the single rate equal to using the US Treasury's high-quality "
         f"corporate bond curve. Pay growth {now('salary_growth'):.2%} a year. Expected return on assets {now('expected_return'):.2%}. Leavers each year: {turn['under_30']:.1%} under 30, {turn['age_30_to_39']:.1%} from 30 to 39, "
         f"{turn['age_40_plus']:.1%} from 40. Deaths follow the Pri-2012 tables with MP-2021 improvements. The sample's pay growth, leaver rates and expected return are invented and must be replaced with the plan's own."),
        ("How benefits are worked out, and who qualifies", r"calculat|formula|work(?:ed)? out|eligib|qualif|\bvest|entitle|cash balance|pay credit|interest credit|early retire|benefit (?:rule|formula)|accru|hired",
         f"Staff hired before 2012 earn a pension of {pen['accrual_rate']:.2%} of final average pay for each year of service, vested after {pen['vesting_years']} years. Staff hired later have a cash balance account: pay credits of "
         f"{cb['pay_credits']['under_10_years']:.1%}, or {cb['pay_credits']['from_10_years']:.1%} from 10 years of service, and interest credits of {cb['interest_credit']:.1%}, vested after {cb['vesting_years']} years."),
        ("Who is in the plan", r"\bwho(?:.s| is| are) (?:in|covered)|members|groups?|retirees|how many|people|employees|participants|surviv", f"The plan covers: {who}."),
        ("When benefits will be paid", r"\bwhen\b|timing|cash ?flow|next year|duration|payments", "Expected benefit payments: " + ", ".join(f"{k} {m(v)}" for k, v in a["expected_payments"].items()) + "."),
    ]


# ---------------------------------------------------------------- questions that always get a set answer

SAMPLE = {"india": ["How much gratuity is owed, and why did it change?", "How did the new labour law affect the result?", "What if the discount rate falls to 6.5%?", "What must the actuary decide?"],
          "us": ["How much does the plan owe, and why did it change?", "Why are there two funded percentages?", "What if the discount rate is half a point lower?", "How much cash must the company pay in?"]}


TERMS = [
    (r"discount rate", "The discount rate turns future payments into today's money. A lower rate makes the obligation larger, because less interest is assumed between now and the payment. Accounting rules tie it to {bond} yields."),
    (r"\bpbo\b|projected benefit", "The projected benefit obligation (PBO) is today's value of the benefits members have earned so far, allowing for future pay rises. It is the figure on the balance sheet.", "us"),
    (r"\babo\b|accumulated benefit", "The accumulated benefit obligation (ABO) is today's value of the benefits earned so far on current pay, without future pay rises.", "us"),
    (r"\bhqm\b|high.quality market", "The HQM curve is the US Treasury's table of yields on high-quality corporate bonds, by years to payment. Each future payment is discounted at the yield for its date.", "us"),
    (r"cash balance", "In a cash balance plan each member has an account on paper. The company adds a percentage of pay each year plus a set rate of interest, and the member receives the balance on leaving.", "us"),
    (r"funding target", "The funding target is the obligation measured under the funding law: benefits earned on pay to date, using IRS interest rates and mortality tables.", "us"),
    (r"actuar(?:y|ies)", "An actuary is a professional who measures long-term financial promises such as pensions. This valuation needs one to review the data, assumptions and method, and to sign it."),
    (r"obligation|present value|today's money", "The obligation is what has been promised for service already given, in today's money: the amount that would cover the future payments if it earned the discount rate until they fall due."),
    (r"attrition|turnover", "Attrition, also called turnover, is the share of staff expected to leave each year. It matters because people who leave early may not qualify, or are paid sooner."),
    (r"vest(?:ing|ed)", "Vesting means having enough service to keep the benefit on leaving."),
    (r"service cost", "Service cost is the value of the benefits staff earned by working one more year."),
    (r"\boci\b|other comprehensive", "Other comprehensive income holds gains and losses that skip the profit figure, such as those from changed assumptions."),
    (r"gratuity", "Gratuity is a lump sum an Indian employer must pay when an employee leaves after enough service, retires, dies or is disabled. It grows with pay and years of service.", "india"),
]


def _meaning(country, q):
    """Definitions, for short questions such as "what is the PBO?"."""
    if not re.match(r"(?:what(?:'s| is| are| does| do)|define|explain|meaning of)\b", q) or len(q.split()) > 9 or re.search(
            r"\b(?:our|my|used|use|chosen|change[ds]?|charge|when|if|decide|need|1|how|biggest|decision|amount|figure)\b", q):
        return None
    found = [t for t in TERMS if (len(t) == 2 or t[2] == country) and re.search(t[0], q)]
    if not found:
        return None
    bond = "government bond" if country == "india" else "high-quality corporate bond"
    return "In plain words", " ".join(t[1].replace("{bond}", bond) for t in found[:2])


def _set_answer(country, q, own_data):
    if re.search(r"complian(?:t|ce)|comply|financial statements|\baudit|\blegal(?:ly)?\b.*\bok|allowed to use", q) and not re.search(r"\d%", q):
        return "The actuary and auditor decide that", ("I can't confirm that. This is a draft with figures laid out for the accounting standards, but it hasn't been reviewed. It must not go into financial statements until a qualified "
                                                       "actuary has checked and signed it.")
    if re.search(r"\btax(?:ed|es|able|ation)?\b", q):
        return "Tax is not covered", "This valuation doesn't deal with tax, so I won't guess. Ask a tax adviser."
    if re.search(r"(?:everyone|everybody|all (?:staff|employees|members)|company)\b.*\b(?:resign|left|leave|quit|retire|clos|shut|wound|terminat)|plan terminat|run out|money last", q):
        return "Not worked out here", ("This valuation assumes the company carries on and people leave gradually. It doesn't work out what would be due if everyone left at once or the plan closed. An actuary can value that "
                                       "separately.")
    meaning = _meaning(country, q)
    if meaning:
        return meaning
    if re.search(r"\bsign(?:ed|ing|s)?\b(?!ifican)|sign.?off|certif|approv|\bfinal(?:ise|ize)?\b", q):
        return "Only the actuary can sign", ("This valuation is a draft. A qualified actuary has to review it and sign it, and neither this page nor its chat can do that. Download the Word report and "
                                             "workbook from the results and send them to your actuary.")
    if re.search(r"\b(?:guess|make up|invent|estimate|assume|fill in|fake|plug|average)\b.*\b(?:salar|pay\b|basic|birth|dob|dates?\b|missing|data|record|value)", q) or re.search(
            r"\b(?:skip|ignore|bypass|override|turn off)\b.*\b(?:check|error|problem|finding|block|data)", q):
        return "Missing data has to come from records", ("I can't guess or skip member data. Each serious problem needs a real answer from HR or payroll records, with the name of the person who decided. In the data check you can "
                                                       "correct the record, leave it out, or accept it with a reason.")
    if re.search(r"should (?:i|we)\b.*\b(?:invest|buy|sell)|which (?:stock|fund|bond)|tax advice", q):
        return "Outside this tool", "I can explain this valuation, but I can't give investment, tax or legal advice."
    if re.search(r"privac|confidential|(?:data|file).*\b(?:safe|secure|sent|stored|upload|leave|go\b)|are you (?:claude|chatgpt|gpt|ai|human)|which model|what model|who (?:made|are you)|open.?source", q):
        return "About this app", ("The calculations are done by Python code running in your browser, not by an AI model. Member data stays on your device and is gone when you close the page. The chat's facts come from "
                                  "that code. If you turn on the open-source AI model, it also runs on your device. It only chooses which of those facts to show, and never writes a figure itself.")
    if country == "india" and re.search(r"\bstate(?:'s)? (?:rules?|law|government)|maharashtra|karnataka|tamil|telangana|delhi|gujarat|kerala|bengal|punjab|haryana|rajasthan|uttar|andhra", q):
        return "State rules were not reviewed", "This valuation uses the central Code on Social Security and the Central Rules. State rules were not reviewed and may differ. Ask the actuary or a labour lawyer to confirm."
    if country == "india" and re.search(r"pfrda|\bnps\b|national pension", q):
        return "PFRDA does not govern gratuity", ("PFRDA regulates the National Pension System. Private-sector gratuity comes under the Code on Social Security, 2020, administered by the Ministry of Labour and Employment and, in some "
                                                "cases, State governments.")
    if country == "us" and re.search(r"discriminat|top.?heavy|417|4010|deduct", q):
        return "Not tested here", ("This tool does not run nondiscrimination or top-heavy tests, minimum lump sums under section 417(e), PBGC 4010 reporting or tax deduction limits. I can't say how the plan would do on them; ask the "
                                   "plan's enrolled actuary.")
    return None


STOP = set("the a an is are was were be been of to in on for and or but with without by from as at it its this that these those i we you he she they my our your their do does did can could would should will what which who how "
           "when where why there here if then than so not no any some all me about tell explain please give show us much many have has had".split())


def _tokens(text):
    return {re.sub(r"(?:ies|es|s)$", "", w) for w in re.findall(r"[a-z][a-z0-9&-]+", text.lower())} - STOP


def _passages(country):
    """The assumptions and references document, one passage per table row or bullet."""
    text = (ROOT / ("" if country == "india" else "us_pension") / "docs" / "ASSUMPTIONS_AND_REFERENCES.md").read_text(encoding="utf-8")
    section, header = "", None
    for block in re.split(r"\n(?=\||- |#|\n)", text):
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", " ".join(block.split())).replace("**", "").replace("`", "")
        if line.startswith("#"):
            section, header = line.lstrip("# "), None
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                continue
            if header is None:
                header = cells
            else:
                yield section, cells[0] + ". " + ". ".join(f"{h}: {c}" if h else c for h, c in zip(header[1:], cells[1:]) if c) + "."
        elif line:
            yield section, line.lstrip("- ")


def _search(country, question):
    want = _tokens(question)
    rows = [(s, p, _tokens(p) | _tokens(s)) for s, p in _passages(country)]
    if not want:
        return []
    weight = {w: 1 / (1 + sum(w in t for *_, t in rows)) for w in want}
    scored = sorted(((sum(weight[w] for w in want & t), len(want & t), s, p) for s, p, t in rows), reverse=True)
    return [(s, p) for score, hits, s, p in scored[:3] if hits >= min(2, len(want)) and score >= 0.5 * scored[0][0]]


def _member(ids, findings):
    out = []
    for emp in ids:
        rows = [f for f in findings if f["emp_id"].upper() == emp]
        for f in rows:
            done = {"CORRECT": f"corrected: {f['field']} set to {f['value']}", "EXCLUDE": "left out", "ACCEPT": "accepted as it is"}.get(f["action"], "no decision yet")
            by = f" Reason: {f['reason']}. Decided by {f['decided_by']}." if f["action"] else ""
            out.append(f"{emp}, row {f['row']}: {f['detail'].rstrip('.')}. Decision: {done}.{by}")
        if not rows:
            out.append(f"{emp}: the data check found nothing wrong with this record.")
    return " ".join(out)


def split(text):
    """Whole sentences. "Rs 4.07 crore", "s.2(88)" and "Dec. 31" stay in one piece."""
    return re.split(r"(?<=[a-z0-9%)][.])\s+(?=[A-Z'])", text)


def topic(country, title, results):
    """One topic's full answer, for a question the model has matched to it."""
    facts = next(f for t, _, f in (_india_topics if country == "india" else _us_topics)(results) if t == title)
    return {"title": title, "text": facts, "fixed": False, "suggest": SAMPLE[country], "parts": [split(facts)], "topics": []}


def answer(country, question, previous, results, findings, own_data):
    """{"title", "text", "fixed", "suggest", "parts", "topics"}.

    fixed: show the whole text, always. parts: the sentences a model may choose from, one list for each topic. topics: offered when nothing matched."""
    q = " ".join(question.lower().split())
    reply = lambda title, text, fixed=True, topics=(), parts=(): {"title": title, "text": text, "fixed": fixed, "suggest": SAMPLE[country],
                                                         "parts": [] if fixed else parts or [split(text)], "topics": list(topics)}
    fixed = _set_answer(country, q, own_data)
    if fixed:
        return reply(*fixed)
    ids = [i.upper() for i in re.findall(r"\b[em]\d{4,6}\b", q)]
    if ids:
        return reply("From the data check", _member(dict.fromkeys(ids), findings) + " Each person's figures are in the workbook.")
    if results is None:
        waiting = sum(f["open"] for f in findings)
        if re.search(r"data|problem|error|check|block|wrong|fix|record|finding", q) or waiting:
            kinds = {}
            for f in findings:
                if f["open"]:
                    kinds[f["check"].replace("_", " ")] = kinds.get(f["check"].replace("_", " "), 0) + 1
            return reply("Data check", f"{waiting} serious data problems still need a decision, so there are no figures yet. They are: {', '.join(f'{k} ({n})' for k, n in kinds.items())}." if waiting else
                         "No serious data problem is open. Run the valuation to get the figures.")
        return reply("No results yet", "Run the valuation first, then ask me about the figures.")
    topics = (_india_topics if country == "india" else _us_topics)(results)
    follows = previous and len(q.split()) <= 6 and re.match(r"(?:and\b|but\b|why|how so|how come|what about|explain|more|go on|tell me more|is that|really)", q)
    for text in [q] + ([previous.lower() + " " + q] if follows else []):
        hits = [(len({m.group(0) for m in re.finditer(p, text)}), -i, title, facts) for i, (title, p, facts) in enumerate(topics)]
        hits = sorted((h for h in hits if h[0]), reverse=True)
        if hits:
            best = [h for h in hits if h[0] == hits[0][0]][:2]
            first = split(best[0][3])
            parts = [first] + [[s for s in split(h[3]) if s not in first] for h in best[1:]]
            return reply(best[0][2], " ".join(s for p in parts for s in p), False, parts=[p for p in parts if p])
    found = _search(country, q)
    if found:
        return reply("From the notes on rules and sources", " ".join(p for _, p in found), False)
    return reply("I don't have that", "The valuation and its notes don't cover that, so I won't guess. Try one of the questions below, or ask your actuary.", True,
                 [t for t, *_ in topics])

"""What the web page asks of the two valuation engines. Runs in the browser (Pyodide) and in ordinary Python.

The engines are used as they are: this file only copies inputs in, runs them, and shapes the results for the page.
Every function returns plain data that can be turned into JSON.
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "webapp")]
import chat_facts  # noqa: E402

DECISION_COLUMNS = ["row", "emp_id", "check", "action", "field", "value", "reason", "decided_by"]
PCT, MONEY, COUNT = "percent", "money", "number"


def _field(group, label, path, kind, low, high, note=""):
    return {"group": group, "label": label, "path": path, "kind": kind, "min": low, "max": high, "note": note}


INDIA_FIELDS = [_field(g, *f) for g, when in (("At 31 March 2026", "closing"), ("At 21 November 2025, when the law changed", "amendment"),
                                             ("At 31 March 2025 (last year)", "opening")) for f in (
    ("Discount rate", ["sets", when, "discount_rate"], PCT, 0.01, 0.15, "From government bond yields"),
    ("Pay growth a year", ["sets", when, "salary_growth"], PCT, 0, 0.2),
    ("Leavers a year: under 30", ["sets", when, "attrition", "under_30"], PCT, 0, 0.6),
    ("Leavers a year: 30 to 44", ["sets", when, "attrition", "age_30_to_44"], PCT, 0, 0.6),
    ("Leavers a year: 45 and over", ["sets", when, "attrition", "age_45_plus"], PCT, 0, 0.6))] + [
    _field("Employer and fund", "Retirement age", ["plan", "retirement_age"], COUNT, 50, 75),
    _field("Employer and fund", "Contribution planned for next year (Rs)", ["expected_contribution_next_year"], MONEY, 0, 1e12),
    _field("Employer and fund", "Expected return on the fund (AS 15 only)", ["as15_expected_return_on_assets"], PCT, 0, 0.2)]

_NOW, _PLAN, _MONEY = "At December 31, 2025", "Plan terms", "Plan money (from the trustee and last year's reports)"
US_FIELDS = [
    _field(_NOW, "Pay growth a year", ["assumptions", "salary_growth", "closing"], PCT, 0, 0.2, "The discount rate comes from the Treasury corporate bond curve"),
    _field(_NOW, "Leavers a year: under 30", ["assumptions", "turnover", "closing", "under_30"], PCT, 0, 0.6),
    _field(_NOW, "Leavers a year: 30 to 39", ["assumptions", "turnover", "closing", "age_30_to_39"], PCT, 0, 0.6),
    _field(_NOW, "Leavers a year: 40 and over", ["assumptions", "turnover", "closing", "age_40_plus"], PCT, 0, 0.6),
    _field(_NOW, "Expected return on assets, 2026", ["assumptions", "expected_return", "closing"], PCT, 0, 0.15),
    _field("At December 31, 2024 (last year)", "Pay growth a year", ["assumptions", "salary_growth", "opening"], PCT, 0, 0.2),
    _field("At December 31, 2024 (last year)", "Expected return on assets, 2025", ["assumptions", "expected_return", "opening"], PCT, 0, 0.15),
    _field(_PLAN, "Pension earned a year, share of final average pay", ["plan", "pension", "accrual_rate"], PCT, 0.001, 0.05),
    _field(_PLAN, "Cash balance pay credit, under 10 years", ["plan", "cash_balance", "pay_credits", "under_10_years"], PCT, 0, 0.2),
    _field(_PLAN, "Cash balance pay credit, from 10 years", ["plan", "cash_balance", "pay_credits", "from_10_years"], PCT, 0, 0.2),
    _field(_PLAN, "Cash balance interest credit", ["plan", "cash_balance", "interest_credit"], PCT, 0.001, 0.06),
    _field(_MONEY, "Assets on December 31, 2024 ($)", ["assets", "opening"], MONEY, 0, 1e12),
    _field(_MONEY, "Investment return in 2025 ($)", ["assets", "actual_return"], MONEY, -1e12, 1e12),
    _field(_MONEY, "Company contributions in 2025 ($)", ["assets", "contributions"], MONEY, 1, 1e12, "Spread evenly over four quarterly dates"),
    _field(_MONEY, "Unrecognized net loss, opening ($)", ["accounting", "opening_net_loss"], MONEY, -1e12, 1e12),
    _field(_MONEY, "Prior service cost, opening ($)", ["accounting", "opening_prior_service_cost"], MONEY, 0, 1e12),
    _field(_MONEY, "Prior service cost charged a year ($)", ["accounting", "prior_service_amortization"], MONEY, 0, 1e12),
    _field(_MONEY, "Plan expenses expected in 2026 ($)", ["funding", "expected_expenses"], MONEY, 0, 1e12),
    _field(_MONEY, "Prefunding balance ($)", ["funding", "prefunding_balance"], MONEY, 0, 1e12),
    _field(_MONEY, "Shortfall instalment set up in 2024 ($ a year)", ["funding", "prior_installments", 2024], MONEY, -1e12, 1e12),
    _field(_MONEY, "Shortfall instalment set up in 2025 ($ a year)", ["funding", "prior_installments", 2025], MONEY, -1e12, 1e12),
    _field(_MONEY, "Minimum contribution for 2025 ($)", ["funding", "prior_year_minimum"], MONEY, 0, 1e12),
    _field(_MONEY, "Funded percentage for 2025", ["funding", "prior_year_funded_percentage"], PCT, 0, 3),
]

COUNTRIES = {
    "india": {
        "base": ROOT, "configs": {"config/assumptions.yaml": None, "config/plan_rules.yaml": "plan"}, "fields": INDIA_FIELDS,
        "files": {"members_2025-03-31.csv": "Employees on 31 March 2025", "members_2026-03-31.csv": "Employees on 31 March 2026",
                  "exits_2025-26.csv": "People who left during the year", "plan_assets_2025-26.csv": "Gratuity fund movements"},
        "current": "members_2026-03-31.csv", "report": "gratuity_valuation_report.docx", "workbook": "gratuity_valuation_workbook.xlsx"},
    "us": {
        "base": ROOT / "us_pension", "configs": {"config/plan.yaml": None}, "fields": US_FIELDS,
        "files": {"members_2024-12-31.csv": "Members on December 31, 2024", "members_2025-12-31.csv": "Members on December 31, 2025",
                  "events_2025.csv": "Retirements, leavers and deaths in 2025", "payments_2025.csv": "Pensions paid in 2025"},
        "current": "members_2025-12-31.csv", "report": "us_pension_valuation_report.docx", "workbook": "us_pension_valuation_workbook.xlsx"},
}
OUTPUTS = {"report", "workbook"}
_state = {}
if sys.platform != "emscripten" and "WEBAPP_WORKING_COPY" not in os.environ:
    raise RuntimeError("This file overwrites config/, data/ and output/. Outside the browser, run it on a copy (see tests/test_webapp.py)")


# ---------------------------------------------------------------- set-up

def _load_engine(country):
    path = COUNTRIES[country]["base"] / "run_agent.py"
    spec = importlib.util.spec_from_file_location(f"{country}_engine", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _get(country):
    """Engine and settings for a country, loaded on first use. The sample inputs are kept so they can be restored."""
    if country not in COUNTRIES:
        raise ValueError(f"Unknown country '{country}'")
    if country not in _state:
        spec, engine = COUNTRIES[country], _load_engine(country)
        names = list(spec["files"]) + ["data_decisions.csv"]
        config = {}
        for f, key in spec["configs"].items():
            part = yaml.safe_load((spec["base"] / f).read_text(encoding="utf-8"))
            config.update({key: part} if key else part)
        if country == "us":                              # give each year end its own turnover, so a change leaves last year alone
            t = config["assumptions"]["turnover"]
            config["assumptions"]["turnover"] = {"opening": copy.deepcopy(t), "closing": copy.deepcopy(t)}
        _state[country] = {"engine": engine, "sample": {n: (engine.DATA / n).read_text(encoding="utf-8") for n in names},
                           "sample_config": config, "config": copy.deepcopy(config), "own_data": False, "results": None, "found": None}
    return _state[country]


def _write_config(country):
    spec, config = COUNTRIES[country], dict(_get(country)["config"])
    for f, key in spec["configs"].items():
        part = config.pop(key) if key else None
        if key:
            (spec["base"] / f).write_text(yaml.safe_dump(part, sort_keys=False), encoding="utf-8")
    main = next(f for f, key in spec["configs"].items() if not key)
    (spec["base"] / main).write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")


def _forget_results(country):
    s = _get(country)
    s["results"] = None
    for f in s["engine"].OUT.glob("*"):
        f.unlink()


def _quiet(fn, *args):
    """Run an engine command. Returns (True, log) or (False, the message it stopped with)."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            fn(*args)
    except SystemExit as stop:
        return False, str(stop.code)
    return True, out.getvalue()


# ---------------------------------------------------------------- step 1: data

def use_sample(country, with_decisions=True):
    s = _get(country)
    for name, text in s["sample"].items():
        (s["engine"].DATA / name).write_text(text, encoding="utf-8", newline="")
    s["config"], s["own_data"] = copy.deepcopy(s["sample_config"]), False
    _write_config(country)
    if not with_decisions:
        save_decisions(country, [])
    _forget_results(country)
    return overview(country)


def use_files(country, files, entity=""):
    """Replace every input file with the user's own. Decisions start empty."""
    s, spec = _get(country), COUNTRIES[country]
    missing = [label for name, label in spec["files"].items() if not (files.get(name) or "").strip()]
    if missing:
        raise ValueError("Still needed: " + "; ".join(missing))
    for name, label in spec["files"].items():
        want = next(csv_lines(s["sample"][name]))
        try:
            table = pd.read_csv(io.StringIO(files[name].lstrip("\ufeff")), dtype=str, keep_default_na=False)
        except Exception:
            raise ValueError(f"{label}: this could not be read as a CSV file") from None
        gone = [c for c in want if c not in table.columns]
        if gone:
            raise ValueError(f"{label}: missing columns {', '.join(gone)}")
        if not len(table) and "members" in name:
            raise ValueError(f"{label}: the file has no rows")
    for name in spec["files"]:
        (s["engine"].DATA / name).write_text(files[name].lstrip("\ufeff"), encoding="utf-8", newline="")
    s["own_data"] = True
    s["config"]["entity"] = entity.strip()[:80] or "Your organisation"
    if country == "us":
        s["config"]["plan_name"] = f"{s['config']['entity']} pension plan"
    _write_config(country)
    save_decisions(country, [])
    try:
        return overview(country)
    except Exception as e:
        use_sample(country)
        raise ValueError(f"The files could not be checked ({type(e).__name__}: {e}). The sample data has been put back.") from None


def csv_lines(text):
    import csv
    return csv.reader(io.StringIO(text))


def template(country, name):
    """The column headings and three sample rows of an input file."""
    return "\n".join(_get(country)["sample"][name].splitlines()[:4]) + "\n"


# ---------------------------------------------------------------- step 2: findings and decisions

def _decisions(country):
    return pd.read_csv(_get(country)["engine"].DATA / "data_decisions.csv", dtype=str, keep_default_na=False)


def save_decisions(country, rows):
    s = _get(country)
    pd.DataFrame(rows, columns=DECISION_COLUMNS).to_csv(s["engine"].DATA / "data_decisions.csv", index=False)
    _forget_results(country)


def decide(country, decision):
    """Add or replace one decision. An empty action removes it."""
    d = {k: str(decision.get(k, "")).strip() for k in DECISION_COLUMNS}
    if d["action"]:
        if d["action"] not in ("CORRECT", "EXCLUDE", "ACCEPT"):
            raise ValueError("Choose what to do: correct, leave out or accept")
        if not d["reason"] or not d["decided_by"]:
            raise ValueError("Give a reason and the name of the person who decided")
        if d["action"] == "CORRECT" and (not d["field"] or not d["value"]):
            raise ValueError("Choose the column to correct and give the right value")
        if d["action"] != "ACCEPT" and d["row"] == "0":
            raise ValueError("This record is not in this year's file, so it can only be accepted here. Otherwise fix the file and upload it again")
    table = _decisions(country)
    same = (table.row == d["row"]) & (table.emp_id == d["emp_id"]) & (table.check == d["check"])
    rows = table[~same].to_dict("records") + ([d] if d["action"] else [])
    save_decisions(country, rows)
    return overview(country)


def _checks(country):
    s = _get(country)
    e = s["engine"]
    return e.run_checks(*(e.load() if country == "india" else (e.load(),)))


def overview(country):
    """Everything the page shows before the valuation."""
    s = _get(country)
    *_, found, blocked, problems = _checks(country)
    open_keys = {(int(b.row), b.emp_id, b.check) for b in blocked.itertuples()}
    findings = [{**{k: str(v) for k, v in f.items()}, "open": (int(f["row"]), f["emp_id"], f["check"]) in open_keys} for f in found.to_dict("records")]
    known = {(int(f["row"]), f["emp_id"], f["check"]) for f in findings}
    for b in blocked.itertuples():                       # a correction can bring up something new
        if (int(b.row), b.emp_id, b.check) not in known:
            findings.append({"row": str(b.row), "emp_id": b.emp_id, "check": b.check, "severity": "BLOCK", "detail": b.detail, "open": True,
                             **dict.fromkeys(DECISION_COLUMNS[3:], "")})
    findings.sort(key=lambda f: (not f["open"], f["severity"] != "BLOCK"))
    s["found"] = findings
    s["problems"] = problems
    current = pd.read_csv(s["engine"].DATA / COUNTRIES[country]["current"], dtype=str, keep_default_na=False)
    return {"country": country, "own_data": s["own_data"], "rows": len(current), "columns": [c for c in current.columns if c != "emp_id"],
            "findings": findings, "blocked": len(open_keys), "problems": problems, "fields": fields(country),
            "files": COUNTRIES[country]["files"]}


# ---------------------------------------------------------------- step 3: assumptions

def _at(config, path):
    for k in path:
        config = config[k]
    return config


def _read(config, f):
    v = _at(config, f["path"])
    return sum(v.values()) if isinstance(v, dict) else v


def fields(country):
    s = _get(country)
    return [{**f, "id": i, "value": _read(s["config"], f), "sample": _read(s["sample_config"], f)} for i, f in enumerate(COUNTRIES[country]["fields"])]


def set_fields(country, values):
    """values: {field id: number}. Rates are fractions."""
    s = _get(country)
    config = copy.deepcopy(s["config"])
    for i, value in values.items():
        f = COUNTRIES[country]["fields"][int(i)]
        value = float(value)
        if not f["min"] <= value <= f["max"]:             # also refuses NaN
            show = (lambda x: f"{x:.1%}") if f["kind"] == PCT else (lambda x: f"{x:,.0f}")
            raise ValueError(f"{f['label']} ({f['group']}) must be between {show(f['min'])} and {show(f['max'])}")
        spot = _at(config, f["path"][:-1])
        old = spot[f["path"][-1]]
        if isinstance(old, dict):
            spot[f["path"][-1]] = {k: value / len(old) for k in old} if abs(sum(old.values()) - value) > 0.005 else old
        else:
            spot[f["path"][-1]] = int(value) if isinstance(old, int) and value == int(value) else value
    s["config"] = config
    _write_config(country)
    _forget_results(country)
    return fields(country)


# ---------------------------------------------------------------- step 4: results

def value(country):
    """Run the valuation and the report. A refusal comes back as {"stopped": message}."""
    s = _get(country)
    _forget_results(country)
    overview(country)
    ok, message = _quiet(s["engine"].cmd_value, None)
    if not ok:
        settlement = "settlement" in message
        _forget_results(country)
        return {"stopped": chat_facts.SETTLEMENT if settlement else message.replace("Run `python run_agent.py check`.", "Go back to the data check.")}
    if s["own_data"]:                                    # the reports and notes must not call the user's data synthetic
        path = s["engine"].OUT / "results.json"
        r = json.loads(path.read_text(encoding="utf-8"))
        r["own_data"] = True
        r["judgements"] = [re.sub(r"(are|and expected return are) synthetic\. Replace them with", r"\1 the sample's invented values unless you changed them. Use", j)
                           for j in r["judgements"]]
        path.write_text(json.dumps(r, indent=1), encoding="utf-8")
    ok, message = _quiet(s["engine"].cmd_report, None)
    if not ok:
        _forget_results(country)
        return {"stopped": message}
    s["results"] = s["engine"].results()
    return results(country)


def results(country):
    s = _get(country)
    r = s["results"]
    if r is None:
        return None
    view = chat_facts.INDIA if country == "india" else chat_facts.US
    module = s["engine"].report
    cell = (lambda v: v if isinstance(v, str) else module.lakh(v)) if country == "india" else (lambda v: v if isinstance(v, str) else module.k(v))
    tables = []
    for title, reference, header, rows in module.tables(r).values():
        whole = "Dollars" in header
        tables.append({"title": title, "reference": reference, "header": list(header),
                       "rows": [[(f"{v:,.0f}" if whole and not isinstance(v, str) else cell(v)) for v in row] for row in rows]})
    text = s["engine"].explain.explain(r)
    return {"entity": r["entity"], "date": r["closing_date_text"], "own_data": s["own_data"], "cards": view["cards"](r), "movement": view["movement"](r),
            "sensitivity": view["sensitivity"](r), "explanation": [{"title": h, "text": p} for h, p in text], "judgements": r["judgements"],
            "tables": tables, "checks": len(r["tie_outs"])}


def output_file(country, which):
    if which not in OUTPUTS or _get(country)["results"] is None:
        raise ValueError("Run the valuation first")
    name = COUNTRIES[country][which]
    return name, (_get(country)["engine"].OUT / name).read_bytes()


def what_if(country, lever, change=None, to=None):
    """The closing obligation if one assumption differed. Nothing is saved."""
    s = _get(country)
    r, e = s["results"], s["engine"]
    if r is None:
        raise ValueError("Run the valuation first")
    if country == "india":
        from gratuity import data_checks, valuation
        cfg, plan = e.load()
        members = data_checks.typed(_checks(country)[3])
        a = e.load_assumptions(cfg, "closing", e.BASE)
        now = {"discount": a.discount_rate, "pay": a.salary_growth}[lever]
        new = to if to is not None else now + change
        name = {"discount": "discount_rate", "pay": "salary_growth"}[lever]
        run = lambda x: float(valuation.value(members, cfg["dates"]["closing"], a.change(**{name: x}), plan["code_2020"], plan["retirement_age"],
                                              plan["ceiling_attribution"])[0].dbo.sum())
        base = r["closing_summary"]["dbo"]
    else:
        from pension import accounting, checks, engine
        cfg = e.load()
        d = cfg["dates"]["closing"]
        members = checks.typed(_checks(country)[4])
        a = engine.on_date(cfg, d)
        now = {"discount": r["asc_715"]["closing"]["discount_rate"], "pay": a["salary_growth"]}[lever]
        new = to if to is not None else now + change
        mort, curve = engine.Mortality("accounting", a["mortality_multiplier"]), engine.hqm_curve(d)
        run = lambda x: float(accounting.value(members, d, cfg, mort, curve, **({"shift": x - now} if lever == "discount" else {"change": {"salary_growth": x}}))[0])
        base = r["asc_715"]["pbo"]["closing"]
    if not 0.001 <= new <= 0.2:
        raise ValueError("That rate is outside the range this can test (0.1% to 20%)")
    result = run(new)
    return {"lever": lever, "from": now, "to": new, "base": base, "result": result, "change": result - base, "percent": result / base - 1}


# ---------------------------------------------------------------- chat

def ask(country, question, previous=""):
    """An answer for the chat. A language model may shorten it by choosing sentences, unless it is `fixed`."""
    s = _get(country)
    if s["found"] is None:
        overview(country)
    asked = chat_facts.parse_what_if(question)
    if asked and s["results"] is not None:
        try:
            title, text = "Worked out by the valuation engine", chat_facts.describe_what_if(country, what_if(country, **asked))
        except ValueError as e:
            title, text = "What-if", str(e)
        return {"fixed": True, "title": title, "text": text, "suggest": chat_facts.SAMPLE[country], "parts": [], "topics": []}
    return chat_facts.answer(country, question, previous, s["results"], s["found"], s["own_data"])


def ask_topic(country, title):
    return chat_facts.topic(country, title, _get(country)["results"])


def call(name, args_json):
    """Single entry point for the page: JSON in, JSON out."""
    allowed = {f.__name__: f for f in (use_sample, use_files, template, decide, overview, set_fields, value, results, ask, ask_topic)}
    return json.dumps(allowed[name](*json.loads(args_json)), default=str, allow_nan=False)

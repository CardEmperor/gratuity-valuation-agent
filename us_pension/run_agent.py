"""US pension valuation agent: ASC 715, minimum funding and PBGC premiums for one plan.

    python run_agent.py generate      make the synthetic census, events and payments
    python run_agent.py check         check member data; list what blocks the valuation
    python run_agent.py value         value the plan (refuses while anything is blocked)
    python run_agent.py report        write the Word report and Excel workbook
    python run_agent.py verify FILE   check that every number in a text comes from the results
    python run_agent.py status        is this valuation a draft, approved, rejected or stale?
    python run_agent.py signoff       the actuary's decision (a person, at a terminal)
    python run_agent.py all           check, value and report
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

BASE = Path(__file__).resolve().parent
sys.path[:0] = [str(BASE), str(BASE.parent)]              # the data gate and sign-off are shared with the gratuity engine

from gratuity import data_checks as gate  # noqa: E402
from gratuity import signoff  # noqa: E402
from pension import accounting, checks, engine, explain, funding, report, synthetic  # noqa: E402

DATA, OUT, CONFIG = BASE / "data" / "synthetic", BASE / "output", BASE / "config" / "plan.yaml"
INPUTS = ["members_2024-12-31.csv", "members_2025-12-31.csv", "events_2025.csv", "payments_2025.csv", "data_decisions.csv"]
COLS = ["row", "emp_id", "check", "action", "field", "value", "reason", "decided_by"]
CREDENTIAL = "Enrolled Actuary number (or other professional credential)"


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def load():
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def signed_files():
    return ([OUT / f for f in ("results.json", "member_results.csv", "data_findings.csv")] + [DATA / f for f in INPUTS]
            + [CONFIG] + sorted((BASE / "data" / "reference").glob("*.csv")))


def run_checks(cfg):
    d = cfg["dates"]
    opening, raw = (gate.read_census(DATA / f, checks.COLUMNS) for f in INPUTS[:2])
    events, payments = pd.read_csv(DATA / INPUTS[2]), pd.read_csv(DATA / INPUTS[3])
    events.insert(0, "row", range(2, len(events) + 2))
    path = DATA / INPUTS[4]
    decisions = pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() else pd.DataFrame(columns=COLS)

    def check(census):
        return checks.check(census, opening, events, payments, cfg, d["closing"], d["opening"])

    found = check(raw)
    fixed, problems = gate.apply_decisions(raw, decisions, checks.COLUMNS)
    blocked = gate.unresolved(check(fixed), decisions)
    nothing = pd.DataFrame(columns=events.columns), pd.DataFrame(columns=payments.columns)
    last = checks.check(opening, opening.iloc[:0], *nothing, cfg, d["opening"], d["opening"])
    last = last[last.severity == "BLOCK"]
    if len(last):
        problems.append(f"last year's census has {len(last)} blocking errors, e.g. {last.emp_id.iat[0]}: {last.detail.iat[0]}")
    found = found.merge(decisions[COLS].assign(row=decisions.row.astype(int)), "left", ["row", "emp_id", "check"]).fillna("")
    return opening, raw, events, payments, fixed, found, blocked, problems


def cmd_generate(_):
    log(f"Synthetic data written to {DATA}: {synthetic.generate(DATA, load())}")


def cmd_check(_):
    _, raw, _, _, _, found, blocked, problems = run_checks(load())
    OUT.mkdir(exist_ok=True)
    found.to_csv(OUT / "data_findings.csv", index=False)
    log(f"{len(raw):,} rows checked: {(found.severity == 'BLOCK').sum()} blocking findings, "
        f"{(found.severity == 'QUERY').sum()} queries (output/data_findings.csv)")
    for p in problems:
        log(f"  decision not usable: {p}")
    for b in blocked.itertuples():
        log(f"  STILL BLOCKED row {b.row} {b.emp_id} {b.check}: {b.detail}")
    if len(blocked) or problems:
        log("Record a decision for each in data_decisions.csv, then run check again.")
        sys.exit(2)
    log("Nothing is blocking the valuation.")


def judgements(cfg, a, f, b, open_queries):
    rate, s = a["closing"]["discount_rate"], a["settlement"]
    out = [
        f"Discount rate {rate:.2%}: the single rate equal to discounting on the Treasury HQM curve at year end. Confirm that the HQM "
        "universe suits this plan, or use a bond model or another high-quality curve.",
        "Pay growth, turnover, retirement, marriage and expected return are synthetic. Replace them with an experience study and the "
        "plan's own investment policy.",
        "Mortality: Pri-2012 with Scale MP-2021, both published by the SOA. Consider collar, benefit size and plan experience.",
        "Cash balance members are valued by the traditional unit credit method, because the 4.5% interest credit is fixed. "
        "A market-based credit would need this reviewed.",
        f"Funding uses the January 2026 segment rates, the default month. Without the legal corridor the funding target would be "
        f"${f['target_without_corridor']:,.0f} instead of ${f['funding_target']:,.0f}.",
        "Assets are at market value for both accounting and funding. Smoothing is allowed but not used.",
        f"Settlement test: lump sums of ${s['lump_sums']:,.0f} against service plus interest cost of ${s['threshold']:,.0f}. "
        + ("Settlement accounting IS REQUIRED and is not built into this engine." if s["triggered"] else "No settlement charge arises."),
        "Members leaving before 55 are assumed to start their pension at 65. Disability and small lump-sum cash-outs are not modelled.",
        "Discrimination and top-heavy tests, 417(e) lump sums, PBGC 4010 reporting and tax deduction limits are outside this engine.",
        f"{open_queries} data quer{'y is' if open_queries == 1 else 'ies are'} still open (listed in data_findings.csv).",
    ]
    if f["at_risk"]:
        out.insert(0, "Last year's funded percentage was under 80%: test for at-risk status, which this engine does not value.")
    if f["funded_percentage"] < 0.8:
        out.insert(0, f"Benefit restrictions: {f['restriction']}.")
    if b["cap_applies"]:
        out.append("The PBGC per-participant cap limits the variable premium.")
    return out


def cmd_value(_):
    cfg = load()
    opening, raw, events, payments, fixed, found, blocked, problems = run_checks(cfg)
    if len(blocked) or problems:
        sys.exit(f"Refused: {len(blocked)} blocking data findings are unresolved and {len(problems)} decisions are unusable. "
                 "Run `python run_agent.py check`.")
    d = cfg["dates"]
    o, c = checks.typed(opening), checks.typed(fixed)
    mult0, mult = (engine.on_date(cfg, d[k])["mortality_multiplier"] for k in ("opening", "closing"))
    mort, irs = engine.Mortality("accounting", mult), engine.Mortality("funding")
    mort0 = mort if mult0 == mult else engine.Mortality("accounting", mult0)
    log("Valuing both year ends on the HQM curve ...")
    a, flows = accounting.year(o, c, payments.amount.sum(), events.loc[events.event == "LUMP_SUM", "amount"].sum(), cfg, mort, mort0)
    log("Funding, PBGC premiums and sensitivities ...")
    f, b = funding.funding(c, a["assets"]["closing"], cfg, irs)
    contributions = 4 * f["quarterly"]
    a["expected_contributions"] = contributions
    accounting.finish_next_year(a, contributions, cfg)
    sens = accounting.sensitivities(c, cfg, mort, engine.Mortality("accounting", 0.9 * mult), a["pbo"]["closing"])
    disc = engine.hqm_curve(d["closing"])
    per = c[["emp_id", "status", "group", "sex"]].assign(
        pbo=engine.present_value(flows, disc),
        abo=engine.present_value(engine.project(c, d["closing"], cfg, mort, "ABO"), disc),
        funding_target=engine.present_value(engine.project(c, d["closing"], cfg, irs, "ABO"), engine.segments(cfg["funding"]["segment_rates"])))
    queries = found[found.severity == "QUERY"]
    removed = set(found.row[found.action == "EXCLUDE"])
    still_open = queries[~queries.row.isin(removed) & (queries.action == "")]
    ties = accounting.tie_outs(a, per.pbo.sum(), sum(cfg["assets"]["contributions"].values()))
    ties.append({"check": "Member results add up to the funding target", "difference": per.funding_target.sum() - f["funding_target"],
                 "ok": bool(abs(per.funding_target.sum() - f["funding_target"]) < 1)})
    groups = per.groupby(["status", "group"]).agg(members=("pbo", "size"), pbo=("pbo", "sum"), abo=("abo", "sum")).reset_index()
    results = {
        "entity": cfg["entity"], "plan_name": cfg["plan_name"], "closing_date": str(d["closing"]), "opening_date": str(d["opening"]),
        "closing_date_text": f"{pd.Timestamp(d['closing']):%B} {d['closing'].day}, {d['closing'].year}",
        "data": {"rows_received": len(raw), "blocking": int((found.severity == "BLOCK").sum()), "queries": len(queries),
                 "queries_open": len(still_open), "corrected": int((found.action == "CORRECT").sum()),
                 "excluded": int((found.action == "EXCLUDE").sum()), "accepted": int((found.action == "ACCEPT").sum())},
        "groups": groups.to_dict("records"), "config": cfg, "asc_715": a, "funding": f, "pbgc": b, "sensitivities": sens,
        "tie_outs": ties, "judgements": judgements(cfg, a, f, b, len(still_open)),
    }
    OUT.mkdir(exist_ok=True)
    found.to_csv(OUT / "data_findings.csv", index=False)
    per.round(2).to_csv(OUT / "member_results.csv", index=False)
    (OUT / "results.json").write_text(json.dumps(results, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x)), encoding="utf-8")
    failed = [t["check"] for t in ties if not t["ok"]]
    if failed:
        sys.exit(f"The tables do not reconcile: {failed}")
    log(f"PBO ${a['pbo']['closing']:,.0f}, assets ${a['assets']['closing']:,.0f}, minimum contribution ${f['minimum']:,.0f}; "
        f"all {len(ties)} reconciliations agree")
    if a["settlement"]["triggered"]:
        sys.exit("Stopped: lump sums passed the settlement threshold, and settlement accounting is not built. The pension cost is incomplete.")


def results():
    f = OUT / "results.json"
    if not f.exists():
        sys.exit("No valuation yet. Run `python run_agent.py value`.")
    return json.loads(f.read_text(encoding="utf-8"))


def cmd_report(_):
    r = results()
    if r["asc_715"]["settlement"]["triggered"]:
        sys.exit("No report: settlement accounting is required and is not built.")
    text = explain.explain(r)
    bad = explain.untraced_numbers(" ".join(p for _, p in text), r)
    if bad:
        sys.exit(f"The explanation has numbers that are not in the results: {bad}")
    s = signoff.status(OUT, signed_files())
    (OUT / "explanation.md").write_text("\n\n".join(f"## {h}\n\n{p}" for h, p in text) + "\n", encoding="utf-8")
    report.write_word(OUT / "us_pension_valuation_report.docx", r, text, s)
    report.write_excel(OUT / "us_pension_valuation_workbook.xlsx", r, OUT, s)
    log(f"Report and workbook written to {OUT} (status: {s['status']})")


def cmd_verify(args):
    bad = explain.untraced_numbers(Path(args.file).read_text(encoding="utf-8"), results())
    if bad:
        sys.exit(f"Not in the results: {bad}")
    log("Every number in the text comes from the results.")


def cmd_status(_):
    print(json.dumps(signoff.status(OUT, signed_files()), indent=2))


def cmd_signoff(args):
    s = signoff.sign_interactively(OUT, signed_files(), results(), CREDENTIAL)
    log(f"Recorded: {s['status']} by {s['name']}")
    cmd_report(args)


def cmd_all(args):
    cmd_check(args)
    cmd_value(args)
    cmd_report(args)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=[k[4:] for k in list(globals()) if k.startswith("cmd_")])
    p.add_argument("file", nargs="?", help="text file for `verify`")
    a = p.parse_args()
    if a.command == "verify" and not a.file:
        p.error("verify needs a file")
    globals()["cmd_" + a.command](a)

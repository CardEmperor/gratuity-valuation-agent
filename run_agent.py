"""Gratuity valuation agent: command line used by a person or by the Claude Code agent.

    python run_agent.py generate      make the synthetic census, exits and fund data
    python run_agent.py check         check member data; list what blocks the valuation
    python run_agent.py value         value the obligation (refuses while anything is blocked)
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

from gratuity import data_checks as dc
from gratuity import disclosures, explain, report, signoff, synthetic
from gratuity.movement import movement
from gratuity.valuation import load_assumptions

BASE = Path(__file__).resolve().parent
DATA = BASE / "data" / "synthetic"
OUT = BASE / "output"
INPUTS = ["members_2025-03-31.csv", "members_2026-03-31.csv", "exits_2025-26.csv",
          "plan_assets_2025-26.csv", "data_decisions.csv"]


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def load():
    cfg = yaml.safe_load((BASE / "config" / "assumptions.yaml").read_text(encoding="utf-8"))
    plan = yaml.safe_load((BASE / "config" / "plan_rules.yaml").read_text(encoding="utf-8"))
    return cfg, plan


def signed_files():
    return ([OUT / "results.json", OUT / "member_results.csv", OUT / "data_findings.csv"]
            + [DATA / f for f in INPUTS]
            + [BASE / "config" / "assumptions.yaml", BASE / "config" / "plan_rules.yaml"])


def run_checks(cfg, plan):
    """Findings as received, the corrected census, and whatever still blocks the valuation."""
    d = cfg["dates"]
    opening, raw, exits = (dc.read_census(DATA / f) for f in INPUTS[:3])
    path = DATA / INPUTS[4]
    decisions = pd.read_csv(path, dtype=str, keep_default_na=False) if path.exists() else pd.DataFrame(
        columns=["row", "emp_id", "check", "action", "field", "value", "reason", "decided_by"])

    def check(census):
        return dc.check(census, opening, exits, d["closing"], d["opening"], plan["retirement_age"])

    found = pd.concat([check(raw), dc.check_exits(exits, plan["act_1972"], plan["code_2020"],
                                                  d["amendment"])], ignore_index=True)
    fixed, problems = dc.apply_decisions(raw, decisions)
    blocked = dc.unresolved(check(fixed), decisions)

    # Last year's census feeds the opening obligation, so it gets the self-contained checks too
    nobody = opening.iloc[:0]
    last_year = dc.check(opening, nobody, nobody.assign(exit_date="", gratuity_paid=""), d["opening"],
                         d["opening"], plan["retirement_age"])
    last_year = last_year[last_year.severity == "BLOCK"]
    if len(last_year):
        problems.append(f"last year's census has {len(last_year)} blocking errors, e.g. "
                        f"{last_year.emp_id.iat[0]}: {last_year.detail.iat[0]}")
    keep = ["row", "emp_id", "check", "action", "field", "value", "reason", "decided_by"]
    found = found.merge(decisions[keep].assign(row=decisions.row.astype(int)), "left",
                        ["row", "emp_id", "check"]).fillna("")
    return opening, raw, exits, fixed, found, blocked, problems


def cmd_generate(_):
    _, plan = load()
    log(f"Synthetic data written to {DATA}: {synthetic.generate(DATA, plan)}")


def cmd_check(_):
    cfg, plan = load()
    *_, raw, _, _, found, blocked, problems = run_checks(cfg, plan)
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


def cmd_value(_):
    cfg, plan = load()
    opening, raw, exits, fixed, found, blocked, problems = run_checks(cfg, plan)
    if len(blocked) or problems:
        sys.exit(f"Refused: {len(blocked)} blocking data findings are unresolved and {len(problems)} "
                 "decisions are unusable. Run `python run_agent.py check`.")
    d = cfg["dates"]
    sets = {k: load_assumptions(cfg, k, BASE) for k in cfg["sets"]}
    members, leavers = dc.typed(fixed), dc.typed(exits)
    assets = pd.read_csv(DATA / INPUTS[3])
    log("Valuing the opening, amendment and closing dates ...")
    mv = movement(dc.typed(opening), members, leavers, assets, sets, plan, d,
                  cfg["as15_expected_return_on_assets"])
    rules = plan["code_2020"]
    per_member, closing, maturity = disclosures.closing_valuation(members, d["closing"], sets["closing"],
                                                                  rules, plan)
    log("Running sensitivities ...")
    sens = disclosures.sensitivities(members, d["closing"], sets["closing"], rules, plan,
                                     cfg["sensitivities"], closing["dbo"])
    ind = disclosures.ind_as_19(mv, cfg["expected_contribution_next_year"])
    igaap = disclosures.as_15(mv)
    durations = {"opening": mv["opening_summary"]["duration"], "closing": closing["duration"]}
    rate = {k: disclosures.rate_check(cfg["sets"][k]["discount_rate"], durations[k], cfg["gsec_yields"][k],
                                      cfg["discount_rate_tolerance"]) for k in durations}
    queries = found[found.severity == "QUERY"]
    removed = set(found.row[found.action == "EXCLUDE"])
    still_open = queries[~queries.row.isin(removed) & (queries.action == "")]
    share = sens["judgements"][0]["percent"]
    judgements = [
        f"Special allowance: valued as the Ministry's FAQs say; the literal text of s.2(88) would change the "
        f"obligation by {share:+.1%}.",
        f"Discount rate {rate['closing']['rate']:.2%}: compared with a press-reported "
        f"{'/'.join(map(str, rate['closing']['bond_terms']))}-year bond yield of "
        f"{rate['closing']['bond_yield']:.2%}, while the plan's duration is {closing['duration']:.1f} years. "
        "Confirm against the FBIL curve.",
        "Attrition, pay growth, disability loading and retirement age are synthetic. Replace them with the "
        "employer's experience and policy.",
        "Vesting at exactly 5 years. Section 54 can treat 240 days' work in the fifth year as a full year.",
        "Fixed-term contracts are assumed not to be renewed.",
        "The 2026 Central Rules (8 May 2026) came after the valuation date; the one-year test for fixed-term "
        "staff is applied because the Code was in force from 21 November 2025. State rules may differ.",
        "Surplus: the fund exceeded the obligation at the start of the year, and is treated as fully recoverable. "
        "Confirm the asset ceiling (Ind AS 19 para 64, AS 15 para 59(b)) does not bite.",
        f"{len(still_open)} data queries are still open (listed in data_findings.csv).",
    ]
    judgements += [f"The {k} discount rate is {v['rate']:.2%}, more than the tolerance from the bond yield of "
                   f"{v['bond_yield']:.2%}." for k, v in rate.items() if not v["ok"]]
    results = {
        "entity": cfg["entity"], "opening_date": str(d["opening"]), "closing_date": str(d["closing"]),
        "closing_date_text": f"{pd.Timestamp(d['closing']):%d %B %Y}",
        "data": {"rows_received": len(raw), "blocking": int((found.severity == "BLOCK").sum()),
                 "queries": len(queries), "queries_open": len(still_open),
                 "corrected": int((found.action == "CORRECT").sum()),
                 "excluded": int((found.action == "EXCLUDE").sum()),
                 "accepted": int((found.action == "ACCEPT").sum()), "members_valued": len(members)},
        "assumptions": cfg["sets"], "sources": cfg["sources"], "plan": plan,
        "closing_summary": closing, "movement": mv, "ind_as_19": ind, "as_15": igaap,
        "sensitivities": sens, "maturity": maturity, "discount_rate_check": rate,
        "tie_outs": disclosures.tie_outs(mv, ind, igaap, per_member), "judgements": judgements,
    }
    OUT.mkdir(exist_ok=True)
    found.to_csv(OUT / "data_findings.csv", index=False)
    per_member.drop(columns="duration_sum").round(4).to_csv(OUT / "member_results.csv", index=False)
    (OUT / "results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    failed = [t["check"] for t in results["tie_outs"] if not t["ok"]]
    if failed:
        sys.exit(f"The tables do not reconcile: {failed}")
    log(f"Obligation Rs {closing['dbo']:,.0f} for {closing['members']:,} members; all "
        f"{len(results['tie_outs'])} reconciliations agree")


def results():
    f = OUT / "results.json"
    if not f.exists():
        sys.exit("No valuation yet. Run `python run_agent.py value`.")
    return json.loads(f.read_text(encoding="utf-8"))


def cmd_report(_):
    r = results()
    text = explain.explain(r)
    bad = explain.untraced_numbers(" ".join(p for _, p in text), r)
    if bad:
        sys.exit(f"The explanation has numbers that are not in the results: {bad}")
    s = signoff.status(OUT, signed_files())
    (OUT / "explanation.md").write_text("\n\n".join(f"## {h}\n\n{p}" for h, p in text) + "\n", encoding="utf-8")
    report.write_word(OUT / "gratuity_valuation_report.docx", r, text, s)
    report.write_excel(OUT / "gratuity_valuation_workbook.xlsx", r, OUT, s)
    log(f"Report and workbook written to {OUT} (status: {s['status']})")


def cmd_verify(args):
    bad = explain.untraced_numbers(Path(args.file).read_text(encoding="utf-8"), results())
    if bad:
        sys.exit(f"Not in the results: {bad}")
    log("Every number in the text comes from the results.")


def cmd_status(_):
    print(json.dumps(signoff.status(OUT, signed_files()), indent=2))


def cmd_signoff(args):
    s = signoff.sign_interactively(OUT, signed_files(), results())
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

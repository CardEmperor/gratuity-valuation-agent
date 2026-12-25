"""Tests for the US plan. The simulation is written separately from the engine and shares only the input tables."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE), str(BASE.parent)]
import run_agent as agent  # noqa: E402
from gratuity import data_checks as gate  # noqa: E402
from gratuity import signoff  # noqa: E402
from pension import accounting, checks, engine as e, explain, funding  # noqa: E402

CFG = agent.load()
DAY = "2025-12-31"


@pytest.fixture(scope="module")
def data():
    return agent.run_checks(CFG)


@pytest.fixture(scope="module")
def members(data):
    return checks.typed(data[4])


@pytest.fixture(scope="module")
def mort():
    return e.Mortality("accounting")


@pytest.fixture(scope="module")
def results():
    return json.loads((BASE / "output" / "results.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------ rates and tables

def test_curve_uses_semiannual_compounding():
    disc = e.hqm_curve(DAY)                                # 10-year spot rate 4.96%, 30-year 6.04% (Treasury file)
    assert disc(10.0) == pytest.approx(1.0248 ** -20)
    assert disc(30.0) == pytest.approx(1.0302 ** -60)


def test_segment_boundaries():
    d = e.segments([0.04, 0.05, 0.06])
    assert [round(float(d(t)), 10) for t in (4.99, 5, 19.99, 20)] == [
        round(x, 10) for x in (1.04 ** -4.99, 1.05 ** -5, 1.05 ** -19.99, 1.06 ** -20)]


def test_mortality_projection_matches_a_hand_calculation(mort):
    base = pd.read_csv(e.REF / "pri_2012_total.csv").set_index("age").m_retiree[70]
    scale = pd.read_csv(e.REF / "mp_2021_male.csv").set_index("age").loc[70]
    q = base
    for y in range(2013, 2027):
        q *= 1 - scale[str(y)]
    assert mort.q[0, 1, 70, 2026 - 2012] == pytest.approx(q)


def test_irs_projection_matches_the_regulation_example():
    """Treas. Reg. 1.430(h)(3)-1 example: male annuitant, base rate 0.01418 in 2012, factor 0.9882 by 2014."""
    m = e.Mortality("funding")
    age = int(np.argmin(abs(m.q[0, 1, 50:90, 0] - 0.01418))) + 50
    assert m.q[0, 1, age, 0] == pytest.approx(0.01418)
    assert m.q[0, 1, age, 2] / m.q[0, 1, age, 0] == pytest.approx(0.9882, abs=1e-4)


# ------------------------------------------------------------ projection

def simulate(m, cfg, mort, sims, seed=1):
    """Live each member's future life half-year by half-year with random deaths and exits, then discount the payments."""
    rng, a = np.random.default_rng(seed), cfg["assumptions"]
    pen, cb = cfg["plan"]["pension"], cfg["plan"]["cash_balance"]
    disc, v = e.hqm_curve(DAY), pd.Timestamp(DAY)
    dm, dl = disc(np.arange(260) / 2 + 0.25), disc(np.arange(260) / 2)
    limits = {**CFG["limits"]["compensation"]}
    for y in range(2027, 2110):
        limits[y] = limits[y - 1] * (1 + a["limit_growth"])
    rows = m.loc[m.index.repeat(sims)].reset_index(drop=True)
    n = len(rows)
    age = ((v - rows.dob).dt.days / 365.25).to_numpy()
    svc = ((v - rows.hire_date).dt.days / 365.25).fillna(0).to_numpy()
    female = (rows.sex == "F").to_numpy()
    hb = rows.bene_dob.notna().to_numpy()
    sp_age = np.where(hb, (v - rows.bene_dob).dt.days / 365.25, age - np.where(female, -2, 2))
    sp_f = np.where(hb, rows.bene_sex == "F", ~female)
    has_spouse = np.where(hb, True, rng.random(n) < a["married"])
    status = rows.status.to_numpy().copy()
    pens = (rows.group == "PENSION").to_numpy()
    ben = rows.benefit.fillna(0).to_numpy().copy()
    acct = rows.account.fillna(0).to_numpy().copy()
    hist = rows[["pay_prior4", "pay_prior3", "pay_prior2", "pay_prior1", "pay"]].fillna(0).to_numpy()
    paid_by = np.zeros(n)
    alive, sp_alive = np.ones(n, bool), has_spouse.copy()
    in_pay = np.isin(status, ["RETIRED", "SURVIVOR"])
    joint = (rows.form == "JS50").to_numpy()
    active, waiting = status == "ACTIVE", status == "DEFERRED"
    sp_ben, sp_from = np.zeros(n), np.full(n, 999.0)
    ann = in_pay.copy()

    def die(rate, r):
        return r < 1 - np.sqrt(1 - rate)

    def rate(sex_f, ages, annuitant, k):
        idx = np.minimum(np.rint(ages).astype(int) + k, 120)
        return mort.q[sex_f.astype(int), annuitant.astype(int), idx, 2026 + k - 2012]

    for h in range(200):
        k, t = h // 2, h / 2
        # people waiting for a deferred pension start at 65
        start = waiting & alive & (age + t >= 65 - 1e-9)
        in_pay |= start; ann |= start; waiting &= ~start
        q, qs = rate(female, age, ann, k), rate(sp_f, sp_age, np.ones(n, bool), k)
        dead = alive & die(q, rng.random(n)) & ~active
        sdead = sp_alive & die(qs, rng.random(n))
        # pensions: half a half-year's pay in the period of death
        paid_by += np.where(in_pay & alive, ben / 2 * np.where(dead, 0.5, 1) * dm[h], 0)
        on = sp_alive & (sp_ben > 0) & (sp_from <= t + 1e-9)
        paid_by += np.where(on, sp_ben / 2 * np.where(sdead, 0.5, 1) * dm[h], 0)
        now = dead & sp_alive & ~sdead & ((in_pay & joint) | waiting)
        paid_by += np.where(now & in_pay, 0.5 * ben / 2 * 0.5 * dm[h], 0)     # the survivor's half of the period of death
        sp_ben = np.where(now, 0.5 * ben, sp_ben)
        sp_from = np.where(now, np.where(waiting, np.maximum(np.ceil((65 - age) * 2) / 2, t + 0.5), t + 0.5), sp_from)
        alive &= ~dead; sp_alive &= ~sdead
        if h % 2 or not active.any():
            continue
        # employees: once a year, at mid-year (the end of this half-year)
        x, s = age + k + 0.5, svc + k + 0.5
        qa = rate(female, age, np.zeros(n, bool), k)
        dies = active & (rng.random(n) < qa)
        forced = x + 0.5 >= 65
        may = (x >= 55) & (s >= 10)
        w = np.where(x < 30, a["turnover"]["under_30"], np.where(x < 40, a["turnover"]["age_30_to_39"], a["turnover"]["age_40_plus"]))
        r = pd.Series(x.astype(int)).map(a["retirement"]).fillna(0).to_numpy()
        goes = active & ~dies & (rng.random(n) < np.where(forced, 1, np.where(may, r, w)))
        fae = np.zeros(n)
        for y in range(2025 + k - 4, 2025 + k + 1):
            pay = hist[:, y - 2021] if y <= 2025 else hist[:, 4] * (1 + a["salary_growth"]["closing"]) ** (y - 2025)
            fae += np.minimum(pay, limits[y]) / 5
        b = pen["accrual_rate"] * np.minimum(svc, 35) * fae * (s >= 5)
        red = lambda z: 1 - 0.05 * np.clip(65 - z, 0, None)
        cash = acct * (1 + cb["interest_credit"]) ** (k + 0.5)
        paid_by += np.where(~pens & (dies | (goes & (s >= 3))), cash * dl[h + 1], 0)
        g1, g2 = goes & pens & (forced | may), goes & pens & ~(forced | may)
        ben = np.where(g1, b * np.where(forced, 1, red(x)), np.where(g2, b, ben))
        in_pay |= g1; ann |= g1; waiting |= g2
        # A spouse is counted as living at the moment the member leaves or dies, as in the engine
        renew = (dies | goes) & pens
        sp_alive = np.where(renew, has_spouse, sp_alive)
        d = dies & pens & has_spouse
        sp_ben = np.where(d, 0.5 * b * red(np.maximum(x, 55)), sp_ben)
        sp_from = np.where(d, np.maximum(np.ceil((55 - age) * 2) / 2, t + 0.5), sp_from)
        gone = dies | (goes & ~pens)
        alive &= ~gone; active &= ~(dies | goes)
    return paid_by.reshape(-1, sims)


@pytest.mark.parametrize("group", ["ACTIVE-PENSION", "ACTIVE-CASH_BALANCE", "DEFERRED-PENSION", "PAID"])
def test_engine_matches_a_simulation(members, mort, group):
    key = members.status + "-" + members.group
    m = members[key == group] if group != "PAID" else members[members.status.isin(["RETIRED", "SURVIVOR"])]
    m = m.reset_index(drop=True)
    engine = e.present_value(e.project(m, DAY, CFG, mort), e.hqm_curve(DAY)).sum()
    sims = simulate(m, CFG, mort, 150)
    total, se = sims.mean(axis=1).sum(), np.sqrt((sims.var(axis=1, ddof=1) / 150).sum())
    print(f"{group}: engine {engine:,.0f}, simulation {total:,.0f}, {engine / total - 1:+.3%}, standard error {se / total:.3%}")
    assert abs(engine - total) < 3.5 * se and se < 0.0025 * total


def test_benefit_definitions_are_ordered(members, mort):
    v = {k: e.present_value(e.project(members, DAY, CFG, mort, k), e.hqm_curve(DAY)) for k in ("ABO", "ACCR", "PBO", "NEXT", "FULL")}
    assert (v["ABO"] <= v["PBO"] + 1e-6).all() and (v["PBO"] <= v["NEXT"] + 1e-6).all() and (v["NEXT"] <= v["FULL"] + 1e-6).all()
    cash = (members.group == "CASH_BALANCE").to_numpy()
    assert np.allclose(v["ABO"][cash], v["PBO"][cash])     # fixed interest credits: no pay projection


def test_plan_stays_inside_the_law(members):
    p, lim = CFG["plan"], CFG["limits"]
    c = p["cash_balance"]
    assert c["pay_credits"]["from_10_years"] <= c["pay_credits"]["under_10_years"] * 4 / 3        # 411(b)(1)(B)
    assert c["interest_credit"] <= 0.06 and c["vesting_years"] <= 3 and p["pension"]["vesting_years"] <= 5
    top = p["pension"]["accrual_rate"] * p["pension"]["service_cap"]
    assert top * lim["compensation"][2026] < lim["annual_benefit_2026"] and top < 1               # 415(b)


# ------------------------------------------------------------ accounting, funding, premiums

def test_corridor():
    assert accounting.gain_loss_amortization(27.5e6, 180e6, 150e6, 0.1, 10)[0] == pytest.approx(0.95e6)
    assert accounting.gain_loss_amortization(-27.5e6, 150e6, 180e6, 0.1, 10)[0] == pytest.approx(-0.95e6)
    assert accounting.gain_loss_amortization(5e6, 180e6, 150e6, 0.1, 10)[0] == 0


def test_minimum_contribution():
    rates = [0.05, 0.05, 0.05]
    level = lambda n: (1 - 1.05 ** -n) / 0.05 * 1.05
    r = funding.minimum_contribution(100.0, 5.0, 90.0, 2.0, {2025: 0.3}, rates, 2026, 15)
    assert r["shortfall"] == 12
    assert r["new_base"] == pytest.approx(12 - 0.3 * level(14))
    assert r["minimum"] == pytest.approx(5 + 0.3 + r["new_base"] / level(15))
    assert r["funded_percentage"] == pytest.approx(0.88)
    rich = funding.minimum_contribution(100.0, 5.0, 103.0, 0.0, {2025: 0.3}, rates, 2026, 15)
    assert rich["minimum"] == 2 and rich["amortization_charge"] == 0
    exempt = funding.minimum_contribution(100.0, 5.0, 101.0, 4.0, {}, rates, 2026, 15)            # 430(c)(5)
    assert exempt["new_base"] == 0 and exempt["minimum"] == 5


def test_quarterly_and_restrictions():
    assert funding.quarterly(8.0, 7.6, True) == pytest.approx(0.25 * 7.2)
    assert funding.quarterly(9.0, 7.6, True) == pytest.approx(0.25 * 7.6)
    assert funding.quarterly(9.0, 7.6, False) == 0
    assert "must stop" in funding.restrictions(0.59) and "partly" in funding.restrictions(0.6) and "No restr" in funding.restrictions(0.8)


def test_pbgc_premium():
    p = funding.premiums(1000, 10_000_500.0, 9_000_000.0, CFG["pbgc"])
    assert p["unfunded_vested"] == 1_001_000 and p["variable"] == 1001 * 52 and p["flat"] == 111_000
    assert funding.premiums(10, 5e6, 1e6, CFG["pbgc"])["variable"] == 7510


def test_reconciliations(results):
    assert len(results["tie_outs"]) == 7 and all(t["ok"] for t in results["tie_outs"])
    a = results["asc_715"]
    assert a["pension_cost"]["total"] == pytest.approx(sum(a["pension_cost"][k] for k in (
        "service_cost", "interest_cost", "expected_return", "prior_service_amortization", "net_loss_amortization")))


# ------------------------------------------------------------ data gate, wording, sign-off

def test_every_planted_error_is_found_and_nothing_else(data):
    key = pd.read_csv(BASE / "data" / "synthetic" / "answer_key.csv")
    found = data[5]
    assert set(zip(found.emp_id, found.check)) == set(zip(key.emp_id, key.check))
    assert len(data[6]) == 0 and not data[7]


def test_unresolved_errors_block(data):
    _, raw, *_ = data
    none = pd.DataFrame(columns=agent.COLS)
    assert len(gate.unresolved(data[5][["row", "emp_id", "check", "severity", "detail"]], none)) == 15


def test_value_refuses_when_blocked(monkeypatch, data):
    blocked = data[5][data[5].severity == "BLOCK"]
    monkeypatch.setattr(agent, "run_checks", lambda cfg: (*data[:6], blocked, []))
    with pytest.raises(SystemExit, match="Refused"):
        agent.cmd_value(None)


def test_explanation_numbers_are_traced(results):
    text = " ".join(p for _, p in explain.explain(results))
    assert explain.untraced_numbers(text, results) == []
    assert explain.untraced_numbers("The obligation is $187.3 million.", results) == ["187.3"]


def test_signoff_needs_a_person():
    r = subprocess.run([sys.executable, "run_agent.py", "signoff"], cwd=BASE, input="A\n1\n\nI APPROVE THIS VALUATION\n", capture_output=True, text=True)
    assert r.returncode != 0 and "typed by the actuary" in r.stderr
    assert not (BASE / "output" / "signoff.json").exists()


def test_changing_an_input_makes_a_signature_stale(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("1")
    signoff.record(tmp_path, [f], "Test Person", "n/a", "APPROVED", "")
    assert signoff.status(tmp_path, [f])["status"] == "APPROVED"
    f.write_text("2")
    assert signoff.status(tmp_path, [f])["status"] == "STALE"


def test_settlement_flag_stops_the_run(data, mort):
    cfg = copy.deepcopy(CFG)
    o, c = checks.typed(data[0]), checks.typed(data[4])
    a, _ = accounting.year(o, c, 8.5e6, 20e6, cfg, mort)
    assert a["settlement"]["triggered"]


# ------------------------------------------------------------ found by the agent evals

def test_changing_a_closing_assumption_leaves_last_year_alone(data, mort, results):
    cfg = copy.deepcopy(CFG)
    cfg["assumptions"]["salary_growth"] = {"opening": 0.035, "closing": 0.03}
    base = results["asc_715"]
    a, _ = accounting.year(checks.typed(data[0]), checks.typed(data[4]), base["pbo"]["benefits_paid"], 0, cfg, mort)
    sens = {s["scenario"]: s["pbo"] for s in results["sensitivities"]}
    assert a["pbo"]["opening"] == pytest.approx(base["pbo"]["opening"])
    assert a["pbo"]["closing"] == pytest.approx(sens["Pay growth down 0.5 points"])
    assert a["pbo"]["loss_assumptions"] == pytest.approx(a["pbo"]["closing"] - base["pbo"]["closing"])
    assert a["pbo"]["loss_discount_rate"] == pytest.approx(base["pbo"]["loss_discount_rate"])
    assert a["pension_cost"]["total"] == pytest.approx(base["pension_cost"]["total"])
    assert all(t["ok"] for t in accounting.tie_outs(a, a["pbo"]["closing"], base["assets"]["contributions"]))


def test_inflated_opening_accounts_and_pension_lump_sums_are_found(data):
    opening, raw, events, payments, *_ = data
    old, ev = opening.copy(), events.copy()
    paid = ev.emp_id[ev.event == "LUMP_SUM"].tolist()
    old.loc[old.emp_id.isin(paid), "account"] = [str(float(x) * 15) for x in old.account[old.emp_id.isin(paid)]]
    retired = opening.emp_id[opening.status == "RETIRED"].iat[0]
    ev.loc[len(ev)] = {"row": 9999, "emp_id": retired, "event": "LUMP_SUM", "event_date": "2025-12-15", "amount": 5e5, "credit": 0.0}
    found = checks.check(raw, old, ev, payments, CFG, CFG["dates"]["closing"], CFG["dates"]["opening"])
    assert set(found.emp_id[found.check == "opening_account_too_large"]) == set(paid)
    assert found.emp_id[found.check == "lump_sum_not_from_account"].tolist() == [retired]

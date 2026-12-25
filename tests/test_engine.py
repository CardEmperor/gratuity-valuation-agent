"""Engine tests against hand calculations and a separately coded simulation."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from gratuity import data_checks as dc
from gratuity.valuation import (Assumptions, gratuity_wage, load_assumptions, uncapped_benefit, value)

BASE = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((BASE / "config/assumptions.yaml").read_text(encoding="utf-8"))
PLAN = yaml.safe_load((BASE / "config/plan_rules.yaml").read_text(encoding="utf-8"))
NEW, OLD = PLAN["code_2020"], PLAN["act_1972"]
NO_EXITS = Assumptions(0.07, 0.0, {"under_30": 0, "age_30_to_44": 0, "age_45_plus": 0}, 0.0, 0.0, np.zeros(120))


def person(**kw):
    d = dict(emp_id="X", gender="F", dob="1986-04-01", doj="2016-04-01", employment_type="PERMANENT",
             contract_end=None, basic=26000, da=0, retaining_allowance=0, hra=0, conveyance=0,
             employer_pf=0, special_allowance=0) | kw
    df = pd.DataFrame([d])
    for c in dc.DATES:
        df[c] = pd.to_datetime(df[c])
    return df


def test_wage_definitions_match_published_example():
    # casaurabhkhatri.com: basic 30,000, HRA 15,000, PF 3,000, special 42,000; 8 years' service
    p = person(basic=30000, hra=15000, employer_pf=3000, special_allowance=42000)
    for basis, wage, gratuity in (("basic_plus_da", 30000, 138462), ("code_faq", 45000, 207692),
                                  ("code_text", 72000, 332308)):
        w = gratuity_wage(p, basis)
        assert w[0] == wage
        assert uncapped_benefit(w, np.array([7.75]), "other", np.array([False]), NEW)[0] == pytest.approx(gratuity, abs=1)


@pytest.mark.parametrize("service,cause,fixed,rules,years", [
    (4.99, "other", False, NEW, 0), (5.0, "other", False, NEW, 5), (5.4, "other", False, NEW, 5),
    (5.6, "other", False, NEW, 6), (1.0, "other", True, NEW, 1), (0.92, "other", True, NEW, 0),
    (1.7, "other", True, NEW, 2), (1.0, "other", True, OLD, 0), (2.3, "death", False, NEW, 2.3),
    (2.3, "death", False, OLD, 2)])
def test_service_and_vesting(service, cause, fixed, rules, years):
    got = uncapped_benefit(np.array([26000.0]), np.array([service]), cause, np.array([fixed]), rules)[0]
    assert got == pytest.approx(15000 * years)


def test_closed_form_single_member():
    # Age 40, retires in 20 years with 30 years' service, 10 served: 30 x 15,000 x 10/30 / 1.07^20
    r, _ = value(person(), "2026-03-31", NO_EXITS, NEW, 60)
    assert r.dbo[0] == pytest.approx(150000 / 1.07 ** 20, rel=1e-3)
    assert r.service_cost[0] == pytest.approx(15000 / 1.07 ** 20, rel=1e-3)


def test_ceiling_and_attribution():
    p = person(basic=520000)     # 3 lakh a year: the 20 lakh ceiling is reached in under 7 years
    formula = value(p, "2026-03-31", NO_EXITS, NEW, 60)[0]
    spread = value(p, "2026-03-31", NO_EXITS, NEW, 60, "prorata")[0]
    assert formula.dbo[0] == pytest.approx(2000000 / 1.07 ** 20, rel=1e-3)
    assert formula.service_cost[0] == 0
    assert spread.dbo[0] == pytest.approx(2000000 / 3 / 1.07 ** 20, rel=1e-3)


def test_obligation_rolls_forward_when_nothing_deviates():
    a = NO_EXITS.change(salary_growth=0.08)
    start = value(person(), "2025-03-31", a, NEW, 60)[0].iloc[0]
    end = value(person(basic=26000 * 1.08), "2026-03-31", a, NEW, 60)[0].iloc[0]
    assert end.dbo == pytest.approx((start.dbo + start.service_cost) * 1.07, rel=1e-3)


def test_simulation_agrees_with_engine():
    """Simulate careers one random exit at a time, with the rules written out again here."""
    path = BASE / "data/synthetic/answer_key/members_2026-03-31_clean.csv"
    m = dc.typed(dc.read_census(path))
    a = load_assumptions(CFG, "closing", BASE)
    engine = value(m, "2026-03-31", a, NEW, 60)[0].dbo.sum()

    rng, sims, v = np.random.default_rng(1), 1500, pd.Timestamp("2026-03-31")
    qx = pd.read_csv(BASE / CFG["mortality_table"]).set_index("age").qx
    s = CFG["sets"]["closing"]
    totals = np.zeros(sims)
    for e in m.itertuples():
        others = e.hra + e.conveyance + e.employer_pf + e.special_allowance
        core = e.basic + e.da + e.retaining_allowance
        wage = core + max(0, others - (core + others) / 2)
        fixed = e.employment_type == "FIXED_TERM"
        last = e.dob + pd.DateOffset(years=60)
        last = min(last, e.contract_end) if fixed else last
        horizon = max((last - v).days / 365.25, 0)
        served = ((v - e.doj).days + 1) / 365.25
        age = (v - e.dob).days / 365.25
        when, dead, gone = np.full(sims, horizon), np.zeros(sims, bool), np.zeros(sims, bool)
        for k in range(int(np.ceil(horizon))):
            years = min(1, horizon - k)
            x = int(age + k)
            band = "under_30" if x < 30 else "age_30_to_44" if x < 45 else "age_45_plus"
            die = 1 - (1 - qx[x] * 1.05) ** years
            quit_ = 1 - (1 - s["attrition"][band]) ** years
            u, w = rng.random(sims), rng.random(sims)     # when within the year, if below the rate
            d, q = u < die, w < quit_
            first_death = d & (~q | (u / die < w / quit_))
            now = (d | q) & ~gone
            when[now], dead[now] = k + years / 2, first_death[now]
            gone |= now
        total = served + when
        whole = np.floor(total + 0.006)
        years = np.where(dead, total, whole + (total - whole > 0.506))
        years = np.where(dead | (total + 0.006 >= (1 if fixed else 5)), years, 0)
        pay = wage * (1 + s["salary_growth"]) ** np.ceil(when - 1 / 365.25 + 1e-9).clip(0)
        full = pay * 15 / 26 * years
        totals += np.minimum(full * served / total, np.minimum(full, 2e6)) / (1 + s["discount_rate"]) ** when
    error = totals.std() / np.sqrt(sims)
    print(f"engine {engine:,.0f} simulation {totals.mean():,.0f} standard error {error:,.0f}")
    assert abs(totals.mean() - engine) < 4 * error + 0.0005 * engine
    assert error < 0.002 * engine

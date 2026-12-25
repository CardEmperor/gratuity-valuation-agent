"""Projects each member's benefit payments and discounts them.

Everything (PBO, ABO, funding target, PBGC liability) is the same projection with a different benefit
definition, mortality table and discount rate. Time runs in half-years from the valuation date. Exits
happen mid-year. Pensions are paid through each half-year; cash balance accounts are paid at exit.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq

REF = Path(__file__).resolve().parents[1] / "data" / "reference"
H = 210                                   # half-years projected: past age 120 for the youngest member
ANNUITY_T, LUMP_T = (np.arange(H) + 0.5) / 2, np.arange(H) / 2
YEAR = 365.25


# ---------------------------------------------------------------- discounting

def hqm_curve(date):
    """HQM spot rates are quoted with semiannual compounding."""
    c = pd.read_csv(REF / "hqm_spot_rates.csv")
    mat, rate = c.maturity.to_numpy(), c[str(date)].to_numpy() / 100
    return lambda t, shift=0.0: (1 + (np.interp(t, mat, rate) + shift) / 2) ** (-2 * np.asarray(t))


def flat(rate):
    return lambda t, shift=0.0: (1 + rate + shift) ** (-np.asarray(t))


def segments(rates):
    """IRC 430(h)(2)(B): first 5 years, next 15 years, then everything later."""
    return lambda t, shift=0.0: (1 + np.select([np.asarray(t) < 5, np.asarray(t) < 20], rates[:2], rates[2])
                                 + shift) ** (-np.asarray(t))


# ---------------------------------------------------------------- mortality

class Mortality:
    """Base rates for 2012 projected by age and calendar year. Index: sex (0 male), annuitant, age."""

    def __init__(self, kind, multiplier=1.0):
        if kind == "accounting":
            b = pd.read_csv(REF / "pri_2012_total.csv").set_index("age").reindex(range(121))
            tables = [[b[f"{s}_employee"].fillna(b[f"{s}_retiree"]), b[f"{s}_retiree"].fillna(b[f"{s}_employee"])]
                      for s in "mf"]
            scale = "mp_2021_{}.csv"
        else:
            b = pd.read_csv(REF / "irs_430_base_2012.csv").set_index("age").reindex(range(121))
            tables = [[b[f"{s}_non"], b[f"{s}_ann"]] for s in "mf"]
            scale = "irs_adjusted_mp2021_{}.csv"
        base = np.array([[t.bfill().to_numpy() for t in pair] for pair in tables])
        self.first, years = 2012, 2012 + 140
        factor = np.ones((2, 121, years - 2012 + 1))
        for s, name in enumerate(("male", "female")):
            m = pd.read_csv(REF / scale.format(name)).set_index("age").reindex(range(121)).bfill()
            for y in range(2013, years + 1):
                factor[s, :, y - 2012] = factor[s, :, y - 2013] * (1 - m[str(min(y, 2037))].to_numpy())
        self.q = np.minimum(base[:, :, :, None] * factor[:, None] * multiplier, 1.0)
        self.q[:, :, 120] = 1.0

    def survival(self, sex, age, annuitant, year):
        """Chance of living from the valuation date to each half-year point (n x H+1)."""
        k = np.arange(H // 2)
        q = self.q[sex[:, None], annuitant, np.minimum(np.rint(age).astype(int)[:, None] + k, 120), year + k - 2012]
        p = np.maximum(1 - q, 1e-12) ** 0.5
        return np.maximum(np.concatenate([np.ones((len(sex), 1)), np.cumprod(np.repeat(p, 2, axis=1), axis=1)], axis=1), 1e-200), q


# ---------------------------------------------------------------- projection

def on_date(cfg, date):
    """The assumptions for one measurement date. An entry may hold one value, or {opening: x, closing: y}."""
    which = "closing" if pd.Timestamp(date) >= pd.Timestamp(cfg["dates"]["closing"]) else "opening"
    return {k: v[which] if isinstance(v, dict) and set(v) == {"opening", "closing"} else v for k, v in cfg["assumptions"].items()}


def _pay_limit(cfg, year, growth):
    """Compensation limit by year. At 31 December `year`, next year's limit is known; later ones are projected."""
    known = {int(k): v for k, v in cfg["limits"]["compensation"].items()}
    return lambda y: known[y] if y <= year + 1 else known[year + 1] * (1 + growth) ** (y - year - 1)


def project(m, val_date, cfg, mort, kind="PBO", vested_only=False, change=None):
    """Per member: (pension paid in each half-year, lump sums, expected future service). The first two are n x H.

    kind  PBO   benefits earned to date, with pay projected to exit
          NEXT  the same after one more year of service (NEXT - PBO = service cost)
          ABO   benefits earned to date on pay to date
          ACCR  ABO after one more year of service and pay (ACCR - ABO = funding normal cost)
          FULL  all benefits, including those from future service
    """
    a = {**on_date(cfg, val_date), **(change or {})}
    plan, pen, cb = cfg["plan"], cfg["plan"]["pension"], cfg["plan"]["cash_balance"]
    v, n = pd.Timestamp(val_date), len(m)
    y1 = v.year + 1                                         # first projection year
    age = (v - m.dob).dt.days.to_numpy() / YEAR
    svc = np.where(m.hire_date.notna(), (v - m.hire_date).dt.days.to_numpy() / YEAR, 0.0)
    sex = (m.sex == "F").to_numpy().astype(int)
    nra, rows = plan["normal_retirement_age"], np.arange(n)
    Sn, qn = mort.survival(sex, age, 0, y1)
    Sa, _ = mort.survival(sex, age, 1, y1)
    has_bene = m.bene_dob.notna().to_numpy()
    s_sex = np.where(has_bene, (m.bene_sex == "F"), 1 - sex).astype(int)
    s_age = np.where(has_bene, (v - m.bene_dob).dt.days / YEAR, age + np.where(sex == 0, -1, 1) * a["spouse_age_gap"])
    Ss, _ = mort.survival(s_sex, s_age, 1, y1)
    mid = lambda S: np.sqrt(S[:, :-1] * S[:, 1:])
    start, start_s = np.zeros((n, H)), np.zeros((n, H))     # pension starting in each half-year, per unit alive
    lump, extra = np.zeros((n, H)), np.zeros((n, H))
    share = pen["survivor_share"]
    normal = np.clip(np.ceil((nra - age) * 2 - 1e-9), 0, H - 1).astype(int)   # half-year when age 65 is reached
    early = np.clip(np.ceil((pen["early_retirement_age"] - age) * 2 - 1e-9), 0, H - 1).astype(int)
    status, group = m.status.to_numpy(), m.group.to_numpy()

    # Already retired, or a survivor
    pay_now = np.isin(status, ["RETIRED", "SURVIVOR"])
    ben = m.benefit.fillna(0).to_numpy()
    start[pay_now, 0] += ben[pay_now]
    joint = pay_now & (m.form == "JS50").to_numpy()
    extra[joint] += (share * ben[:, None] * (1 - mid(Sa)) * mid(Ss))[joint]

    def deferred(who, amount, E):
        """Pension from 65 for people who left at half-year E, with a survivor pension if they die first."""
        h0 = np.maximum(normal, E)
        alive = Sn[rows, h0] / Sn[:, E]
        start[rows, h0] += np.where(who, amount * alive / Sa[rows, h0], 0)
        start_s[rows, h0] += np.where(who, amount * share * a["married"] * (1 - alive) / Ss[:, E], 0)

    deferred(status == "DEFERRED", ben, 0)

    active = status == "ACTIVE"
    is_pen, is_cb = active & (group == "PENSION"), active & (group == "CASH_BALANCE")
    g = a["salary_growth"]
    frozen = kind in ("ABO", "ACCR")
    lim = _pay_limit(cfg, v.year, 0.0 if frozen else a["limit_growth"])
    past = m[["pay_prior4", "pay_prior3", "pay_prior2", "pay_prior1", "pay"]].fillna(0).to_numpy(float)
    past = np.minimum(past, [lim(y) for y in range(v.year - 4, v.year + 1)])
    raw_now = m.pay.fillna(0).to_numpy(float)

    def capped(j):                                          # pay in year v.year + j (0 = the year just ended)
        return past[:, 4 + j] if j <= 0 else np.minimum(raw_now * (1 + g) ** j, lim(v.year + j))

    vested_now = svc >= np.where(is_pen, pen["vesting_years"], cb["vesting_years"])
    vested_now |= is_pen & (age >= nra)
    alive_in = active & (vested_now if vested_only else True)
    stay = np.where(alive_in, 1.0, 0.0)
    acct = m.account.fillna(0).to_numpy(float).copy()       # at the start of year k, with credits per `kind`
    icr = cb["interest_credit"]
    future = np.zeros(n)
    for k in range(H // 2 - 1):
        if not stay.any():
            break
        E, x, s = 2 * k + 1, age + k + 0.5, svc + k + 0.5
        forced = age + k + 1 >= nra
        can_retire = (x >= pen["early_retirement_age"]) & (s >= pen["early_retirement_service"])
        turn = np.select([x < 30, x < 40], [a["turnover"]["under_30"], a["turnover"]["age_30_to_39"]],
                         a["turnover"]["age_40_plus"])
        ret = np.array([a["retirement"].get(int(z), 0.0) for z in x])
        out = np.where(forced, 1.0, np.where(can_retire, ret, turn))
        dead = stay * qn[:, k]
        left = (stay - dead) * out
        future += stay - 0.5 * (dead + left)

        # Final average pay pension
        use = {"PBO": svc, "ABO": svc, "NEXT": np.minimum(svc + 1, s), "ACCR": np.minimum(svc + 1, s), "FULL": s}[kind]
        last = {"ABO": 0, "ACCR": min(k, 1)}.get(kind, k)
        fae = np.mean([capped(j) for j in range(last - 4, last + 1)], axis=0)
        b = np.where(is_pen, pen["accrual_rate"] * np.minimum(use, pen["service_cap"]) * fae, 0)
        b = np.where((s >= pen["vesting_years"]) | (x >= nra), b, 0)
        cut = lambda z: 1 - pen["early_reduction_per_year"] * np.maximum(nra - z, 0)
        retire = is_pen & (forced | can_retire)
        start[:, E] += np.where(retire, left * b * np.where(forced, 1, cut(x)) / Sa[:, E], 0)
        deferred(is_pen & ~retire, left * b, E)
        begin = np.maximum(early, E)
        start_s[rows, begin] += np.where(is_pen, dead * b * cut(np.maximum(x, pen["early_retirement_age"]))
                                         * share * a["married"] / Ss[:, E], 0)

        # Cash balance account: interest to exit, and half a year's pay credit in the year of exit
        rate = np.where(svc + k + 1 >= 10, cb["pay_credits"]["from_10_years"], cb["pay_credits"]["under_10_years"])
        credit = rate * capped(k + 1) if kind == "FULL" or (kind in ("NEXT", "ACCR") and k == 0) else 0.0
        at_exit = acct * (1 + icr) ** 0.5 + 0.5 * credit
        lump[:, E] += np.where(is_cb, (dead + left * (s >= cb["vesting_years"])) * at_exit, 0)
        acct = acct * (1 + icr) + credit
        stay = stay - dead - left

    pension = np.cumsum(start, axis=1) * mid(Sa) + np.cumsum(start_s, axis=1) * mid(Ss) + extra
    return pension / 2, lump, future


def present_value(flows, disc, shift=0.0):
    return flows[0] @ disc(ANNUITY_T, shift) + flows[1] @ disc(LUMP_T, shift)


def by_year(flows):
    """Total expected payments in each year after the valuation date."""
    t = (flows[0] + flows[1]).sum(axis=0)
    return t.reshape(-1, 2).sum(axis=1)


def equivalent_rate(flows, pv):
    tot = (flows[0].sum(axis=0), flows[1].sum(axis=0))
    return brentq(lambda i: present_value(tot, flat(i)) - pv, 0.0, 0.2, xtol=1e-12)


def duration(flows, disc):
    tot = (flows[0].sum(axis=0), flows[1].sum(axis=0))
    up, down, mid = (present_value(tot, disc, s) for s in (0.0005, -0.0005, 0))
    return (down - up) / (0.001 * mid)

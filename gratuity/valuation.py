"""Projected Unit Credit valuation of gratuity (Ind AS 19 para 67, AS 15 para 65, APS 27 s.9.1).

Each member is projected in yearly steps to retirement (or contract end). Exits fall mid-step,
except retirement and contract expiry, which fall on their actual date. The benefit at each
possible exit is attributed to service already given, weighted by its probability, and discounted.
"""
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

YEAR = 365.25
DAY_TOLERANCE = 2 / YEAR  # so a contract of exactly one year is not read as 0.999 years


@dataclass(frozen=True)
class Assumptions:
    discount_rate: float
    salary_growth: float
    attrition: dict
    mortality_multiplier: float
    disability_loading: float
    qx: np.ndarray  # indexed by age

    def change(self, **kw):
        return replace(self, **kw)

    def scale_attrition(self, factor):
        return replace(self, attrition={k: v * factor for k, v in self.attrition.items()})


def load_assumptions(cfg, name, base):
    table = pd.read_csv(base / cfg["mortality_table"])
    qx = np.zeros(int(table.age.max()) + 1)
    qx[table.age] = table.qx
    qx[: int(table.age.min())] = table.qx.iloc[0]
    return Assumptions(qx=qx, **cfg["sets"][name])


# ---------------------------------------------------------------- benefit rules

def gratuity_wage(m, basis):
    """Monthly wage that counts for gratuity."""
    core = m.basic + m.da
    if basis == "basic_plus_da":
        return core.to_numpy(float)
    core = core + m.retaining_allowance
    listed = m.hra + m.conveyance + m.employer_pf       # named exclusions in s.2(88)
    total = core + listed + m.special_allowance
    if basis == "code_faq":      # everything outside basic/DA/retaining counts towards the 50% test
        included, excluded = core, listed + m.special_allowance
    elif basis == "code_text":   # special allowance is not a named exclusion, so it is wages
        included, excluded = core + m.special_allowance, listed
    else:
        raise ValueError(f"unknown wage basis {basis!r}")
    return (included + (excluded - total / 2).clip(lower=0)).to_numpy(float)


def counted_years(service):
    """Completed years, with a part-year over six months counted as one."""
    whole = np.floor(service + DAY_TOLERANCE)
    return whole + ((service - whole) > 0.5 + DAY_TOLERANCE)


def uncapped_benefit(wage, service, cause, fixed_term, rules):
    """Formula gratuity before the ceiling. cause: 'death' or 'other' (exit, retirement, expiry)."""
    if cause == "death":
        years = service if rules["death_pro_rata"] else counted_years(service)
        vested = np.ones_like(service, bool)
    else:
        years = counted_years(service)
        need = np.where(fixed_term, rules["fixed_term_vesting_years"], rules["vesting_years"])
        vested = service + DAY_TOLERANCE >= need
    return wage * rules["days_per_year"] / rules["month_divisor"] * years * vested


# ---------------------------------------------------------------- projection

def _years(later, earlier):
    return (later - earlier).dt.days.to_numpy(float) / YEAR


def value(members, val_date, a, rules, retirement_age, attribution="formula", period=1.0):
    """Value every member at val_date.

    Returns (per-member DataFrame, cash-flow DataFrame). `period` is the length in years over
    which current service cost is measured.
    """
    v = pd.Timestamp(val_date)
    m = members.reset_index(drop=True)
    n = len(m)
    vdate = pd.Series(v, index=m.index)
    past = (vdate - m.doj).dt.days.to_numpy(float) / YEAR + 1 / YEAR   # both end days count
    age = _years(vdate, m.dob)
    fixed = (m.employment_type == "FIXED_TERM").to_numpy()
    wage0 = gratuity_wage(m, rules["wage_basis"])

    retire = m.dob.map(lambda d: d + pd.DateOffset(years=retirement_age))
    end = _years(retire, vdate)
    contract = np.where(fixed, _years(m.contract_end.fillna(retire), vdate), np.inf)
    end = np.maximum(np.minimum(end, contract), 0.0)   # already past it: treated as payable now

    def pay_year(days):
        """Year in which the pay in force on that day was set: pay rises every 1 April."""
        dates = pd.DatetimeIndex(v + pd.to_timedelta(np.rint(days), "D"))
        return (dates.year - (dates.month < 4)).to_numpy()

    ceiling = rules["ceiling"]
    dbo, sc, duration_sum, projected = (np.zeros(n) for _ in range(4))
    vested_now = past + DAY_TOLERANCE >= np.where(
        fixed, rules["fixed_term_vesting_years"], rules["vesting_years"])
    flows = []

    def add(t, prob, cause):
        """Add the exits at time t (per member) with the given probability."""
        rises = pay_year(t * YEAR) - pay_year(np.zeros(n))
        wage = wage0 * (1 + a.salary_growth) ** rises
        service = past + t
        full = uncapped_benefit(wage, service, cause, fixed, rules)
        pay = np.minimum(full, ceiling)
        scale = full if attribution == "formula" else pay

        def accrued(s):
            return np.minimum(scale * np.minimum(s / service, 1.0), pay)

        now = accrued(past)
        pv = prob * (1 + a.discount_rate) ** -t
        dbo[:] += pv * now
        sc[:] += pv * (accrued(past + period) - now)
        duration_sum[:] += pv * now * t
        projected[:] += prob * pay
        flows.append(pd.DataFrame({"t": t, "accrued": prob * now, "total": prob * pay,
                                   "pv": pv * now}))

    alive = np.ones(n)
    for k in range(int(np.ceil(end.max())) if n else 0):
        length = np.clip(end - k, 0, 1)
        x = np.floor(age + k).astype(int).clip(0, len(a.qx) - 1)
        q = np.minimum(a.qx[x] * a.mortality_multiplier * (1 + a.disability_loading), 1)
        w = np.where(x < 30, a.attrition["under_30"],
                     np.where(x < 45, a.attrition["age_30_to_44"], a.attrition["age_45_plus"]))
        q, w = 1 - (1 - q) ** length, 1 - (1 - np.minimum(w, 1)) ** length
        t = k + length / 2
        add(t, alive * q * (1 - w / 2), "death")
        add(t, alive * w * (1 - q / 2), "other")
        alive = alive * (1 - q) * (1 - w)
    add(end, alive, "other")

    per_member = pd.DataFrame({
        "emp_id": m.emp_id, "employment_type": m.employment_type, "age": age,
        "past_service": past, "gratuity_wage": wage0, "vested": vested_now,
        "years_to_exit_date": end, "expected_benefit": projected, "dbo": dbo,
        "service_cost": sc, "duration_sum": duration_sum})
    return per_member, pd.concat(flows, ignore_index=True)


def summary(per_member):
    d = per_member.dbo.sum()
    return {"members": int(len(per_member)), "dbo": float(d),
            "service_cost": float(per_member.service_cost.sum()),
            "duration": float(per_member.duration_sum.sum() / d) if d else 0.0,
            "vested_dbo": float(per_member.dbo[per_member.vested].sum()),
            "total_monthly_wage": float(per_member.gratuity_wage.sum()),
            "average_age": float(per_member.age.mean()),
            "average_past_service": float(per_member.past_service.mean())}


def maturity_profile(flows):
    """Undiscounted expected payments for service already given (Ind AS 19 para 147(c))."""
    bands = [("Within 1 year", 0, 1), ("1 to 2 years", 1, 2), ("2 to 5 years", 2, 5),
             ("5 to 10 years", 5, 10), ("Beyond 10 years", 10, np.inf)]
    return {name: float(flows.accrued[(flows.t >= lo) & (flows.t < hi)].sum())
            for name, lo, hi in bands}

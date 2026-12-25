"""Year-on-year movement in the obligation and the fund.

The year is split at 21 November 2025, when the Code amended the plan. Past service cost is the
obligation under the new rules less the obligation under the old ones, on the same members, date
and assumptions (Ind AS 19 paras 99, 103, 122A; ICAI FAQ on the Labour Codes).
"""
import numpy as np
import pandas as pd

from .valuation import summary, value


def split_gain(actual_members, date, old, new, rules, plan, expected):
    """Actual less expected obligation, split into experience, demographic and financial parts.

    Returns (parts, obligation under the new assumptions). A positive part is a loss.
    """
    def dbo(a):
        return value(actual_members, date, a, rules, plan["retirement_age"],
                     plan["ceiling_attribution"])[0].dbo.sum()

    demographic = old.change(attrition=new.attrition, mortality_multiplier=new.mortality_multiplier,
                             disability_loading=new.disability_loading)
    same, demo, final = dbo(old), dbo(demographic), dbo(new)
    return {"experience": same - expected, "demographic": demo - same, "financial": final - demo}, final


def _roll(dbo, service_cost, rate, start, end, payments):
    """Expected closing obligation if nothing deviates from the assumptions."""
    years = (end - start).days / 365.25
    growth = (1 + rate) ** years
    to_go = (end - payments.exit_date).dt.days / 365.25
    paid = payments.gratuity_paid.sum()
    interest = dbo * (growth - 1) - (payments.gratuity_paid * ((1 + rate) ** to_go - 1)).sum()
    current = service_cost * growth
    return {"service_cost": current, "interest": interest, "benefits_paid": paid,
            "expected": dbo + current + interest - paid}


def _asset_interest(opening, rate, start, end, flows):
    """Interest on the fund: opening balance plus each dated cash flow."""
    grow = lambda d: (1 + rate) ** ((end - d).days / 365.25) - 1
    return opening * grow(start) + sum(amount * grow(d) for d, amount in flows)


def movement(opening, closing, exits, assets, sets, plan, dates, expected_return):
    """Full-year movement. Census arguments are typed, corrected DataFrames."""
    t0, t1, t2 = (pd.Timestamp(dates[k]) for k in ("opening", "amendment", "closing"))
    old_rules, new_rules = plan["act_1972"], plan["code_2020"]
    age, attribution = plan["retirement_age"], plan["ceiling_attribution"]
    f1, f2 = (t1 - t0).days / 365.25, (t2 - t1).days / 365.25
    before, after = exits[exits.exit_date < t1], exits[exits.exit_date >= t1]

    # 31 March to 21 November 2025, old rules
    start, _ = value(opening, t0, sets["opening"], old_rules, age, attribution, f1)
    first = _roll(start.dbo.sum(), start.service_cost.sum(), sets["opening"].discount_rate, t0, t1, before)

    # Members on 21 November 2025: still here at year end, or left after that day
    at_change = pd.concat([closing[closing.doj <= t1], after[closing.columns]], ignore_index=True)
    gain1, dbo_old = split_gain(at_change, t1, sets["opening"], sets["amendment"], old_rules, plan,
                                first["expected"])
    changed, _ = value(at_change, t1, sets["amendment"], new_rules, age, attribution, f2)
    before_change, _ = value(at_change, t1, sets["amendment"], old_rules, age, attribution, f2)
    increase = changed.dbo - before_change.dbo
    past_service_cost = increase.sum()

    # 21 November 2025 to 31 March 2026, new rules
    second = _roll(changed.dbo.sum(), changed.service_cost.sum(), sets["amendment"].discount_rate,
                   t1, t2, after)
    gain2, dbo_close = split_gain(closing, t2, sets["amendment"], sets["closing"], new_rules, plan,
                                  second["expected"])

    # Fund. All benefits are paid from it.
    fund = assets.assign(date=pd.to_datetime(assets.date))
    fv0 = float(fund.amount[fund["item"] == "opening_fair_value"].iloc[0])
    fv2 = float(fund.amount[fund["item"] == "closing_fair_value"].iloc[0])
    paid_in = fund[fund["item"] == "employer_contribution"]
    flows = [(d, a) for d, a in zip(paid_in.date, paid_in.amount)]
    flows += [(d, -a) for d, a in zip(exits.exit_date, exits.gratuity_paid)]
    early = [(d, a) for d, a in flows if d < t1]
    late = [(d, a) for d, a in flows if d >= t1]
    i1 = _asset_interest(fv0, sets["opening"].discount_rate, t0, t1, early)
    fv1 = fv0 + i1 + sum(a for _, a in early)      # no fund statement at 21 Nov: rolled forward
    i2 = _asset_interest(fv1, sets["amendment"].discount_rate, t1, t2, late)
    contributions, benefits = float(paid_in.amount.sum()), float(exits.gratuity_paid.sum())
    asset_interest = i1 + i2
    expected_as15 = _asset_interest(fv0, expected_return, t0, t2, flows)
    base = fv0 + contributions - benefits

    # AS 15 para 94: cost for unvested members is spread until they vest
    unvested = ~changed.vested.to_numpy()
    need = np.where(changed.employment_type == "FIXED_TERM", new_rules["fixed_term_vesting_years"],
                    new_rules["vesting_years"])
    wait = (need - changed.past_service).to_numpy()[unvested]
    unvested_cost = float(increase[unvested].sum())
    average_wait = float(np.average(wait, weights=np.abs(increase[unvested]))) if unvested_cost else 0.0
    unrecognised = unvested_cost * max(0.0, 1 - f2 / average_wait) if average_wait else 0.0

    gains = {k: gain1[k] + gain2[k] for k in gain1}
    return {
        "obligation": {
            "opening": float(start.dbo.sum()),
            "service_cost": first["service_cost"] + second["service_cost"],
            "interest": first["interest"] + second["interest"],
            "past_service_cost": float(past_service_cost),
            "loss_experience": gains["experience"], "loss_demographic": gains["demographic"],
            "loss_financial": gains["financial"], "benefits_paid": benefits,
            "closing": float(dbo_close)},
        "fund": {"opening": fv0, "interest": asset_interest,
                 "return_above_interest": fv2 - base - asset_interest,
                 "contributions": contributions, "benefits_paid": benefits, "closing": fv2,
                 "actual_return": fv2 - base, "as15_expected_return": expected_as15},
        "as15": {"past_service_cost_vested": float(past_service_cost) - unvested_cost,
                 "past_service_cost_unvested": unvested_cost,
                 "average_years_to_vest": average_wait,
                 "past_service_cost_unrecognised": unrecognised},
        "amendment": {"members": len(at_change), "obligation_old_rules": float(dbo_old),
                      "obligation_new_rules": float(changed.dbo.sum()),
                      "monthly_wage_old_rules": float(before_change.gratuity_wage.sum()),
                      "monthly_wage_new_rules": float(changed.gratuity_wage.sum())},
        "opening_summary": summary(start),
    }

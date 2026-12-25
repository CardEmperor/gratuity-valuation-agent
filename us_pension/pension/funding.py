"""Minimum funding (IRC 430 and 436) and PBGC premiums."""
import math

import numpy as np

from . import engine as e


def level_factor(years, rates):
    """Present value of 1 a year paid at the start of each year."""
    return float(e.segments(rates)(np.arange(years)).sum())


def minimum_contribution(target, normal_cost, assets, balance, prior, rates, year, period):
    """IRC 430(a)-(c). `prior` maps the plan year each base was set up to its level instalment."""
    net = assets - balance
    shortfall = max(target - net, 0.0)
    out = {"funding_target": target, "target_normal_cost": normal_cost, "assets": assets, "funding_balance": balance,
           "shortfall": shortfall, "prior_bases_value": 0.0, "new_base": 0.0, "new_installment": 0.0, "prior_installments": 0.0}
    if shortfall > 0:
        left = {y: period - (year - y) for y in prior if period - (year - y) > 0}
        out["prior_bases_value"] = sum(prior[y] * level_factor(n, rates) for y, n in left.items())
        out["prior_installments"] = float(sum(prior[y] for y in left))
        # 430(c)(5): no new base if assets, before deducting an unused prefunding balance, cover the target
        out["new_base"] = 0.0 if assets >= target else shortfall - out["prior_bases_value"]
        out["new_installment"] = out["new_base"] / level_factor(period, rates)
    out["amortization_charge"] = max(out["prior_installments"] + out["new_installment"], 0.0)
    excess = max(net - target, 0.0)
    out["minimum"] = max(normal_cost - excess, 0.0) if net >= target else normal_cost + out["amortization_charge"]
    full = assets >= target
    out["funded_percentage"] = (assets if full else net) / target       # 436(j)(3) ignores the balance when fully funded
    return out


def quarterly(minimum, prior_minimum, prior_shortfall):
    """IRC 430(j)(3): four instalments when last year had a shortfall."""
    return 0.25 * min(0.9 * minimum, prior_minimum) if prior_shortfall else 0.0


def restrictions(percent):
    if percent < 0.6:
        return "Lump sums and new benefit accruals must stop (IRC 436(d)(1), (e))"
    if percent < 0.8:
        return "Lump sums are partly restricted (IRC 436(d)(3))"
    return "No restriction on lump sums or accruals (80% or more)"


def premiums(participants, vested, assets, p):
    uvb = math.ceil(max(vested - assets, 0) / 1000) * 1000
    variable = uvb / 1000 * p["variable_rate_per_1000"]
    cap = p["variable_cap"] * participants
    return {"participants": participants, "flat": p["flat_rate"] * participants, "vested_liability": vested, "assets": assets,
            "unfunded_vested": uvb, "variable_before_cap": variable, "cap": cap, "variable": min(variable, cap),
            "cap_applies": bool(variable > cap), "total": p["flat_rate"] * participants + min(variable, cap)}


def funding(m, assets, cfg, mort):
    d, f = cfg["dates"]["closing"], cfg["funding"]          # 1 January uses the 31 December census
    disc = e.segments(f["segment_rates"])
    now, nxt = (e.project(m, d, cfg, mort, k) for k in ("ABO", "ACCR"))
    target = e.present_value(now, disc).sum()
    tnc = e.present_value(nxt, disc).sum() - target + f["expected_expenses"]
    year = cfg["dates"]["funding_valuation"].year
    r = minimum_contribution(target, tnc, assets, f["prefunding_balance"], f["prior_installments"], f["segment_rates"],
                             year, f["amortization_years"])
    r["effective_rate"] = e.equivalent_rate(now, target)
    r["expenses"] = f["expected_expenses"]
    r["quarterly"] = quarterly(r["minimum"], f["prior_year_minimum"], f["prior_year_shortfall"])
    r["at_risk"] = bool(f["prior_year_funded_percentage"] < 0.8)
    r["restriction"] = restrictions(r["funded_percentage"])
    r["target_without_corridor"] = e.present_value(now, e.segments(f["segment_rates_unadjusted"])).sum()
    vested = e.present_value(e.project(m, d, cfg, mort, "ABO", vested_only=True), e.segments(cfg["pbgc"]["segment_rates"])).sum()
    return r, premiums(len(m), vested, assets, cfg["pbgc"])

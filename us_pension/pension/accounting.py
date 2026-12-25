"""ASC 715 results for the year. Losses and costs are positive; gains and income are negative."""
import numpy as np
import pandas as pd

from . import engine as e


def value(m, date, cfg, mort, disc, kind="PBO", change=None, shift=0.0):
    f = e.project(m, date, cfg, mort, kind, change=change)
    return e.present_value(f, disc, shift).sum(), f


def measure(m, date, cfg, mort):
    """Obligations and rates on one measurement date."""
    disc = e.hqm_curve(date)
    pbo, f = value(m, date, cfg, mort, disc)
    out = {"pbo": pbo, "abo": value(m, date, cfg, mort, disc, "ABO")[0],
           "service_cost_next_year": value(m, date, cfg, mort, disc, "NEXT")[0] - pbo,
           "discount_rate": e.equivalent_rate(f, pbo), "duration": e.duration(f, disc)}
    active = (m.status == "ACTIVE").to_numpy()
    out["average_remaining_service"] = f[2][active].mean()
    out["members"] = len(m)
    return out, f


def gain_loss_amortization(net_loss, pbo, assets, corridor, years):
    """ASC 715-30-35-24: spread only the part outside the corridor."""
    edge = corridor * max(pbo, assets)
    return np.sign(net_loss) * max(abs(net_loss) - edge, 0) / years, edge


def year(opening, closing, payments, lump_sums, cfg, mort, mort_opening=None):
    d, a, acc = cfg["dates"], cfg["assets"], cfg["accounting"]
    before = mort_opening or mort
    o, _ = measure(opening, d["opening"], cfg, before)
    c, f1 = measure(closing, d["closing"], cfg, mort)
    paid = payments + lump_sums
    i0, sc = o["discount_rate"], o["service_cost_next_year"]
    interest = (o["pbo"] + sc) * i0 - paid * ((1 + i0) ** 0.5 - 1)
    expected = o["pbo"] + sc + interest - paid
    # Experience and the discount rate are measured on last year's assumptions; changes to the others come last
    on_old, f_old = value(closing, d["closing"], cfg, before, e.hqm_curve(d["closing"]), change=e.on_date(cfg, d["opening"]))
    same_rate = e.present_value(f_old, e.flat(i0)).sum()
    pbo = {"opening": o["pbo"], "service_cost": sc, "interest_cost": interest,
           "loss_experience": same_rate - expected, "loss_discount_rate": on_old - same_rate,
           "loss_assumptions": c["pbo"] - on_old,
           "benefits_paid": paid, "closing": c["pbo"]}

    contributions = sum(a["contributions"].values())
    weight = sum(v * (pd.Timestamp(d["closing"]) - pd.Timestamp(k)).days / 365 for k, v in a["contributions"].items())
    eroa = cfg["assumptions"]["expected_return"]["opening"] * (a["opening"] + weight - paid / 2)
    assets = {"opening": a["opening"], "actual_return": a["actual_return"], "contributions": contributions,
              "benefits_paid": paid, "closing": a["opening"] + a["actual_return"] + contributions - paid}

    amort, edge = gain_loss_amortization(acc["opening_net_loss"], o["pbo"], a["opening"], acc["corridor"],
                                         o["average_remaining_service"])
    psc = min(acc["prior_service_amortization"], acc["opening_prior_service_cost"])
    cost = {"service_cost": sc, "interest_cost": interest, "expected_return": -eroa, "prior_service_amortization": psc,
            "net_loss_amortization": amort}
    cost["other_components"] = sum(cost.values()) - sc
    cost["total"] = sc + cost["other_components"]
    new_loss = pbo["loss_experience"] + pbo["loss_discount_rate"] + pbo["loss_assumptions"] + eroa - a["actual_return"]
    oci = {"net_loss_arising": new_loss, "net_loss_amortization": -amort, "prior_service_amortization": -psc}
    oci["total"] = sum(oci.values())
    aoci = {"opening_net_loss": acc["opening_net_loss"], "opening_prior_service_cost": acc["opening_prior_service_cost"],
            "closing_net_loss": acc["opening_net_loss"] + new_loss - amort,
            "closing_prior_service_cost": acc["opening_prior_service_cost"] - psc}
    aoci["closing_total"] = aoci["closing_net_loss"] + aoci["closing_prior_service_cost"]
    full = e.by_year(e.project(closing, d["closing"], cfg, mort, "FULL"))
    y = pd.Timestamp(d["closing"]).year
    payouts = {str(y + 1 + j): full[j] for j in range(5)} | {f"{y + 6}-{y + 10}": full[5:10].sum()}
    current = max(e.by_year(f1)[0] - assets["closing"], 0)
    mix = {k: v * assets["closing"] for k, v in a["closing_mix"].items()}

    # Next year's cost on today's position
    nxt_amort, nxt_edge = gain_loss_amortization(aoci["closing_net_loss"], c["pbo"], assets["closing"], acc["corridor"],
                                                 c["average_remaining_service"])
    paid1 = e.by_year(f1)[0]
    i1 = c["discount_rate"]
    nxt = {"service_cost": c["service_cost_next_year"],
           "interest_cost": (c["pbo"] + c["service_cost_next_year"]) * i1 - paid1 * ((1 + i1) ** 0.5 - 1),
           "prior_service_amortization": min(acc["prior_service_amortization"], aoci["closing_prior_service_cost"]),
           "net_loss_amortization": nxt_amort}
    settle = {"lump_sums": lump_sums, "threshold": sc + interest, "triggered": bool(lump_sums > sc + interest)}
    return {"opening": o, "closing": c, "pbo": pbo, "assets": assets, "pension_cost": cost, "oci": oci, "aoci": aoci,
            "corridor": {"edge": edge, "excess": max(abs(acc["opening_net_loss"]) - edge, 0),
                         "years": o["average_remaining_service"]},
            "funded_status": {"pbo": c["pbo"], "assets": assets["closing"], "shortfall": c["pbo"] - assets["closing"],
                              "current_liability": current, "noncurrent_liability": c["pbo"] - assets["closing"] - current,
                              "percent": assets["closing"] / c["pbo"], "opening_shortfall": o["pbo"] - a["opening"]},
            "expected_payments": payouts, "asset_classes": mix, "next_year_cost": nxt, "settlement": settle,
            "contribution_weight": weight / contributions}, f1


def finish_next_year(r, contributions, cfg):
    """Add the expected return once the funding result has given next year's contributions."""
    n, a = r["next_year_cost"], r["assets"]["closing"]
    paid = list(r["expected_payments"].values())[0]
    n["expected_return"] = -cfg["assumptions"]["expected_return"]["closing"] * (a + contributions * r["contribution_weight"] - paid / 2)
    n["total"] = sum(v for k, v in n.items() if k != "total")


def sensitivities(m, cfg, mort, mort_low, base):
    d = cfg["dates"]["closing"]
    disc, a = e.hqm_curve(d), e.on_date(cfg, d)
    sooner = {k: min(1.0, v * 1.25) for k, v in a["retirement"].items()}
    leave = {k: v * 1.25 for k, v in a["turnover"].items()}
    runs = [("Discount rate up 0.5 points", dict(shift=0.005)), ("Discount rate down 0.5 points", dict(shift=-0.005)),
            ("Pay growth up 0.5 points", dict(change={"salary_growth": a["salary_growth"] + 0.005})),
            ("Pay growth down 0.5 points", dict(change={"salary_growth": a["salary_growth"] - 0.005})),
            ("Death rates 10% lower", dict(mort=mort_low)),
            ("Early retirement 25% more common", dict(change={"retirement": sooner})),
            ("Turnover 25% higher", dict(change={"turnover": leave}))]
    out = []
    for name, kw in runs:
        pbo = value(m, d, cfg, kw.pop("mort", mort), disc, **kw)[0]
        out.append({"scenario": name, "pbo": pbo, "change": pbo - base, "percent": pbo / base - 1})
    return out


def tie_outs(r, per_member, contributions):
    p, a, fs, ao = r["pbo"], r["assets"], r["funded_status"], r["aoci"]
    cost, oci = r["pension_cost"], r["oci"]
    tests = {
        "PBO movement reaches the closing PBO": p["opening"] + p["service_cost"] + p["interest_cost"] + p["loss_experience"]
        + p["loss_discount_rate"] + p["loss_assumptions"] - p["benefits_paid"] - p["closing"],
        "Asset movement reaches the closing assets": a["opening"] + a["actual_return"] + a["contributions"] - a["benefits_paid"] - a["closing"],
        "Member results add up to the PBO": per_member - p["closing"],
        "Shortfall change equals cost plus OCI less contributions": fs["opening_shortfall"] + cost["total"] + oci["total"]
        - contributions - fs["shortfall"],
        "AOCI movement equals OCI": ao["closing_total"] - ao["opening_net_loss"] - ao["opening_prior_service_cost"] - oci["total"],
        "Asset classes add up to plan assets": sum(r["asset_classes"].values()) - a["closing"],
    }
    return [{"check": k, "difference": v, "ok": bool(abs(v) < 1)} for k, v in tests.items()]

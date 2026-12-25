"""Ind AS 19 and AS 15 figures, sensitivities and tie-out checks."""
import numpy as np

from .valuation import maturity_profile, summary, value


def sensitivities(members, date, a, rules, plan, steps, base):
    """Change one assumption at a time (Ind AS 19 para 145), then test the rule judgements."""
    def dbo(assume=a, r=rules, attribution=plan["ceiling_attribution"]):
        return float(value(members, date, assume, r, plan["retirement_age"], attribution)[0].dbo.sum())

    d, g, w, q = (steps[k] for k in ("discount_rate", "salary_growth", "attrition_relative",
                                     "mortality_relative"))
    assumption = {
        f"Discount rate +{d:.1%}": dbo(a.change(discount_rate=a.discount_rate + d)),
        f"Discount rate -{d:.1%}": dbo(a.change(discount_rate=a.discount_rate - d)),
        f"Salary growth +{g:.1%}": dbo(a.change(salary_growth=a.salary_growth + g)),
        f"Salary growth -{g:.1%}": dbo(a.change(salary_growth=a.salary_growth - g)),
        f"Attrition rates x {1 + w:.2f}": dbo(a.scale_attrition(1 + w)),
        f"Attrition rates x {1 - w:.2f}": dbo(a.scale_attrition(1 - w)),
        f"Mortality rates x {1 + q:.2f}": dbo(a.change(mortality_multiplier=a.mortality_multiplier * (1 + q))),
        f"Mortality rates x {1 - q:.2f}": dbo(a.change(mortality_multiplier=a.mortality_multiplier * (1 - q))),
    }
    judgement = {
        "Special allowance counted in full as wages (literal reading of s.2(88))":
            dbo(r={**rules, "wage_basis": "code_text"}),
        "Wages on the old basis (basic + DA)": dbo(r={**rules, "wage_basis": "basic_plus_da"}),
        "Ceiling raised to Rs 25 lakh": dbo(r={**rules, "ceiling": 2500000}),
        "No ceiling": dbo(r={**rules, "ceiling": np.inf}),
        "Vesting at 4 years 240 days instead of 5 years": dbo(r={**rules, "vesting_years": 4 + 240 / 365}),
        "Capped benefit spread evenly over all service": dbo(attribution="prorata"),
    }
    def rows(x):
        return [{"scenario": k, "dbo": v, "change": v - base, "percent": (v - base) / base}
                for k, v in x.items()]
    return {"assumptions": rows(assumption), "judgements": rows(judgement)}


def ind_as_19(mv, expected_contribution):
    o, f = mv["obligation"], mv["fund"]
    remeasured = o["loss_experience"] + o["loss_demographic"] + o["loss_financial"]
    net_interest = o["interest"] - f["interest"]
    profit_loss = o["service_cost"] + o["past_service_cost"] + net_interest
    oci = remeasured - f["return_above_interest"]
    return {
        "profit_and_loss": {"current_service_cost": o["service_cost"],
                            "past_service_cost": o["past_service_cost"],
                            "net_interest": net_interest, "total": profit_loss},
        "oci": {"loss_experience": o["loss_experience"], "loss_demographic": o["loss_demographic"],
                "loss_financial": o["loss_financial"],
                "return_above_interest": -f["return_above_interest"], "total": oci},
        "balance_sheet": {"obligation": o["closing"], "fund": f["closing"],
                          "net_liability": o["closing"] - f["closing"]},
        "net_liability_movement": {"opening": o["opening"] - f["opening"], "profit_and_loss": profit_loss,
                                   "oci": oci, "contributions": -f["contributions"],
                                   "closing": o["closing"] - f["closing"]},
        "expected_contribution_next_year": expected_contribution,
    }


def as_15(mv):
    """AS 15: gains and losses go to profit and loss; unvested past service cost is spread."""
    o, f, a = mv["obligation"], mv["fund"], mv["as15"]
    obligation_loss = o["loss_experience"] + o["loss_demographic"] + o["loss_financial"]
    asset_gain = f["actual_return"] - f["as15_expected_return"]
    recognised = o["past_service_cost"] - a["past_service_cost_unrecognised"]
    total = (o["service_cost"] + o["interest"] - f["as15_expected_return"]
             + obligation_loss - asset_gain + recognised)
    net = o["closing"] - f["closing"]
    return {
        "profit_and_loss": {"current_service_cost": o["service_cost"], "interest_cost": o["interest"],
                            "expected_return_on_assets": -f["as15_expected_return"],
                            "net_actuarial_loss": obligation_loss - asset_gain,
                            "past_service_cost_recognised": recognised, "total": total},
        "balance_sheet": {"obligation": o["closing"], "fund": f["closing"], "deficit": net,
                          "unrecognised_past_service_cost": -a["past_service_cost_unrecognised"],
                          "net_liability": net - a["past_service_cost_unrecognised"]},
        "fund": {"opening": f["opening"], "expected_return": f["as15_expected_return"],
                 "actuarial_gain": asset_gain, "contributions": f["contributions"],
                 "benefits_paid": -f["benefits_paid"], "closing": f["closing"]},
        "experience": {"obligation_loss": o["loss_experience"], "asset_gain": asset_gain},
    }


def tie_outs(mv, ind, igaap, per_member):
    """Every table must agree with the others to within one rupee."""
    o, f = mv["obligation"], mv["fund"]
    total = sum(v for k, v in o.items() if k not in ("closing", "benefits_paid")) - o["benefits_paid"]
    n = ind["net_liability_movement"]
    p = igaap["profit_and_loss"]
    gaps = {
        "Obligation movement adds to closing": total - o["closing"],
        "Member values add to closing obligation": per_member.dbo.sum() - o["closing"],
        "Fund movement adds to closing": f["opening"] + f["interest"] + f["return_above_interest"]
            + f["contributions"] - f["benefits_paid"] - f["closing"],
        "Ind AS 19 net liability rolls forward": sum(v for k, v in n.items() if k != "closing") - n["closing"],
        "AS 15 net liability rolls forward": o["opening"] - f["opening"] + p["total"]
            - f["contributions"] - igaap["balance_sheet"]["net_liability"],
        "AS 15 fund movement adds to closing": sum(v for k, v in igaap["fund"].items() if k != "closing")
            - f["closing"],
    }
    return [{"check": k, "difference": float(v), "ok": bool(abs(v) < 1)} for k, v in gaps.items()]


def rate_check(rate, duration, yields, tolerance):
    """Compare the discount rate with the government bond yield at the plan's duration."""
    terms = sorted(yields)
    at = float(np.interp(duration, terms, [yields[t] for t in terms]))
    return {"rate": rate, "duration": duration, "bond_yield": at, "bond_terms": terms,
            "ok": bool(abs(rate - at) <= tolerance)}


def closing_valuation(members, date, a, rules, plan):
    per_member, flows = value(members, date, a, rules, plan["retirement_age"], plan["ceiling_attribution"])
    return per_member, summary(per_member), maturity_profile(flows)

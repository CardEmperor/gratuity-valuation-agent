"""Synthetic census, exits, plan assets and planted data errors. No real person or employer."""
import numpy as np
import pandas as pd

from .data_checks import COLUMNS, PAY
from .valuation import YEAR, gratuity_wage, uncapped_benefit

SEED = 20260331
OPEN, CHANGE, CLOSE = (pd.Timestamp(d) for d in ("2025-03-31", "2025-11-21", "2026-03-31"))


def _days(rng, start, end, n):
    return pd.to_datetime(start) + pd.to_timedelta(rng.integers(0, (end - start).days + 1, n), "D")


def _pay(rng, age, n):
    """Monthly pay split. Basic is often under half of the total, which the Code now corrects for."""
    total = np.exp(rng.normal(10.75, 0.45, n)) * (1 + 0.025 * np.clip(age - 25, 0, 30))
    share = rng.uniform(0.28, 0.52, n)
    basic = total * share
    da = np.where(rng.random(n) < 0.35, 0.15 * basic, 0)
    pf = 0.12 * (basic + da)
    hra = 0.40 * basic
    conveyance = np.minimum(1600, 0.03 * total)
    special = np.clip(total - basic - da - pf - hra - conveyance, 0, None)
    pay = pd.DataFrame({"basic": basic, "da": da, "retaining_allowance": np.zeros(n), "hra": hra,
                        "conveyance": conveyance, "employer_pf": pf, "special_allowance": special})
    return pay.round(0)


def _people(rng, n, doj_start, doj_end, at, first_id):
    fixed = rng.random(n) < 0.12
    doj = pd.Series(np.where(rng.random(n) < 0.55,
                             _days(rng, max(doj_start, doj_end - pd.Timedelta(days=2200)), doj_end, n),
                             _days(rng, doj_start, doj_end, n)))
    recent = pd.Series(_days(rng, max(doj_start, doj_end - pd.Timedelta(days=600)), doj_end, n))
    doj = doj.where(~fixed, recent)
    joined_at = np.clip(rng.normal(27, 5, n), 19, 45)
    dob = doj - pd.to_timedelta((joined_at * YEAR).astype(int), "D")
    years = pd.Series(rng.choice([1, 2, 3], n, p=[0.3, 0.4, 0.3]))
    end = pd.Series([d + pd.DateOffset(years=int(y)) - pd.Timedelta(days=1) for d, y in zip(doj, years)])
    df = pd.DataFrame({
        "emp_id": [f"E{first_id + i:05d}" for i in range(n)],
        "gender": rng.choice(["M", "F"], n, p=[0.72, 0.28]), "dob": dob, "doj": doj,
        "employment_type": np.where(fixed, "FIXED_TERM", "PERMANENT"),
        "contract_end": end.where(fixed)})
    age = ((at - dob).dt.days / YEAR).to_numpy()
    df = pd.concat([df, _pay(rng, age, n)], axis=1)
    return df[(age < 59.9) & ~(fixed & (end <= at))].reset_index(drop=True)


def _text(df):
    out = df.copy()
    for c in ("dob", "doj", "contract_end", "exit_date"):
        if c in out:
            out[c] = out[c].dt.strftime("%Y-%m-%d").fillna("")
    for c in PAY + ["gratuity_paid"]:
        if c in out:
            out[c] = out[c].astype(int).astype(str)
    return out


def generate(out_dir, plan):
    rng = np.random.default_rng(SEED)
    opening = _people(rng, 1300, pd.Timestamp("1996-01-01"), OPEN, OPEN, 1)

    # One year on: exits by cause, then the 1 April 2025 pay rise for everyone
    year = opening.copy()
    n = len(year)
    rise = rng.normal(1.08, 0.02, n).clip(1.0, 1.15)
    year[PAY] = year[PAY].mul(rise, axis=0).round(0)
    age = ((OPEN - year.dob).dt.days / YEAR).to_numpy()
    sixty = year.dob.map(lambda d: d + pd.DateOffset(years=plan["retirement_age"]))
    draw = rng.random(n)
    leave_rate = np.where(age < 30, 0.14, np.where(age < 45, 0.08, 0.03))
    day = pd.Series(_days(rng, OPEN + pd.Timedelta(days=1), CLOSE, n))
    reason = pd.Series(np.where(draw < 0.003, "DEATH", np.where(draw < 0.003 + leave_rate, "RESIGNATION", "")))
    for due, label in ((year.contract_end, "CONTRACT_EXPIRY"), (sixty, "RETIREMENT")):
        first = (due <= CLOSE) & ((reason == "") | (due < day))
        reason, day = reason.where(~first, label), day.where(~first, due)
    exits = year[reason != ""].copy()
    exits["exit_date"], exits["exit_reason"] = day[reason != ""], reason[reason != ""]
    exits = exits.sort_values("exit_date").reset_index(drop=True)
    service = ((exits.exit_date - exits.doj).dt.days.to_numpy(float) + 1) / YEAR
    fixed = (exits.employment_type == "FIXED_TERM").to_numpy()
    paid = np.zeros(len(exits))
    for i, e in exits.iterrows():
        rules = plan["act_1972"] if e.exit_date < CHANGE else plan["code_2020"]
        wage = gratuity_wage(exits.loc[[i]], rules["wage_basis"])
        cause = "death" if e.exit_reason == "DEATH" else "other"
        paid[i] = min(uncapped_benefit(wage, service[[i]], cause, fixed[[i]], rules)[0], rules["ceiling"])
    exits["gratuity_paid"] = paid.round(0)

    joiners = _people(rng, 140, OPEN + pd.Timedelta(days=1), CLOSE, CLOSE, 5001)
    clean = pd.concat([year[reason == ""], joiners], ignore_index=True)

    opening, exits, clean = _text(opening), _text(exits), _text(clean)
    exits.loc[_vested_row(exits), "gratuity_paid"] = "50000"   # one wrong payment, left in place

    dirty, decisions, planted, clean = _plant(rng, clean, opening, exits)
    planted.append(("payment_differs", exits.emp_id[_vested_row(exits)]))

    truth = out_dir / "answer_key"
    truth.mkdir(parents=True, exist_ok=True)
    opening.to_csv(out_dir / "members_2025-03-31.csv", index=False)
    dirty.to_csv(out_dir / "members_2026-03-31.csv", index=False)
    exits.to_csv(out_dir / "exits_2025-26.csv", index=False)
    decisions.to_csv(out_dir / "data_decisions.csv", index=False)
    pd.DataFrame(planted, columns=["check", "emp_id"]).to_csv(truth / "planted_errors.csv", index=False)
    clean.to_csv(truth / "members_2026-03-31_clean.csv", index=False)
    pd.DataFrame([
        ("2025-03-31", "opening_fair_value", 185000000),
        ("2025-09-30", "employer_contribution", 15000000),
        ("2026-03-15", "employer_contribution", 25000000),
        ("2026-03-31", "closing_fair_value", 0),       # set below
    ], columns=["date", "item", "amount"]).to_csv(out_dir / "plan_assets_2025-26.csv", index=False)
    _set_closing_assets(out_dir, exits)
    return {"opening": len(opening), "closing": len(dirty), "exits": len(exits), "planted": len(planted)}


def _set_closing_assets(out_dir, exits):
    """Closing fund = opening + contributions - benefits + a 6.4% return on the average balance."""
    path = out_dir / "plan_assets_2025-26.csv"
    a = pd.read_csv(path).set_index("item")
    opening = a.amount["opening_fair_value"]
    net = a.amount["employer_contribution"].sum() - exits.gratuity_paid.astype(float).sum()
    a.loc["closing_fair_value", "amount"] = int(round(opening + net + 0.064 * (opening + net / 2), -3))
    a.reset_index()[["date", "item", "amount"]].to_csv(path, index=False)


def _vested_row(exits):
    """The first payment after the Code took effect: the row that carries the wrong amount."""
    paid = exits.gratuity_paid.astype(float)
    return exits.index[(exits.exit_date >= str(CHANGE.date())) & (paid > 0)][0]


def _plant(rng, clean, opening, exits):
    """Damage chosen rows, and write the decision that a (synthetic) HR team would send back."""
    clean = clean.copy()
    known = clean.index[clean.emp_id.isin(opening.emp_id) & (clean.employment_type == "PERMANENT")]
    picks = iter(rng.permutation(known))
    dirty, planted, decided = clean.copy(), [], []
    hr = "Synthetic HR contact"

    def spoil(check, i, field, bad, reason):
        planted.append((check, clean.emp_id[i]))
        decided.append((i, clean.emp_id[i], check, "CORRECT", field, clean.at[i, field], reason, hr))
        dirty.at[i, field] = bad

    i = next(picks); spoil("bad_dob", i, "dob", "", "Taken from the PF record")
    i = next(picks); spoil("bad_dob", i, "dob", "1988-02-31", "Impossible date; taken from the PF record")
    i = next(picks); spoil("bad_doj", i, "doj", "", "Taken from the appointment letter")
    i = next(picks); spoil("joined_after_valuation", i, "doj", "2026-07-01", "Typing error")
    planted.append(("doj_changed", clean.emp_id[i]))
    i = next(picks); spoil("dob_changed", i, "dob", str((pd.Timestamp(clean.dob[i]) - pd.DateOffset(years=2)).date()),
                           "Last year's date is right")
    i = next(picks); spoil("doj_changed", i, "doj", str((pd.Timestamp(clean.doj[i]) - pd.DateOffset(years=1)).date()),
                           "Last year's date is right")
    i = next(picks); spoil("joined_under_18", i, "dob", str((pd.Timestamp(clean.doj[i]) - pd.DateOffset(years=9)).date()),
                           "Wrong decade keyed")
    planted.append(("dob_changed", clean.emp_id[i]))
    i = next(picks); spoil("pay_looks_annual", i, "basic", str(int(clean.basic[i]) * 12), "Annual basic was entered")
    i = next(picks); spoil("zero_basic", i, "basic", "0", "Omitted from the payroll extract")
    i = next(picks); spoil("bad_pay", i, "hra", "N.A.", "Payroll register")
    i = next(picks); spoil("bad_employment_type", i, "employment_type", "PERM?", "Permanent employee")
    fixed = clean.index[clean.employment_type == "FIXED_TERM"]
    i, j = rng.permutation(fixed)[:2]
    spoil("no_contract_end", i, "contract_end", "", "From the contract")
    spoil("contract_ended", j, "contract_end", "2026-01-31", "January date was typed in error; end date taken from the contract")

    # Genuine oddities: true data that should only be queried
    i = next(picks)
    for t in (clean, dirty):
        t.at[i, "basic"] = str(int(round(int(t.at[i, "basic"]) * 1.7)))
    planted.append(("pay_jump", clean.emp_id[i]))
    i = next(picks)
    for t in (clean, dirty):
        t.at[i, "basic"] = str(int(round(int(t.at[i, "basic"]) * 0.8)))
    planted.append(("pay_drop", clean.emp_id[i]))
    i = next(picks)
    opening.drop(index=opening.index[opening.emp_id == clean.emp_id[i]], inplace=True)
    planted.append(("missing_last_year", clean.emp_id[i]))

    # A leaver nobody reported: under five years' service, so nothing was payable
    service = (OPEN - pd.to_datetime(clean.doj)).dt.days / YEAR
    i = next(k for k in picks if service[k] < 3)
    planted.append(("unexplained_leaver", clean.emp_id[i]))
    decided.append((None, clean.emp_id[i], "unexplained_leaver", "ACCEPT", "", "",
                    "Resigned 14 Jul 2025 with under 5 years' service; no gratuity due", hr))
    clean, dirty = clean.drop(index=i), dirty.drop(index=i)

    # Extra rows that should not be there
    extra = []
    i = next(picks); extra.append(("duplicate_id", clean.loc[i]))
    i = next(picks); extra.append(("possible_duplicate_person", clean.loc[i].replace({clean.emp_id[i]: "E09001"})))
    planted.append(("missing_last_year", "E09001"))    # the invented ID is also new to the file
    gone = exits[(exits.employment_type == "PERMANENT") & exits.emp_id.isin(opening.emp_id)].iloc[3]
    extra.append(("left_but_listed", gone[COLUMNS]))

    position = {i: k + 2 for k, i in enumerate(dirty.index)}
    dirty = pd.concat([dirty, pd.DataFrame([r for _, r in extra])], ignore_index=True)
    rows = [(position.get(i, 0), *rest) for i, *rest in decided]
    for k, (check, r) in enumerate(extra):
        planted.append((check, r.emp_id))
        rows.append((len(position) + 2 + k, r.emp_id, check, "EXCLUDE", "", "",
                     {"duplicate_id": "Row exported twice", "possible_duplicate_person": "Same person, old ID",
                      "left_but_listed": "Has left; see the exits list"}[check], hr))
    decisions = pd.DataFrame(rows, columns=["row", "emp_id", "check", "action", "field", "value",
                                            "reason", "decided_by"])
    return dirty[COLUMNS], decisions, planted, clean[COLUMNS]

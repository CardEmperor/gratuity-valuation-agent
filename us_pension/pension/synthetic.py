"""Makes two years of invented member data, the year's events and payments, and plants known errors."""
import numpy as np
import pandas as pd

from .checks import COLUMNS
from .engine import on_date


def _people(rng, n, ages, svc_max, svc_min, v, sex_f=0.45):
    age = rng.uniform(*ages, n)
    svc = np.minimum(rng.uniform(svc_min, svc_max, n), age - 21)
    dob = v - pd.to_timedelta((age * 365.25).astype(int), "D")
    hire = v - pd.to_timedelta((np.maximum(svc, svc_min) * 365.25).astype(int), "D")
    return dob, hire, np.where(rng.random(n) < sex_f, "F", "M"), age, svc


def generate(folder, cfg, seed=715):
    rng = np.random.default_rng(seed)
    v0, v1 = (pd.Timestamp(cfg["dates"][k]) for k in ("opening", "closing"))
    pen, cb, lim = cfg["plan"]["pension"], cfg["plan"]["cash_balance"], cfg["limits"]["compensation"]
    cutoff = pd.Timestamp(pen["hired_before"])
    frames = []

    def frame(n, **kw):
        f = pd.DataFrame({c: kw.get(c, "") for c in COLUMNS if c != "emp_id"}, index=range(n))
        frames.append(f)

    # Opening census
    n = 430
    dob, hire, sex, age, _ = _people(rng, n, (37, 64.4), 38, 13.1, v0)
    pay = np.exp(rng.normal(11.35, 0.33, n)); pay[:6] = [410000, 372000, 395000, 520000, 361000, 455000]
    hist = pay[:, None] / np.cumprod(1 + rng.normal(0.034, 0.008, (n, 4)), axis=1)
    frame(n, status="ACTIVE", group="PENSION", sex=sex, dob=dob, hire_date=hire, pay=pay.round(0),
          **{f"pay_prior{j + 1}": hist[:, j].round(0) for j in range(4)})
    n = 640
    dob, hire, sex, age, svc = _people(rng, n, (23, 62), 12.9, 0.05, v0)
    pay = np.exp(rng.normal(11.05, 0.32, n)); pay[:3] = [380000, 362000, 402000]
    account = np.zeros(n)
    for j in range(13):                                    # past credits: a part year first, then whole years
        served = np.clip(svc - (12 - j), 0, 1)
        credit = np.where(np.floor(svc - (12 - j)) >= 10, 0.065, 0.05)
        account = account * 1.045 + served * credit * np.minimum(pay, 345000) / 1.033 ** (12 - j)
    frame(n, status="ACTIVE", group="CASH_BALANCE", sex=sex, dob=dob, hire_date=hire, pay=pay.round(0), account=account.round(2))
    n = 210
    dob, hire, sex, *_ = _people(rng, n, (38, 64.5), 20, 13.1, v0)
    frame(n, status="DEFERRED", group="PENSION", sex=sex, dob=dob, hire_date=hire, benefit=np.exp(rng.normal(8.75, 0.45, n)).round(0))
    n = 540
    dob, hire, sex, age, _ = _people(rng, n, (58, 91), 58, 30, v0, 0.4)
    joint = rng.random(n) < 0.45
    gap = pd.to_timedelta((rng.normal(2, 3, n) * 365.25).astype(int), "D")
    bene = pd.Series(np.where(sex == "M", dob + gap, dob - gap)).dt.strftime("%Y-%m-%d").where(joint, "")
    frame(n, status="RETIRED", group="PENSION", sex=sex, dob=dob, hire_date=hire, benefit=np.exp(rng.normal(9.5, 0.5, n)).round(0),
          form=np.where(joint, "JS50", "LIFE"), bene_sex=np.where(joint, np.where(sex == "M", "F", "M"), ""), bene_dob=bene)
    n = 60
    dob, _, _, *_ = _people(rng, n, (62, 92), 5, 1, v0)
    frame(n, status="SURVIVOR", group="PENSION", sex=np.where(rng.random(n) < 0.85, "F", "M"), dob=dob, benefit=np.exp(rng.normal(8.9, 0.45, n)).round(0))
    c0 = pd.concat(frames, ignore_index=True)
    c0.insert(0, "emp_id", [f"M{i:05d}" for i in range(1, len(c0) + 1)])

    # The year 2025
    keep, events, payments = [], [], []
    a = on_date(cfg, cfg["dates"]["opening"])
    turnover, retire = a["turnover"], a["retirement"]
    for r in c0.to_dict("records"):
        when = v0 + pd.Timedelta(days=int(rng.integers(5, 360)))
        part = (when - v0).days / 365
        x = (v0 - r["dob"]).days / 365.25 + 0.5
        u = rng.random()
        new = dict(r)
        annual_q = min(0.5, 0.0028 * 1.105 ** max(x - 50, -20))

        def event(kind, amount=0.0, credit=0.0):
            events.append((r["emp_id"], kind, f"{when:%Y-%m-%d}", round(amount, 2), round(credit, 2)))

        def pays(amount):
            if amount > 0:
                payments.append((r["emp_id"], "PENSION", round(amount, 2)))

        if r["status"] in ("RETIRED", "SURVIVOR"):
            if u < annual_q:
                pays(r["benefit"] * part)
                if r["form"] == "JS50":
                    event("DEATH_SURVIVOR")
                    half = round(r["benefit"] * pen["survivor_share"], 0)
                    payments.append((r["emp_id"], "SURVIVOR", round(half * (1 - part), 2)))
                    keep.append({**r, "status": "SURVIVOR", "benefit": half, "sex": r["bene_sex"], "dob": pd.Timestamp(r["bene_dob"]),
                                 "form": "", "bene_sex": "", "bene_dob": "", "hire_date": ""})
                else:
                    event("DEATH")
                continue
            pays(r["benefit"]); keep.append(new); continue
        if r["status"] == "DEFERRED":
            if x + 0.5 >= 65:
                event("RETIRED"); pays(r["benefit"] * (1 - part)); new.update(status="RETIRED", form="LIFE")
            keep.append(new); continue
        svc = (when - r["hire_date"]).days / 365.25
        raise_ = 1 + rng.normal(0.037, 0.012)
        rate = turnover["under_30"] if x < 30 else turnover["age_30_to_39"] if x < 40 else turnover["age_40_plus"]
        if x >= 55 and svc >= 10:
            rate = 1.0 if x + 0.5 >= 65 else retire[int(x)]
        if u < rate + 0.0015:
            if r["group"] == "CASH_BALANCE":
                credit = (0.065 if svc >= 10 else 0.05) * min(r["pay"] * raise_, lim[2025]) * part
                amount = r["account"] * (1 + cb["interest_credit"]) ** part + credit
                event("LUMP_SUM", amount, credit) if svc >= 3 else event("TERMINATED_NONVESTED")
                continue
            fae = np.mean([min(r[c], lim[2024 - j]) for j, c in enumerate(["pay", "pay_prior1", "pay_prior2", "pay_prior3", "pay_prior4"])])
            b = pen["accrual_rate"] * min(svc, 35) * fae
            new.update({c: "" for c in COLUMNS if c.startswith("pay")})
            if x >= 55:
                js = rng.random() < 0.5
                b = round(b * (1 - 0.05 * max(65 - x, 0)) * (0.9 if js else 1), 0)
                event("RETIRED"); pays(b * (1 - part))
                new.update(status="RETIRED", benefit=b, form="JS50" if js else "LIFE")
                if js:
                    new.update(bene_sex="F" if r["sex"] == "M" else "M", bene_dob=f"{r['dob'] + pd.Timedelta(days=700):%Y-%m-%d}")
            else:
                event("TERMINATED_DEFERRED"); new.update(status="DEFERRED", benefit=round(b, 0))
            keep.append(new); continue
        for j in (4, 3, 2, 1):
            new[f"pay_prior{j}"] = r["pay" if j == 1 else f"pay_prior{j - 1}"] if r["group"] == "PENSION" else ""
        new["pay"] = round(r["pay"] * raise_, 0)
        if r["group"] == "CASH_BALANCE":
            end = (v1 - r["hire_date"]).days / 365.25
            new["account"] = round(r["account"] * 1.045 + (0.065 if end >= 10 else 0.05) * min(new["pay"], lim[2025]), 2)
        keep.append(new)
    c1 = pd.DataFrame(keep)
    n = 78
    age = rng.uniform(22, 55, n)
    hire = v0 + pd.to_timedelta(rng.integers(5, 360, n), "D")
    pay = np.exp(rng.normal(11.0, 0.3, n)).round(0)
    part = (v1 - hire).days.to_numpy() / 365
    joiners = pd.DataFrame({c: [""] * n for c in COLUMNS})
    joiners = joiners.assign(emp_id=[f"M{i:05d}" for i in range(len(c0) + 1, len(c0) + n + 1)], status="ACTIVE", group="CASH_BALANCE",
                             sex=np.where(rng.random(n) < 0.45, "F", "M"), dob=hire - pd.to_timedelta((age * 365.25).astype(int), "D"),
                             hire_date=hire, pay=pay, account=(0.05 * pay * part).round(2))
    c1 = pd.concat([c1, joiners], ignore_index=True)

    ev = pd.DataFrame(events, columns=["emp_id", "event", "event_date", "amount", "credit"])
    pay_file = pd.DataFrame(payments, columns=["emp_id", "kind", "amount"])
    c1, ev, key = _plant(c1, ev, c0, cutoff)
    out = lambda d: d.assign(**{c: pd.to_datetime(d[c], errors="coerce").dt.strftime("%Y-%m-%d").fillna("") if c in ("dob", "hire_date") else d[c]
                                for c in d.columns})
    folder.mkdir(parents=True, exist_ok=True)
    out(c0).to_csv(folder / "members_2024-12-31.csv", index=False)
    text = out(c1)
    for i, field, value in key.pop("raw"):
        text.loc[i, field] = value
    text.to_csv(folder / "members_2025-12-31.csv", index=False)
    ev.to_csv(folder / "events_2025.csv", index=False)
    pay_file.to_csv(folder / "payments_2025.csv", index=False)
    decisions = pd.DataFrame(key["decisions"], columns=["row", "emp_id", "check", "action", "field", "value", "reason", "decided_by"])
    decisions.to_csv(folder / "data_decisions.csv", index=False)
    pd.DataFrame(key["planted"], columns=["emp_id", "check", "severity"]).to_csv(folder / "answer_key.csv", index=False)
    return f"{len(c0):,} members at the start, {len(text):,} at the end, {len(key['planted'])} planted errors"


def _plant(c1, ev, c0, cutoff):
    """Break known records in this year's census, and record how the (fictional) HR team resolved each."""
    known = set(c0.emp_id) - set(ev.emp_id)
    pick = lambda q, k: c1.index[q & c1.emp_id.isin(known)][k]
    cash, pens = (c1.status == "ACTIVE") & (c1.group == "CASH_BALANCE"), (c1.status == "ACTIVE") & (c1.group == "PENSION")
    ret, dv = c1.status == "RETIRED", c1.status == "DEFERRED"
    who, planted, decisions, raw = "R. Alvarez, HR (fictional)", [], [], []
    day = lambda d: f"{pd.Timestamp(d):%Y-%m-%d}"

    def fix(i, field, bad, check, reason, right=None, also=()):
        good = right if right is not None else c1.at[i, field]
        raw.append((i, field, bad))
        for name in (check, *also):
            planted.append((c1.emp_id[i], name, "BLOCK"))
            decisions.append((i + 2, c1.emp_id[i], name, "CORRECT", field, good, reason, who))

    i = pick(cash, 20); fix(i, "dob", "1985-02-30", "bad_dob", "Birth certificate on file", day(c1.dob[i]))
    i = pick(cash, 45); fix(i, "pay", str(int(c1.pay[i] * 10)), "pay_out_by_ten", "Extra zero; payroll register checked", also=("account_does_not_roll",))
    i = pick(cash, 90); fix(i, "account", str(round(c1.account[i] * 0.72, 2)), "account_does_not_roll", "Record-keeper statement")
    i = pick(cash, 130); fix(i, "sex", "", "bad_sex", "HR record")
    i = pick(pens, 33); fix(i, "pay_prior2", "", "missing_pay_history", "Form W-2 for the year")
    i = pick(pens, 70); fix(i, "group", "CASH_BALANCE", "wrong_benefit_group", "Hired before the 2012 cutoff", also=("bad_account",))
    i = pick(pens, 101); fix(i, "hire_date", day(c1.hire_date[i] - pd.Timedelta(days=1461)), "hire_date_changed", "Offer letter", day(c1.hire_date[i]))
    i = pick(dv, 12); fix(i, "benefit", "", "missing_benefit", "Benefit statement at termination")
    i = pick(ret, 40); fix(i, "benefit", str(int(c1.benefit[i] * 1.25)), "benefit_changed", "No increase was granted; trustee payment file")
    i = pick(ret & (c1.form == "JS50"), 25); fix(i, "bene_dob", "", "missing_beneficiary", "Election form")

    # A second copy of one member, and a member who left but is still listed
    n = len(c1)
    c1.loc[n] = c1.loc[pick(cash, 200)].to_numpy()
    planted.append((c1.emp_id[n], "duplicate_id", "BLOCK"))
    decisions.append((n + 2, c1.emp_id[n], "duplicate_id", "EXCLUDE", "", "", "Same person loaded twice", who))
    gone = ev[ev.event == "LUMP_SUM"].emp_id.iloc[7]
    c1.loc[n + 1] = c0[c0.emp_id == gone].iloc[0].to_numpy()
    planted.append((gone, "left_but_listed", "BLOCK"))
    decisions.append((n + 3, gone, "left_but_listed", "EXCLUDE", "", "", "Lump sum paid in 2025; trustee confirmed", who))
    decisions.append((n + 3, gone, "account_does_not_roll", "EXCLUDE", "", "", "Lump sum paid in 2025; trustee confirmed", who))
    planted.append((gone, "account_does_not_roll", "BLOCK"))
    # Points for query only
    i = ev.index[ev.event == "LUMP_SUM"][3]
    ev.loc[i, "amount"] = round(ev.amount[i] * 1.06, 2)
    planted.append((ev.emp_id[i], "lump_sum_differs", "QUERY"))
    return c1, ev, {"planted": planted, "decisions": decisions, "raw": raw}

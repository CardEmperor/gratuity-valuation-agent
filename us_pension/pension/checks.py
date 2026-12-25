"""Member-data checks for the US plan. Uses the same gate as the gratuity engine: BLOCK stops, QUERY reports."""
import numpy as np
import pandas as pd

PAY = ["pay", "pay_prior1", "pay_prior2", "pay_prior3", "pay_prior4"]
COLUMNS = ["emp_id", "status", "group", "sex", "dob", "hire_date"] + PAY + ["account", "benefit", "form",
                                                                          "bene_sex", "bene_dob"]
DATES, NUMBERS = ["dob", "hire_date", "bene_dob"], PAY + ["account", "benefit"]
EVENTS = {"RETIRED", "TERMINATED_DEFERRED", "TERMINATED_NONVESTED", "LUMP_SUM", "DEATH", "DEATH_SURVIVOR"}
STAYS = {"RETIRED", "TERMINATED_DEFERRED", "DEATH_SURVIVOR"}       # the person stays in the census


def typed(raw):
    df = raw.copy()
    for c in DATES:
        df[c] = pd.to_datetime(df[c], format="%Y-%m-%d", errors="coerce")
    for c in NUMBERS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def check(raw, prior, events, payments, cfg, val_date, prior_date):
    """Compare the census with itself, last year's census, the year's events and the payments made."""
    m, v, v0 = typed(raw), pd.Timestamp(val_date), pd.Timestamp(prior_date)
    pen, cb = cfg["plan"]["pension"], cfg["plan"]["cash_balance"]
    cutoff, nra = pd.Timestamp(pen["hired_before"]), cfg["plan"]["normal_retirement_age"]
    found = []

    def flag(mask, name, severity, detail):
        for i in m.index[np.asarray(mask, bool)]:
            found.append((m.row[i], m.emp_id[i], name, severity, detail(i) if callable(detail) else detail))

    act, ret = m.status == "ACTIVE", m.status.isin(["RETIRED", "SURVIVOR"])
    pens, cash = act & (m.group == "PENSION"), act & (m.group == "CASH_BALANCE")
    age = (v - m.dob).dt.days / 365.25
    flag(m.emp_id.str.strip() == "", "missing_id", "BLOCK", "No member ID")
    flag(m.emp_id.duplicated() & (m.emp_id != ""), "duplicate_id", "BLOCK", "Member ID already appears higher in the file")
    flag(~m.status.isin(["ACTIVE", "DEFERRED", "RETIRED", "SURVIVOR"]), "bad_status", "BLOCK",
         lambda i: f"Unknown status '{m.status[i]}'")
    flag(~m.sex.isin(["M", "F"]), "bad_sex", "BLOCK", lambda i: f"Sex is '{m.sex[i]}'; it selects the mortality table")
    flag(m.dob.isna(), "bad_dob", "BLOCK", lambda i: f"Birth date missing or invalid: '{raw.dob[i]}'")
    flag(act & m.hire_date.isna(), "bad_hire_date", "BLOCK", lambda i: f"Hire date missing or invalid: '{raw.hire_date[i]}'")
    flag(act & (m.hire_date > v), "hired_after_valuation", "BLOCK", lambda i: f"Hired {m.hire_date[i]:%d %b %Y}")
    hire_age = (m.hire_date - m.dob).dt.days / 365.25
    flag(act & (hire_age < 16), "hired_too_young", "BLOCK", lambda i: f"Age at hire {hire_age[i]:.1f}")
    flag(act & m.hire_date.notna() & ((m.group == "PENSION") != (m.hire_date < cutoff)), "wrong_benefit_group", "BLOCK",
         lambda i: f"Hired {m.hire_date[i]:%d %b %Y} but recorded as {m.group[i]}")
    flag(act & ~(m.pay > 0), "bad_pay", "BLOCK", lambda i: f"Pay is '{raw.pay[i]}'")
    flag(pens & (m[PAY[1:]].isna() | (m[PAY[1:]] <= 0)).any(axis=1), "missing_pay_history", "BLOCK",
         "Final average pay needs five years of pay")
    flag(cash & (m.account.isna() | (m.account < 0)), "bad_account", "BLOCK", lambda i: f"Account is '{raw.account[i]}'")
    flag((ret | (m.status == "DEFERRED")) & ~(m.benefit > 0), "missing_benefit", "BLOCK",
         lambda i: f"Annual benefit is '{raw.benefit[i]}'")
    flag((m.status == "RETIRED") & ~m.form.isin(["LIFE", "JS50"]), "bad_form", "BLOCK", lambda i: f"Payment form is '{m.form[i]}'")
    flag((m.form == "JS50") & m.bene_dob.isna(), "missing_beneficiary", "BLOCK", "Joint pension without a beneficiary birth date")
    flag(age > 105, "very_old", "QUERY", lambda i: f"Age {age[i]:.1f}; confirm the member is alive")
    flag(act & (age >= nra + 5), "active_long_past_65", "QUERY", lambda i: f"Still active at {age[i]:.1f}")
    flag((m.status == "DEFERRED") & (age >= nra + 1), "deferred_past_65", "QUERY",
         lambda i: f"Age {age[i]:.1f} and not yet paid; benefit treated as payable now")
    same = m.duplicated(["dob", "sex", "hire_date", "status"]) & ~m.emp_id.duplicated() & act & m.dob.notna()
    flag(same, "possible_duplicate_person", "BLOCK", "Same birth date, hire date and sex as another ID")

    # Against last year
    p = typed(prior).drop_duplicates("emp_id").set_index("emp_id")
    old = p.reindex(m.emp_id).reset_index(drop=True).set_axis(m.index)
    known = m.emp_id.isin(p.index) & (m.emp_id != "")
    ev = events.drop_duplicates("emp_id").set_index("emp_id")
    event = m.emp_id.map(ev.event).fillna("")
    turned = (m.status == "SURVIVOR") & (old.status != "SURVIVOR")
    for c, name in (("dob", "dob_changed"), ("hire_date", "hire_date_changed")):
        flag(known & ~turned & m[c].notna() & old[c].notna() & (m[c] != old[c]), name, "BLOCK",
             lambda i, c=c: f"Was {old.at[i, c]:%d %b %Y} last year, now {m.at[i, c]:%d %b %Y}")
    ratio = m.pay / old.pay
    both = known & act & (old.status == "ACTIVE")
    flag(both & (ratio >= 5), "pay_out_by_ten", "BLOCK", lambda i: f"Pay is {ratio[i]:.1f} times last year")
    flag(both & (ratio >= 1.4) & (ratio < 5), "pay_jump", "QUERY", lambda i: f"Pay up {ratio[i] - 1:.0%} on last year")
    flag(both & (ratio < 0.8) & (ratio > 0), "pay_drop", "QUERY", lambda i: f"Pay down {1 - ratio[i]:.0%} on last year")
    due = expected_account(m, old, cfg, v)
    flag(both & cash & (np.abs(m.account - due) > np.maximum(50, 0.01 * due)), "account_does_not_roll", "BLOCK",
         lambda i: f"Account is ${m.account[i]:,.0f}; last year plus interest and pay credits gives ${due[i]:,.0f}")
    steady = known & (m.status == old.status) & (ret | (m.status == "DEFERRED"))
    flag(steady & (np.abs(m.benefit / old.benefit - 1) > 0.001), "benefit_changed", "BLOCK",
         lambda i: f"Annual benefit was ${old.benefit[i]:,.0f}, now ${m.benefit[i]:,.0f}; the plan has no increases")
    want = {"RETIRED": "RETIRED", "TERMINATED_DEFERRED": "DEFERRED", "DEATH_SURVIVOR": "SURVIVOR"}
    top = most_credited(m, cfg, v)
    flag(cash & ~known & (m.hire_date > v0) & (m.account > np.maximum(500, 2 * top)), "account_too_large", "BLOCK",
         lambda i: f"Account is ${m.account[i]:,.0f}; pay and service give at most about ${top[i]:,.0f}")
    moved = known & (m.status != old.status) & (event.map(want).fillna("") != m.status)
    flag(moved, "unexplained_status_change", "BLOCK", lambda i: f"{old.status[i]} last year, {m.status[i]} now, no matching event")
    flag(event.isin(EVENTS - STAYS), "left_but_listed", "BLOCK", lambda i: f"Events file says {event[i]}")
    flag(~known & (m.emp_id != "") & ~(act & (m.hire_date > v0)), "missing_last_year", "QUERY", "Not in last year's census")
    gone = ev.index[ev.event.isin(EVENTS - STAYS)]
    for emp in p.index.difference(m.emp_id).difference(gone):
        found.append((0, emp, "unexplained_leaver", "BLOCK", "In last year's census, but in neither this year's census nor the events"))

    # Last year's accounts, which this year's figures are built on. Row 0: accept these by member, or correct the file
    top = most_credited(p, cfg, v0)
    for emp in p.index[(p.status == "ACTIVE") & (p.group == "CASH_BALANCE") & (p.account > np.maximum(500, 2 * top))]:
        found.append((0, emp, "opening_account_too_large", "BLOCK",
                      f"Last year's account was ${p.account[emp]:,.0f}; pay and service give at most about ${top[emp]:,.0f}"))

    # Lump sums and pension payments
    for e in events.itertuples():
        if e.emp_id not in p.index:
            continue
        o, when = p.loc[e.emp_id], pd.Timestamp(e.event_date)
        if e.event == "LUMP_SUM" and not o.account > 0:
            found.append((e.row, e.emp_id, "lump_sum_not_from_account", "QUERY",
                          f"Paid ${float(e.amount):,.0f} to a {o.status.lower()} member with no cash balance account"))
        elif e.event == "LUMP_SUM":
            years = (when - v0).days / 365
            service = (when - o.hire_date).days / 365.25
            fair = o.account * (1 + cb["interest_credit"]) ** years + float(e.credit)
            if service < cb["vesting_years"]:
                found.append((e.row, e.emp_id, "paid_before_vesting", "QUERY", f"Paid ${float(e.amount):,.0f} after {service:.1f} years; vesting takes 3"))
            if abs(float(e.amount) - fair) > max(50, 0.01 * fair):
                found.append((e.row, e.emp_id, "lump_sum_differs", "QUERY", f"Paid ${float(e.amount):,.0f}; the account was ${fair:,.0f}"))
    paid = payments.groupby("emp_id").amount.sum()
    full = p[p.status.isin(["RETIRED", "SURVIVOR"])].index.intersection(m.emp_id[ret]).difference(ev.index)
    for emp in full:
        got, owed = paid.get(emp, 0.0), p.benefit[emp]
        if abs(got - owed) > max(50, 0.01 * owed):
            found.append((0, emp, "pension_paid_differs", "QUERY", f"Paid ${got:,.0f} in the year; the census benefit is ${owed:,.0f}"))
    return pd.DataFrame(found, columns=["row", "emp_id", "check", "severity", "detail"])


def most_credited(df, cfg, when):
    """What an account could hold if today's pay and the higher pay credit had applied since hire."""
    cb = cfg["plan"]["cash_balance"]
    years = (when - df.hire_date).dt.days / 365.25 + 1
    pay = np.minimum(df.pay, cfg["limits"]["compensation"][when.year])
    i = cb["interest_credit"]
    return max(cb["pay_credits"].values()) * pay * ((1 + i) ** years - 1) / i


def expected_account(m, old, cfg, v):
    """Last year's account with interest and this year's pay credit."""
    cb = cfg["plan"]["cash_balance"]
    limit = cfg["limits"]["compensation"][v.year]
    svc = (v - m.hire_date).dt.days / 365.25
    rate = np.where(svc >= 10, cb["pay_credits"]["from_10_years"], cb["pay_credits"]["under_10_years"])
    return old.account * (1 + cb["interest_credit"]) + rate * np.minimum(m.pay, limit)

"""Word report and Excel workbook. Money is shown in Rs lakh."""
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

BANNER = {
    "DRAFT": "DRAFT: not reviewed or signed by an actuary. Do not use in financial statements.",
    "STALE": "NOT VALID: the figures or inputs changed after the actuary signed. Sign-off is needed again.",
    "REJECTED": "REJECTED by the actuary. Do not use.",
    "APPROVED": "Approved by the actuary named below.",
}


def lakh(x):
    v = round(x / 1e5, 2) + 0.0
    return f"({abs(v):,.2f})" if v < 0 else f"{v:,.2f}"


def _pct(x):
    return f"{x:.2%}"


def tables(r):
    """Every table in the report, as (title, reference, header, rows). Rows hold text or rupees."""
    o, f, i, a = r["movement"]["obligation"], r["movement"]["fund"], r["ind_as_19"], r["as_15"]
    c, am = r["closing_summary"], r["movement"]["amendment"]
    sets = r["assumptions"]
    y0, y1 = (f"{pd.Timestamp(r[k]):%d %b %Y}" for k in ("opening_date", "closing_date"))
    money = "Rs lakh"
    pl, oci, bs = i["profit_and_loss"], i["oci"], i["balance_sheet"]
    apl, abs_, af = a["profit_and_loss"], a["balance_sheet"], a["fund"]
    n = i["net_liability_movement"]
    names = {"opening": y0, "amendment": "21 Nov 2025", "closing": y1}

    data = [
        ("Members valued", f"{c['members']:,}"), ("Total monthly gratuity wages (Rs lakh)", lakh(c["total_monthly_wage"])),
        ("Average age (years)", f"{c['average_age']:.1f}"),
        ("Average past service (years)", f"{c['average_past_service']:.1f}"),
        ("Records received", f"{r['data']['rows_received']:,}"),
        ("Blocking findings / corrected / excluded / accepted",
         "{blocking} / {corrected} / {excluded} / {accepted}".format(**r["data"])),
        ("Queries raised / still open", "{queries} / {queries_open}".format(**r["data"]))]
    assume = [(label,) + tuple(fmt(sets[k]) for k in names) for label, fmt in (
        ("Discount rate", lambda s: _pct(s["discount_rate"])),
        ("Salary growth", lambda s: _pct(s["salary_growth"])),
        ("Attrition, under 30", lambda s: _pct(s["attrition"]["under_30"])),
        ("Attrition, 30 to 44", lambda s: _pct(s["attrition"]["age_30_to_44"])),
        ("Attrition, 45 and over", lambda s: _pct(s["attrition"]["age_45_plus"])),
        ("Mortality", lambda s: f"{s['mortality_multiplier']:.0%} of IALM 2012-14 Ult."),
        ("Disability loading on mortality", lambda s: _pct(s["disability_loading"])),
        ("Retirement age", lambda s: str(r["plan"]["retirement_age"])))]
    return {
        "data": ("Data summary", "APS 27 s.9.1", ("Item", "Value"), data),
        "assumptions": ("Actuarial assumptions", "Ind AS 19 para 144; AS 15 para 120(l)",
                        ("Assumption", *names.values()), assume),
        "obligation": ("Movement in the obligation", "Ind AS 19 paras 140-141; AS 15 para 120(c)",
                       ("Item", money), [
            (f"Opening, {y0}", o["opening"]), ("Current service cost", o["service_cost"]),
            ("Interest cost", o["interest"]), ("Past service cost (Labour Codes)", o["past_service_cost"]),
            ("Loss/(gain): experience", o["loss_experience"]),
            ("Loss/(gain): demographic assumptions", o["loss_demographic"]),
            ("Loss/(gain): financial assumptions", o["loss_financial"]),
            ("Benefits paid", -o["benefits_paid"]), (f"Closing, {y1}", o["closing"])]),
        "fund": ("Movement in the fund", "Ind AS 19 paras 140-141", ("Item", money), [
            (f"Opening, {y0}", f["opening"]), ("Interest income", f["interest"]),
            ("Return above/(below) interest income", f["return_above_interest"]),
            ("Employer contributions", f["contributions"]), ("Benefits paid", -f["benefits_paid"]),
            (f"Closing, {y1}", f["closing"])]),
        "indas_bs": ("Ind AS 19: balance sheet", "Ind AS 19 para 63", ("Item", money), [
            ("Obligation", bs["obligation"]), ("Fair value of the fund", -bs["fund"]),
            ("Net liability/(asset)", bs["net_liability"])]),
        "indas_pl": ("Ind AS 19: profit and loss", "Ind AS 19 para 120", ("Item", money), [
            ("Current service cost", pl["current_service_cost"]), ("Past service cost", pl["past_service_cost"]),
            ("Net interest", pl["net_interest"]), ("Total", pl["total"])]),
        "indas_oci": ("Ind AS 19: other comprehensive income", "Ind AS 19 paras 120(c), 127", ("Item", money), [
            ("Loss/(gain): experience", oci["loss_experience"]),
            ("Loss/(gain): demographic assumptions", oci["loss_demographic"]),
            ("Loss/(gain): financial assumptions", oci["loss_financial"]),
            ("Fund return (above)/below interest income", oci["return_above_interest"]),
            ("Total loss/(gain)", oci["total"])]),
        "indas_net": ("Ind AS 19: movement in the net liability", "Ind AS 19 para 140(a)", ("Item", money), [
            (f"Opening, {y0}", n["opening"]), ("Charged to profit and loss", n["profit_and_loss"]),
            ("Charged to other comprehensive income", n["oci"]), ("Employer contributions", n["contributions"]),
            (f"Closing, {y1}", n["closing"])]),
        "as15_bs": ("AS 15: balance sheet", "AS 15 paras 55, 120(f)", ("Item", money), [
            ("Obligation", abs_["obligation"]), ("Fair value of the fund", -abs_["fund"]),
            ("Unrecognised past service cost", abs_["unrecognised_past_service_cost"]),
            ("Net liability/(asset)", abs_["net_liability"])]),
        "as15_pl": ("AS 15: profit and loss", "AS 15 paras 61, 120(g)", ("Item", money), [
            ("Current service cost", apl["current_service_cost"]), ("Interest cost", apl["interest_cost"]),
            ("Expected return on the fund", apl["expected_return_on_assets"]),
            ("Net actuarial loss/(gain)", apl["net_actuarial_loss"]),
            ("Past service cost recognised", apl["past_service_cost_recognised"]), ("Total", apl["total"])]),
        "as15_fund": ("AS 15: movement in the fund", "AS 15 para 120(e)", ("Item", money), [
            (f"Opening, {y0}", af["opening"]), ("Expected return", af["expected_return"]),
            ("Actuarial gain/(loss)", af["actuarial_gain"]), ("Employer contributions", af["contributions"]),
            ("Benefits paid", af["benefits_paid"]), (f"Closing, {y1}", af["closing"])]),
        "as15_history": ("AS 15: current year and earlier years", "AS 15 para 120(n)",
                         ("Item (Rs lakh)", y1, y0, "Three earlier years"), [
            ("Obligation", o["closing"], o["opening"], "From earlier reports"),
            ("Fund", f["closing"], f["opening"], "From earlier reports"),
            ("Deficit", o["closing"] - f["closing"], o["opening"] - f["opening"], "From earlier reports"),
            ("Experience loss/(gain) on the obligation", a["experience"]["obligation_loss"],
             "From earlier reports", "From earlier reports"),
            ("Experience gain/(loss) on the fund", a["experience"]["asset_gain"],
             "From earlier reports", "From earlier reports")]),
        "amendment": ("Effect of the Labour Codes on 21 November 2025", "Ind AS 19 paras 99, 139(c); ICAI FAQ",
                      ("Item", "Old rules", "New rules"), [
            ("Monthly gratuity wages (Rs lakh)", am["monthly_wage_old_rules"], am["monthly_wage_new_rules"]),
            ("Obligation (Rs lakh)", am["obligation_old_rules"], am["obligation_new_rules"])]),
        "sensitivity": ("Sensitivity to assumptions", "Ind AS 19 para 145",
                        ("One change at a time", "Obligation (Rs lakh)", "Change (Rs lakh)", "Change"),
                        [(s["scenario"], s["dbo"], s["change"], f"{s['percent']:+.1%}")
                         for s in r["sensitivities"]["assumptions"]]),
        "judgement": ("Sensitivity to judgements about the rules", "APS 27 s.8.3.3",
                      ("If instead", "Obligation (Rs lakh)", "Change (Rs lakh)", "Change"),
                      [(s["scenario"], s["dbo"], s["change"], f"{s['percent']:+.1%}")
                       for s in r["sensitivities"]["judgements"]]),
        "maturity": ("Expected payments for past service, undiscounted", "Ind AS 19 para 147(c)",
                     ("Period", money), list(r["maturity"].items())
                     + [("Total", sum(r["maturity"].values()))]),
    }


def _cell(v):
    return v if isinstance(v, str) else lakh(v)


# ---------------------------------------------------------------- Word

def write_word(path, r, text, sign):
    doc = Document()
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10.5)
    t = tables(r)

    def table(key):
        title, ref, header, rows = t[key]
        doc.add_heading(title, 3)
        p = doc.add_paragraph()
        p.add_run(ref).italic = True
        p.paragraph_format.keep_with_next = True
        g = doc.add_table(rows=1, cols=len(header), style="Light Grid Accent 1")
        for k, row in enumerate([header] + list(rows)):
            cells = g.rows[0].cells if k == 0 else g.add_row().cells
            for j, v in enumerate(row):
                cells[j].text = _cell(v)
                if j:
                    cells[j].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        doc.add_paragraph()

    def bullets(items):
        for x in items:
            doc.add_paragraph(x, style="List Bullet")

    doc.add_heading("Gratuity valuation report", 0)
    doc.add_paragraph(f"{r['entity']}, as at {r['closing_date_text']}")
    run = doc.add_paragraph().add_run(BANNER[sign["status"]])
    run.bold, run.font.color.rgb = True, RGBColor(0xB0, 0x20, 0x20) if sign["status"] != "APPROVED" else RGBColor(0x1E, 0x6B, 0x3A)
    doc.add_paragraph(("" if r.get("own_data") else "The employer, members and fund in this report are synthetic. ") + "Purpose: to measure the gratuity "
                      "obligation for financial reporting under Ind AS 19 or AS 15. It is not a funding "
                      "recommendation, and no third party may rely on it. Amounts are in Rs lakh unless stated; "
                      "brackets show negative amounts.")

    doc.add_heading("1. In plain English", 1)
    for h, p in text:
        doc.add_heading(h, 3)
        doc.add_paragraph(p)

    doc.add_heading("2. Points for the actuary to decide", 1)
    bullets(r["judgements"])

    doc.add_heading("3. Data", 1)
    doc.add_paragraph("The census was checked against itself, last year's census and the exits list. Findings and "
                      "the decision on each are in data_findings.csv and in the workbook. The checks test "
                      "consistency; they do not prove the records against source documents.")
    table("data")

    doc.add_heading("4. Benefits valued", 1)
    code = r["plan"]["code_2020"]
    bullets([
        "Law: Code on Social Security, 2020, sections 53 to 58, in force from 21 November 2025 (S.O. 5319(E)). "
        "It replaced the Payment of Gratuity Act, 1972, which is used for exits before that date.",
        f"Benefit: {code['days_per_year']}/{code['month_divisor']} of last monthly wages for each year of service; a "
        "part-year over six months counts as a year.",
        f"Ceiling: Rs {code['ceiling'] / 1e5:.0f} lakh per person, held constant in future.",
        f"Qualifying service: {code['vesting_years']} years; {code['fixed_term_vesting_years']} year for fixed-term "
        "staff; none on death or disablement.",
        "Wages: basic, DA and retaining allowance, plus the part of all other pay that exceeds half of total pay "
        "(section 2(88), as applied in the Labour Ministry's FAQs).",
        f"Retirement age: {r['plan']['retirement_age']}. No benefits above the legal minimum are assumed."])

    doc.add_heading("5. Method and assumptions", 1)
    doc.add_paragraph("Projected Unit Credit method. Each member is projected year by year to retirement or contract "
                      "end. Exits fall mid-year and pay rises on 1 April. Benefit follows the plan formula until the "
                      "ceiling is reached. The year is split at 21 November 2025 because the Code amended the plan, "
                      "with assumptions updated on that date.")
    table("assumptions")
    bullets([f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in r["sources"].items()])

    doc.add_heading("6. Movements in the year", 1)
    for k in ("obligation", "fund", "amendment"):
        table(k)
    doc.add_heading("7. Ind AS 19 disclosures", 1)
    for k in ("indas_bs", "indas_pl", "indas_oci", "indas_net"):
        table(k)
    doc.add_paragraph(f"Weighted average duration: {r['closing_summary']['duration']:.1f} years. Expected employer "
                      f"contribution next year: Rs {lakh(r['ind_as_19']['expected_contribution_next_year'])} lakh.")
    doc.add_paragraph("Risks: lower bond yields, faster pay growth, a higher ceiling and further changes in the law "
                      "would each raise the obligation. The fund's return may fall short of the discount rate.")
    for k in ("maturity", "sensitivity", "judgement"):
        table(k)
    doc.add_paragraph("Each sensitivity changes one item and holds the rest constant. In practice assumptions move "
                      "together, so the effects should not simply be added.")
    doc.add_heading("8. AS 15 disclosures", 1)
    doc.add_paragraph("For entities that do not apply Ind AS. Use section 7 or section 8, not both.")
    for k in ("as15_bs", "as15_pl", "as15_fund", "as15_history"):
        table(k)

    doc.add_heading("9. Actuary's sign-off", 1)
    if sign["status"] == "DRAFT":
        doc.add_paragraph("Not yet signed. The actuary records a decision with `python run_agent.py signoff`.")
        for x in ("Name", "IAI membership number", "Decision", "Date"):
            doc.add_paragraph(f"{x}: ______________________________")
    else:
        for x, k in (("Name", "name"), ("IAI membership number (as typed, not verified)", "membership"),
                     ("Decision", "status"), ("Comments", "comments"), ("Signed at", "signed_at"),
                     ("Fingerprint of signed files", "digest")):
            doc.add_paragraph(f"{x}: {sign[k] or '-'}")
    doc.save(path)


# ---------------------------------------------------------------- Excel

def write_excel(path, r, out_dir, sign):
    wb = Workbook()
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")

    def sheet(title, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        return ws

    def put(ws, header, rows, start):
        for j, h in enumerate(header, 1):
            c = ws.cell(start, j, h)
            c.font, c.fill, c.alignment = head, fill, Alignment(wrap_text=True, vertical="center")
        for k, row in enumerate(rows, start + 1):
            for j, v in enumerate(row, 1):
                c = ws.cell(k, j, v if isinstance(v, str) else v / 1e5)
                if not isinstance(v, str):
                    c.number_format = "#,##0.00;(#,##0.00)"
        return start + len(rows) + 1

    def widths(ws, w):
        for j, x in enumerate(w, 1):
            ws.column_dimensions[get_column_letter(j)].width = x

    t = tables(r)
    ws = sheet("Summary", True)
    ws["A1"], ws["A1"].font = f"Gratuity valuation: {r['entity']}, {r['closing_date_text']}", Font(bold=True, size=14)
    ws["A2"], ws["A2"].font = BANNER[sign["status"]], Font(bold=True, color="B02020")
    ws["A3"] = "Rs lakh." if r.get("own_data") else "Rs lakh. All data is synthetic."
    row = put(ws, *t["indas_bs"][2:], 5)
    row = put(ws, *t["indas_pl"][2:], row + 1)
    row = put(ws, ("Reconciliation (difference in rupees)", "Result"),
              [(x["check"], "Agrees" if x["ok"] else f"OUT BY {x['difference']:,.0f}") for x in r["tie_outs"]], row + 1)
    put(ws, ("Points for the actuary to decide",), [(j,) for j in r["judgements"]], row + 1)
    for line in ws.iter_rows(min_row=row + 1, max_col=1):
        line[0].alignment = Alignment(wrap_text=True, vertical="top")
    widths(ws, (78, 20))

    for title, keys in (("Assumptions", ("data", "assumptions")), ("Movements", ("obligation", "fund", "amendment")),
                        ("Ind AS 19", ("indas_bs", "indas_pl", "indas_oci", "indas_net", "maturity")),
                        ("AS 15", ("as15_bs", "as15_pl", "as15_fund", "as15_history")),
                        ("Sensitivity", ("sensitivity", "judgement"))):
        ws, row = sheet(title), 1
        for k in keys:
            name, ref, header, rows = t[k]
            ws.cell(row, 1, f"{name} ({ref})").font = Font(bold=True)
            row = put(ws, header, rows, row + 1) + 1
        widths(ws, (70, 24, 24, 24))

    for title, file in (("Data findings", "data_findings.csv"), ("Member results", "member_results.csv")):
        ws, df = sheet(title), pd.read_csv(Path(out_dir) / file, keep_default_na=False)
        ws.append(list(df.columns))
        for rec in df.itertuples(index=False):
            ws.append(list(rec))
        for c in ws[1]:
            c.font, c.fill = head, fill
        for col, name in enumerate(df.columns, 1):
            ws.column_dimensions[get_column_letter(col)].width = 60 if name in ("detail", "reason") else 18
            if title == "Member results" and pd.api.types.is_float_dtype(df[name]):
                for (c,) in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                    c.number_format = "#,##0.00"
        ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions
    wb.save(path)

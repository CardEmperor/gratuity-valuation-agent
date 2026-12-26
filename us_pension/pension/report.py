"""Word report and Excel workbook. Tables are in $ thousands."""
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from gratuity.report import BANNER

from .engine import on_date


def k(x):
    v = round(x / 1e3) + 0
    return f"({abs(v):,})" if v < 0 else f"{v:,}"


def tables(r):
    """(title, reference, header, rows). A number in a row is dollars; text is shown as it is."""
    a, f, b, cfg = r["asc_715"], r["funding"], r["pbgc"], r["config"]
    p, s, c, oci, ao, fs = a["pbo"], a["assets"], a["pension_cost"], a["oci"], a["aoci"], a["funded_status"]
    o1, c1, n, A = a["opening"], a["closing"], a["next_year_cost"], cfg["assumptions"]
    y0, y1 = "Dec 31, 2024", "Dec 31, 2025"
    pct = lambda x: f"{x:.2%}"
    th = "$ thousands"
    icr, g = pct(cfg["plan"]["cash_balance"]["interest_credit"]), [pct(on_date(cfg, r[d])["salary_growth"]) for d in ("opening_date", "closing_date")]
    ret = {key: pct(v) for key, v in A["expected_return"].items()}
    names = {"PENSION": "final-pay pension", "CASH_BALANCE": "cash balance"}
    mix, lvl, tgt = a["asset_classes"], cfg["assets"]["fair_value_level"], cfg["assets"]["target_allocation"]
    q = f["quarterly"]
    return {
        "members": ("Members valued", "", ("Group", "Members", f"PBO ({th})", f"ABO ({th})"),
                    [(f"{g_['status'].capitalize()}, {names[g_['group']]}", f"{g_['members']:,}", g_["pbo"], g_["abo"]) for g_ in r["groups"]]
                    + [("Total", f"{c1['members']:,}", p["closing"], c1["abo"])]),
        "assume_obligation": ("Assumptions used for the obligation", "ASC 715-20-50-1(k)", ("Weighted average", y1, y0), [
            ("Discount rate", pct(c1["discount_rate"]), pct(o1["discount_rate"])), ("Rate of pay increase (pension members)", g[1], g[0]),
            ("Cash balance interest crediting rate", icr, icr)]),
        "assume_cost": ("Assumptions used for the cost", "ASC 715-20-50-1(k)", ("Weighted average", "2025", "2026 estimate"), [
            ("Discount rate", pct(o1["discount_rate"]), pct(c1["discount_rate"])), ("Expected return on plan assets", ret["opening"], ret["closing"]),
            ("Rate of pay increase (pension members)", *g), ("Cash balance interest crediting rate", icr, icr)]),
        "pbo": ("Change in the projected benefit obligation", "ASC 715-20-50-1", ("Item", th), [
            (f"Opening, {y0}", p["opening"]), ("Service cost", p["service_cost"]), ("Interest cost", p["interest_cost"]),
            ("Actuarial loss/(gain): experience", p["loss_experience"]), ("Actuarial loss/(gain): discount rate", p["loss_discount_rate"]),
            *([("Actuarial loss/(gain): other assumptions", p["loss_assumptions"])] if abs(p["loss_assumptions"]) >= 1 else []),
            ("Benefits paid", -p["benefits_paid"]), (f"Closing, {y1}", p["closing"])]),
        "assets": ("Change in plan assets", "ASC 715-20-50-1", ("Item", th), [
            (f"Opening fair value, {y0}", s["opening"]), ("Actual return, net of expenses", s["actual_return"]),
            ("Employer contributions", s["contributions"]), ("Benefits paid", -s["benefits_paid"]), (f"Closing fair value, {y1}", s["closing"])]),
        "status": ("Funded status and balance sheet", "ASC 715-20-50-1", ("Item", y1, y0), [
            ("Projected benefit obligation", fs["pbo"], p["opening"]), ("Fair value of plan assets", fs["assets"], s["opening"]),
            ("Funded status: (shortfall)/surplus", -fs["shortfall"], -fs["opening_shortfall"]),
            ("Current liability", fs["current_liability"], 0), ("Noncurrent liability", fs["noncurrent_liability"], fs["opening_shortfall"]),
            ("Accumulated benefit obligation", c1["abo"], o1["abo"])]),
        "cost": ("Net periodic pension cost", "ASC 715-20-50-1(h); 715-20-45-3A", ("Component", "2025", "2026 estimate"), [
            ("Service cost (with other pay costs)", c["service_cost"], n["service_cost"]), ("Interest cost", c["interest_cost"], n["interest_cost"]),
            ("Expected return on plan assets", c["expected_return"], n["expected_return"]),
            ("Amortization of prior service cost", c["prior_service_amortization"], n["prior_service_amortization"]),
            ("Amortization of net loss", c["net_loss_amortization"], n["net_loss_amortization"]),
            ("Total", c["total"], n["total"])]),
        "oci": ("Other comprehensive income (before tax)", "ASC 715-20-50-1", ("Item", th), [
            ("Net loss/(gain) arising in the year", oci["net_loss_arising"]), ("Net loss charged to cost", oci["net_loss_amortization"]),
            ("Prior service cost charged to cost", oci["prior_service_amortization"]), ("Total recognized in OCI", oci["total"]),
            ("Total recognized in cost and OCI", c["total"] + oci["total"])]),
        "aoci": ("Amounts in accumulated OCI (before tax)", "ASC 715-20-50-1(j)", ("Item", y1, y0), [
            ("Net loss", ao["closing_net_loss"], ao["opening_net_loss"]),
            ("Prior service cost", ao["closing_prior_service_cost"], ao["opening_prior_service_cost"]),
            ("Total", ao["closing_total"], ao["opening_net_loss"] + ao["opening_prior_service_cost"])]),
        "payments": ("Expected benefit payments, including future service", "ASC 715-20-50-1", ("Year", th), list(a["expected_payments"].items())),
        "classes": ("Plan assets by class", "ASC 715-20-50-1(d)", ("Class", "Fair value level", "Fair value", "Actual", "Target"),
                    [(x, lvl[x], v, f"{v / s['closing']:.1%}", f"{tgt[x]:.0%}") for x, v in mix.items()]
                    + [("Total", "", s["closing"], "100.0%", "100%")]),
        "sensitivity": ("Sensitivity of the PBO", "Not required by ASC 715", ("One change at a time", f"PBO ({th})", f"Change ({th})", "Change"),
                        [(x["scenario"], x["pbo"], x["change"], f"{x['percent']:+.1%}") for x in r["sensitivities"]]),
        "funding": ("Minimum required contribution, 2026 plan year", "IRC 430(a)-(d)", ("Item", th), [
            ("Funding target", f["funding_target"]), ("Plan assets", f["assets"]), ("Prefunding balance", -f["funding_balance"]),
            ("Funding shortfall", f["shortfall"]), ("Value of earlier instalments", f["prior_bases_value"]), ("New shortfall base", f["new_base"]),
            ("Target normal cost, including expenses", f["target_normal_cost"]), ("Earlier instalments", f["prior_installments"]),
            ("New instalment (15 years)", f["new_installment"]), ("Minimum required contribution at Jan 1, 2026", f["minimum"])]),
        "funding_tests": ("Funding tests", "IRC 430(d), (h), (j); 436", ("Item", "Result"), [
            ("Funded percentage", f"{f['funded_percentage']:.1%}"), ("Effective interest rate", pct(f["effective_rate"])),
            ("Segment rates", " / ".join(pct(x) for x in cfg["funding"]["segment_rates"])),
            ("Quarterly payment ($ thousands): Apr 15, Jul 15, Oct 15, 2026; Jan 15, 2027", k(q)), ("Final payment due", "Sep 15, 2027"),
            ("Benefit restrictions", f["restriction"])]),
        "pbgc": ("PBGC premiums, 2026", "ERISA 4006; PBGC 2026 instructions", ("Item", "Dollars"), [
            ("Participants", f"{b['participants']:,}"), (f"Flat premium at ${cfg['pbgc']['flat_rate']} each", f"{b['flat']:,.0f}"),
            ("Vested benefits at December 2025 spot rates", f"{b['vested_liability']:,.0f}"), ("Unfunded vested benefits, rounded up", f"{b['unfunded_vested']:,.0f}"),
            (f"Variable premium at ${cfg['pbgc']['variable_rate_per_1000']} per $1,000", f"{b['variable_before_cap']:,.0f}"),
            (f"Cap at ${cfg['pbgc']['variable_cap']} each", f"{b['cap']:,.0f}"), ("Variable premium payable", f"{b['variable']:,.0f}"),
            ("Total", f"{b['total']:,.0f}")]),
    }


def write_word(path, r, text, sign):
    doc, t, cfg, a = Document(), tables(r), r["config"], r["asc_715"]
    doc.styles["Normal"].font.name, doc.styles["Normal"].font.size = "Calibri", Pt(10.5)

    def table(*keys):
        for key in keys:
            title, ref, header, rows = t[key]
            doc.add_heading(title, 3)
            if ref:
                para = doc.add_paragraph()
                para.add_run(ref).italic = True
                para.paragraph_format.keep_with_next = True
            grid = doc.add_table(rows=1, cols=len(header), style="Light Grid Accent 1")
            for i, row in enumerate([header] + list(rows)):
                cells = grid.rows[0].cells if i == 0 else grid.add_row().cells
                for j, v in enumerate(row):
                    cells[j].text = v if isinstance(v, str) else k(v)
                    if j:
                        cells[j].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
            doc.add_paragraph()

    def bullets(items):
        for x in items:
            doc.add_paragraph(x, style="List Bullet")

    doc.add_heading("US pension valuation report", 0)
    doc.add_paragraph(f"{r['plan_name']}, as of {r['closing_date_text']}")
    run = doc.add_paragraph().add_run(BANNER[sign["status"]])
    run.bold, run.font.color.rgb = True, RGBColor(0x1E, 0x6B, 0x3A) if sign["status"] == "APPROVED" else RGBColor(0xB0, 0x20, 0x20)
    doc.add_paragraph(("" if r.get("own_data") else "The employer, plan, members and assets are synthetic. ") + "The report covers accounting under ASC 715, the minimum contribution under "
                      "IRC 430 and PBGC premiums. No third party may rely on it. Tables are in $ thousands unless stated; brackets show negatives.")
    doc.add_heading("1. In plain English", 1)
    for h, para in text:
        doc.add_heading(h, 3)
        doc.add_paragraph(para)
    doc.add_heading("2. Points for the actuary to decide", 1)
    bullets(r["judgements"])
    doc.add_heading("3. Members and data", 1)
    d = r["data"]
    doc.add_paragraph(f"{d['rows_received']:,} records were checked against last year's census, the year's events and the payments. {d['blocking']} blocking "
                      f"findings were raised: {d['corrected']} corrected, {d['excluded']} excluded and {d['accepted']} accepted. Queries raised: {d['queries']}; "
                      f"still open: {d['queries_open']}. The checks test consistency, not source documents.")
    table("members")
    doc.add_heading("4. Plan terms and method", 1)
    pen, cb = cfg["plan"]["pension"], cfg["plan"]["cash_balance"]
    bullets([
        f"Hired before January 1, 2012: {pen['accrual_rate']:.2%} of final five-year average pay for each year of service, up to {pen['service_cap']} years, payable from 65. "
        f"Early retirement from {pen['early_retirement_age']} with {pen['early_retirement_service']} years, reduced {pen['early_reduction_per_year']:.0%} a year. Vested after {pen['vesting_years']} years.",
        f"Hired later: a cash balance account with pay credits of {cb['pay_credits']['under_10_years']:.1%} ({cb['pay_credits']['from_10_years']:.1%} from 10 years) and fixed interest "
        f"of {cb['interest_credit']:.1%}. Vested after {cb['vesting_years']} years. Paid as a lump sum on leaving.",
        "PBO: projected unit credit for pension members, traditional unit credit for cash balance members. ABO: the same without future pay rises.",
        "Exits fall mid-year. Payments are discounted on the full HQM spot curve; the disclosed rate is the single rate that gives the same total.",
        "Interest cost uses that single rate and includes interest on service cost.",
        "Net losses beyond 10% of the larger of PBO and assets are spread over active members' average remaining service "
        f"({a['corridor']['years']:.1f} years at the start of the year)."])
    table("assume_obligation", "assume_cost")
    bullets([f"{key[0].upper() + key[1:]}: {v}." for key, v in cfg["sources"].items()])
    doc.add_heading("5. ASC 715 disclosures", 1)
    table("pbo", "assets", "status", "cost", "oci", "aoci", "payments", "classes")
    doc.add_paragraph(f"Expected employer contributions in the next year: ${k(a['expected_contributions'])} thousand, assuming four quarterly payments. "
                      f"The duration of the PBO is {a['closing']['duration']:.1f} years.")
    p = a["pbo"]
    way = lambda x: f"{'raised' if x > 0 else 'lowered'} the PBO by ${k(abs(x))} thousand"
    doc.add_paragraph(f"Significant gains and losses (ASC 715-20-50-1(r)): the change in the discount rate {way(p['loss_discount_rate'])}, and member "
                      f"experience {way(p['loss_experience'])}."
                      + (f" Changes to the other assumptions {way(p['loss_assumptions'])}." if abs(p["loss_assumptions"]) >= 1 else ""))
    doc.add_paragraph("Tables show one year of results. A public company's filing also needs comparative years, its investment policy and strategy, the basis for the "
                      "expected return, and a description of how each asset class is valued.")
    table("sensitivity")
    doc.add_heading("6. Funding and PBGC premiums", 1)
    table("funding", "funding_tests", "pbgc")
    doc.add_heading("7. Actuary's sign-off", 1)
    if sign["status"] == "DRAFT":
        doc.add_paragraph("Not yet signed. The actuary records a decision with `python run_agent.py signoff`. A Schedule SB must be signed by an Enrolled Actuary.")
        for x in ("Name", "Enrolled Actuary number or credential", "Decision", "Date"):
            doc.add_paragraph(f"{x}: ______________________________")
    else:
        for x, key in (("Name", "name"), ("Credential (as typed, not verified)", "membership"), ("Decision", "status"), ("Comments", "comments"),
                       ("Signed at", "signed_at"), ("Fingerprint of signed files", "digest")):
            doc.add_paragraph(f"{x}: {sign[key] or '-'}")
    doc.save(path)


def write_excel(path, r, out_dir, sign):
    wb, t = Workbook(), tables(r)
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")

    def put(ws, header, rows, at):
        for j, h in enumerate(header, 1):
            c = ws.cell(at, j, h)
            c.font, c.fill, c.alignment = head, fill, Alignment(wrap_text=True, vertical="center")
        for i, row in enumerate(rows, at + 1):
            for j, v in enumerate(row, 1):
                c = ws.cell(i, j, v if isinstance(v, str) else v / 1e3)
                c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right" if j > 1 else None)
                if not isinstance(v, str):
                    c.number_format = "#,##0;(#,##0)"
        return at + len(rows) + 1

    ws = wb.active
    ws.title = "Summary"
    ws["A1"], ws["A1"].font = f"{r['plan_name']}, {r['closing_date_text']}", Font(bold=True, size=14)
    ws["A2"], ws["A2"].font = BANNER[sign["status"]], Font(bold=True, color="B02020")
    ws["A3"] = "$ thousands." if r.get("own_data") else "$ thousands. All data is synthetic."
    row = put(ws, *t["status"][2:], 5)
    row = put(ws, *t["cost"][2:], row + 1)
    row = put(ws, ("Reconciliation", "Result"), [(x["check"], "Agrees" if x["ok"] else f"OUT BY {x['difference']:,.0f}") for x in r["tie_outs"]], row + 1)
    put(ws, ("Points for the actuary to decide",), [(j,) for j in r["judgements"]], row + 1)
    sheets = [ws]
    for title, keys in (("Members and assumptions", ("members", "assume_obligation", "assume_cost")),
                        ("ASC 715", ("pbo", "assets", "status", "cost", "oci", "aoci", "payments", "classes")), ("Sensitivity", ("sensitivity",)),
                        ("Funding and PBGC", ("funding", "funding_tests", "pbgc"))):
        ws, row = wb.create_sheet(title), 1
        sheets.append(ws)
        for key in keys:
            name, ref, header, rows = t[key]
            ws.cell(row, 1, f"{name} ({ref})" if ref else name).font = Font(bold=True)
            row = put(ws, header, rows, row + 1) + 1
    for ws in sheets:
        for j, w in enumerate((78, 26, 22, 14, 14), 1):
            ws.column_dimensions[get_column_letter(j)].width = w
    for title, file in (("Data findings", "data_findings.csv"), ("Member results", "member_results.csv")):
        ws, df = wb.create_sheet(title), pd.read_csv(Path(out_dir) / file, keep_default_na=False)
        ws.append(list(df.columns))
        for rec in df.itertuples(index=False):
            ws.append(list(rec))
        for c in ws[1]:
            c.font, c.fill = head, fill
        for j, name in enumerate(df.columns, 1):
            ws.column_dimensions[get_column_letter(j)].width = 60 if name in ("detail", "reason") else 18
        ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions
    wb.save(path)

"""Styled PDF export for SalaryPRO payslips and payroll summary reports."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter

from database import Employee, MonthRecord
from i18n import money, month_name, tr, work_time


def _print_html_to_pdf(html_content: str, output_path: Path, landscape: bool = False) -> None:
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(output_path))
    orientation = (
        QPageLayout.Orientation.Landscape
        if landscape
        else QPageLayout.Orientation.Portrait
    )
    layout = QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        orientation,
        QMarginsF(14, 14, 14, 14),
        QPageLayout.Unit.Millimeter,
    )
    printer.setPageLayout(layout)
    document = QTextDocument()
    document.setHtml(html_content)
    document.print_(printer)


def export_payslip_pdf(
    output_path: Path,
    employee: Employee,
    year: int,
    month: int,
    record: MonthRecord,
) -> None:
    emp_name = html.escape(employee.name)
    emp_role = html.escape(employee.role) if employee.role else "—"
    period = html.escape(f"{month_name(month)} {year}")
    hourly = f"{money(record.hourly_rate).replace('₸', tr('hour_per_unit'))}" if record.work_hours else "—"

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
body {{ font-family: "Segoe UI", Arial, sans-serif; color: #2d211c; font-size: 11pt; }}
.header {{ background: #322622; color: #fff9f1; padding: 16px 20px; border-radius: 10px; }}
.brand {{ font-size: 18pt; font-weight: bold; }}
.doc-title {{ font-size: 12pt; color: #e4e953; margin-top: 2px; }}
.meta {{ margin-top: 16px; width: 100%; border-collapse: collapse; background: #f6efe7; }}
.meta td {{ padding: 8px 12px; border: 1px solid #e2d6ca; }}
.meta .k {{ color: #645349; font-weight: bold; width: 32%; }}
.pay {{ margin-top: 18px; width: 100%; border-collapse: collapse; }}
.pay th {{ background: #ede3d7; color: #4e3c32; text-align: left; padding: 10px 12px; border: 1px solid #dfd1c3; }}
.pay td {{ padding: 10px 12px; border: 1px solid #e5d7ca; }}
.pay .num {{ text-align: right; font-weight: bold; }}
.net-row td {{ background: #e9eb7d; font-size: 13pt; font-weight: bold; color: #242410; }}
.footer {{ margin-top: 24px; color: #756459; font-size: 9pt; text-align: right; }}
</style>
</head>
<body>
  <div class="header">
    <div class="brand">SalaryPRO</div>
    <div class="doc-title">{html.escape(tr("payslip_title"))} · {period}</div>
  </div>
  <table class="meta">
    <tr><td class="k">{html.escape(tr("col_employee"))}</td><td>{emp_name}</td></tr>
    <tr><td class="k">{html.escape(tr("col_role"))}</td><td>{emp_role}</td></tr>
    <tr><td class="k">{html.escape(tr("payslip_period"))}</td><td>{period}</td></tr>
    <tr><td class="k">{html.escape(tr("work_time"))}</td><td>{html.escape(work_time(record))}</td></tr>
    <tr><td class="k">{html.escape(tr("hourly_rate"))}</td><td>{html.escape(hourly)}</td></tr>
  </table>
  <table class="pay">
    <tr>
      <th>{html.escape(tr("payslip_indicator"))}</th>
      <th style="text-align:right;">{html.escape(tr("payslip_amount"))}</th>
    </tr>
    <tr><td>{html.escape(tr("gross"))}</td><td class="num">{html.escape(money(record.gross))}</td></tr>
    <tr><td>{html.escape(tr("bonus"))}</td><td class="num">{html.escape(money(record.bonus))}</td></tr>
    <tr><td>{html.escape(tr("deductions"))}</td><td class="num">{html.escape(money(-record.deductions))}</td></tr>
    <tr class="net-row"><td>{html.escape(tr("net"))}</td><td class="num">{html.escape(money(record.net))}</td></tr>
  </table>
  <div class="footer">{html.escape(tr("payslip_generated"))}</div>
</body>
</html>"""
    _print_html_to_pdf(html_doc, Path(output_path), landscape=False)


def export_report_pdf(
    output_path: Path,
    rows: list[tuple[Employee, int, int, MonthRecord]],
    subtitle: str,
) -> None:
    total_gross = sum(r.gross for _, _, _, r in rows)
    total_bonus = sum(r.bonus for _, _, _, r in rows)
    total_ded = sum(r.deductions for _, _, _, r in rows)
    total_net = sum(r.net for _, _, _, r in rows)
    total_hours = sum(r.work_hours for _, _, _, r in rows)

    body_rows = []
    for index, (emp, yr, month, record) in enumerate(rows):
        bg = "#fffefa" if index % 2 == 0 else "#f8f2ea"
        body_rows.append(
            f"<tr style='background:{bg};'>"
            f"<td>{html.escape(emp.name)}</td>"
            f"<td style='text-align:center;'>{html.escape(month_name(month))} {yr}</td>"
            f"<td class='num'>{html.escape(money(record.gross))}</td>"
            f"<td class='num'>{html.escape(money(record.bonus))}</td>"
            f"<td class='num'>{html.escape(money(record.deductions))}</td>"
            f"<td class='num'><b>{html.escape(money(record.net))}</b></td>"
            f"<td class='num'>{html.escape(work_time(record))}</td>"
            f"</tr>"
        )

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
body {{ font-family: "Segoe UI", Arial, sans-serif; color: #2d211c; font-size: 9.5pt; }}
.header {{ background: #322622; color: #fff9f1; padding: 14px 18px; border-radius: 8px; }}
.brand {{ font-size: 16pt; font-weight: bold; }}
.sub {{ font-size: 10pt; color: #e4e953; margin-top: 2px; }}
table {{ margin-top: 14px; width: 100%; border-collapse: collapse; }}
th {{ background: #ede3d7; color: #4e3c32; padding: 8px; border: 1px solid #dfd1c3; text-align: left; }}
td {{ padding: 7px 8px; border: 1px solid #e5d7ca; }}
.num {{ text-align: right; white-space: nowrap; }}
.total td {{ background: #e9eb7d; font-weight: bold; color: #242410; }}
.footer {{ margin-top: 16px; color: #756459; font-size: 8.5pt; text-align: right; }}
</style>
</head>
<body>
  <div class="header">
    <div class="brand">SalaryPRO · {html.escape(tr("reports_heading"))}</div>
    <div class="sub">{html.escape(subtitle)}</div>
  </div>
  <table>
    <tr>
      <th>{html.escape(tr("col_employee"))}</th>
      <th style="text-align:center;">{html.escape(tr("col_month"))}</th>
      <th class="num">{html.escape(tr("col_gross"))}</th>
      <th class="num">{html.escape(tr("col_bonus"))}</th>
      <th class="num">{html.escape(tr("col_deductions"))}</th>
      <th class="num">{html.escape(tr("col_net"))}</th>
      <th class="num">{html.escape(tr("col_work_time"))}</th>
    </tr>
    {"".join(body_rows)}
    <tr class="total">
      <td colspan="2">{html.escape(tr("total_row"))} ({len(rows)})</td>
      <td class="num">{html.escape(money(total_gross))}</td>
      <td class="num">{html.escape(money(total_bonus))}</td>
      <td class="num">{html.escape(money(total_ded))}</td>
      <td class="num">{html.escape(money(total_net))}</td>
      <td class="num">{total_hours} {html.escape(tr("hours_short"))}</td>
    </tr>
  </table>
  <div class="footer">{html.escape(tr("payslip_generated"))}</div>
</body>
</html>"""
    _print_html_to_pdf(html_doc, Path(output_path), landscape=True)

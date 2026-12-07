"""Modal dialogs for SalaryPRO: employees CRUD, payroll editor, reports, and AI assistant."""

from __future__ import annotations

import csv
import html
import os
import re
import threading
from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ai_assistant import AssistantError, OpenAICompatibleAssistant, PROVIDER_PRESETS, is_local_url
from ai_credentials import CredentialStoreError, protect_api_key, unprotect_api_key
from database import Database, Employee, MonthRecord, REPORT_YEAR, make_initials
from i18n import money, month_name, tr, work_time
from pdf_export import export_report_pdf
from widgets import (
    CENTER,
    LEFT,
    MIDDLE,
    NumericTableItem,
    RIGHT,
    add_dialog_heading,
    add_dialog_stat,
    arrange,
    frame,
    label,
    style_data_table,
)


def _format_markdown_html(text: str) -> str:
    """Safely render basic markdown (bold, inline code, bullet lists, line breaks) as HTML."""
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(
        r"`([^`]+)`",
        r"<span style='background:#efe6dc;padding:1px 4px;border-radius:4px;font-family:Consolas,monospace;'>\1</span>",
        escaped,
    )
    lines = escaped.splitlines()
    out: list[str] = []
    in_list = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("- ", "• ", "* ")):
            if not in_list:
                out.append("<ul style='margin:4px 0 4px 18px;padding:0;'>")
                in_list = True
            out.append(f"<li style='margin:2px 0;'>{stripped[2:]}</li>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            if stripped.startswith("### "):
                out.append(f"<div style='font-weight:700;margin-top:6px;'>{stripped[4:]}</div>")
            elif stripped.startswith("## "):
                out.append(f"<div style='font-weight:800;font-size:14px;margin-top:6px;'>{stripped[3:]}</div>")
            elif stripped == "":
                out.append("<div style='height:6px;'></div>")
            else:
                out.append(f"<div>{line}</div>")
    if in_list:
        out.append("</ul>")
    return "".join(out)


class EmployeeFormDialog(QDialog):
    """Add or edit an employee."""

    def __init__(self, employee: Employee | None = None, parent=None):
        super().__init__(parent)
        self.employee = employee
        self._custom_initials = employee is not None
        self.setObjectName("dataDialog")
        self.setWindowTitle(tr("emp_edit_title") if employee else tr("emp_add_title"))
        self.setMinimumWidth(440)

        layout = arrange(QVBoxLayout(self), (24, 22, 24, 20), 14)
        add_dialog_heading(
            layout,
            tr("emp_edit_title") if employee else tr("emp_add_title"),
            tr("emp_form_subtitle"),
        )

        card = frame("formCard")
        form = arrange(QFormLayout(card), (16, 14, 16, 14), 10)

        self.name_input = QLineEdit(employee.name if employee else "")
        self.name_input.setObjectName("formInput")
        self.name_input.setPlaceholderText(tr("field_name_ph"))
        self.name_input.setMaxLength(120)

        self.initials_input = QLineEdit(employee.initials if employee else "")
        self.initials_input.setObjectName("formInput")
        self.initials_input.setPlaceholderText(tr("field_initials_ph"))
        self.initials_input.setMaxLength(12)

        self.role_input = QLineEdit(employee.role if employee else "")
        self.role_input.setObjectName("formInput")
        self.role_input.setPlaceholderText(tr("field_role_ph"))
        self.role_input.setMaxLength(120)

        self.salary_input = QSpinBox()
        self.salary_input.setObjectName("formSpin")
        self.salary_input.setRange(0, 100_000_000)
        self.salary_input.setSingleStep(10_000)
        self.salary_input.setGroupSeparatorShown(True)
        self.salary_input.setSuffix(" ₸")
        self.salary_input.setValue(employee.base_salary if employee else 0)

        form.addRow(tr("field_name"), self.name_input)
        form.addRow(tr("field_initials"), self.initials_input)
        form.addRow(tr("field_role"), self.role_input)
        form.addRow(tr("field_base_salary"), self.salary_input)
        layout.addWidget(card)

        self.error_label = label("", "formError")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        save_btn.setText(tr("btn_save"))
        save_btn.setObjectName("dialogPrimaryButton")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_btn.setText(tr("btn_cancel"))
        cancel_btn.setObjectName("dialogSecondaryButton")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.name_input.textChanged.connect(self._auto_initials)
        self.initials_input.textEdited.connect(self._mark_custom_initials)
        self.name_input.setFocus()

    def _mark_custom_initials(self, text: str):
        self._custom_initials = bool(text.strip())

    def _auto_initials(self, name: str):
        if not self._custom_initials:
            self.initials_input.setText(make_initials(name) if name.strip() else "")

    def _validate_and_accept(self):
        if not self.name_input.text().strip():
            self.error_label.setText(tr("err_name_required"))
            self.error_label.show()
            self.name_input.setFocus()
            return
        self.accept()

    def values(self) -> tuple[str, str, str, int]:
        name = self.name_input.text().strip()
        initials = self.initials_input.text().strip() or make_initials(name)
        role = self.role_input.text().strip()
        return name, initials, role, self.salary_input.value()


class PayrollFormDialog(QDialog):
    """Add or edit one employee's monthly payroll record."""

    def __init__(
        self,
        employee: Employee,
        year: int,
        month: int,
        record: MonthRecord | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.employee = employee
        self.is_new = record is None
        self.setObjectName("dataDialog")
        self.setWindowTitle(tr("payroll_add_title") if self.is_new else tr("payroll_edit_title"))
        self.setMinimumWidth(470)

        layout = arrange(QVBoxLayout(self), (24, 22, 24, 20), 14)
        add_dialog_heading(
            layout,
            tr("payroll_add_title") if self.is_new else tr("payroll_edit_title"),
            tr(
                "payroll_form_subtitle",
                employee=employee.name,
                month=month_name(month),
                year=year,
            ),
        )

        card = frame("formCard")
        form = arrange(QFormLayout(card), (16, 14, 16, 14), 10)

        self.gross_input = self._money_spin(
            record.gross if record else employee.base_salary
        )
        self.bonus_input = self._money_spin(record.bonus if record else 0)
        self.deductions_input = self._money_spin(record.deductions if record else 0)

        form.addRow(tr("field_gross"), self.gross_input)
        form.addRow(tr("field_bonus"), self.bonus_input)
        form.addRow(tr("field_deductions"), self.deductions_input)

        self.tax_button = QPushButton(tr("calc_kz_taxes"))
        self.tax_button.setObjectName("drawerSecondaryButton")
        self.tax_button.setToolTip(tr("calc_kz_tip"))
        self.tax_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tax_button.clicked.connect(self._estimate_kz_taxes)
        form.addRow("", self.tax_button)

        if self.is_new:
            self.fill_std_check = QCheckBox(tr("field_fill_std"))
            self.fill_std_check.setObjectName("assistantConsent")
            self.fill_std_check.setChecked(True)
            form.addRow("", self.fill_std_check)
        else:
            self.fill_std_check = None

        layout.addWidget(card)

        self.preview_box = frame("drawerNet")
        preview_layout = arrange(QHBoxLayout(self.preview_box), (14, 10, 14, 10), 8)
        self.preview_label = label("", "drawerTotal")
        preview_layout.addWidget(self.preview_label)
        layout.addWidget(self.preview_box)

        self.error_label = label("", "formError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_btn.setText(tr("btn_save"))
        self.save_btn.setObjectName("dialogPrimaryButton")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_btn.setText(tr("btn_cancel"))
        cancel_btn.setObjectName("dialogSecondaryButton")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for spin in (self.gross_input, self.bonus_input, self.deductions_input):
            spin.valueChanged.connect(self._update_preview)
        self._update_preview()
        self.gross_input.setFocus()

    @staticmethod
    def _money_spin(initial: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setObjectName("formSpin")
        spin.setRange(0, 100_000_000)
        spin.setSingleStep(5_000)
        spin.setGroupSeparatorShown(True)
        spin.setSuffix(" ₸")
        spin.setValue(initial)
        return spin

    def _estimate_kz_taxes(self):
        # Standard RK employee deductions approximation:
        # ОПВ 10% + ВОСМС 2% + ИПН 10% * (total - ОПВ - ВОСМС - 14 МРП ~55000)
        total = self.gross_input.value() + self.bonus_input.value()
        opv = round(total * 0.10)
        vosms = round(total * 0.02)
        taxable = max(0, total - opv - vosms - 55_048)
        ipn = round(taxable * 0.10)
        deductions = min(total, opv + vosms + ipn)
        self.deductions_input.setValue(deductions)

    def _update_preview(self):
        gross = self.gross_input.value()
        bonus = self.bonus_input.value()
        ded = self.deductions_input.value()
        net = gross + bonus - ded
        self.preview_label.setText(tr("preview_net", net=money(net)))
        invalid = ded > gross + bonus
        self.error_label.setText(tr("err_deductions_exceed") if invalid else "")
        self.error_label.setVisible(invalid)
        self.save_btn.setEnabled(not invalid)

    def values(self) -> tuple[int, int, int, bool]:
        fill_std = bool(self.fill_std_check.isChecked()) if self.fill_std_check else False
        return (
            self.gross_input.value(),
            self.bonus_input.value(),
            self.deductions_input.value(),
            fill_std,
        )


class EmployeeDialog(QDialog):
    """Employee directory with search, sorting, and full CRUD."""

    data_changed = Signal()

    def __init__(
        self,
        database: Database,
        year: int,
        current_employee_id: int | None,
        parent=None,
    ):
        super().__init__(parent)
        self.database = database
        self.year = year
        self._current_employee_id = current_employee_id
        self.setWindowTitle(tr("employees_title"))
        self.setObjectName("dataDialog")
        self.setMinimumSize(880, 520)
        self.resize(1020, 620)

        layout = arrange(QVBoxLayout(self), (26, 24, 26, 22), 14)
        add_dialog_heading(
            layout,
            tr("employees_title"),
            tr("employees_subtitle", year=year),
        )

        summary = arrange(QHBoxLayout(), spacing=10)
        _, self.stat_emp_val = add_dialog_stat(summary, tr("stat_employees"), "0")
        _, self.stat_rec_val = add_dialog_stat(summary, tr("stat_records"), "0")
        _, self.stat_net_val = add_dialog_stat(summary, tr("stat_total_net"), money(0))
        layout.addLayout(summary)

        toolbar = arrange(QHBoxLayout(), spacing=10)
        self.search_input = QLineEdit()
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText(tr("search_employees"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filter)
        toolbar.addWidget(self.search_input, 1)

        self.add_btn = QPushButton(tr("btn_add_employee"))
        self.add_btn.setObjectName("dialogPrimaryButton")
        self.add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_btn.clicked.connect(self._add_employee)

        self.edit_btn = QPushButton(tr("btn_edit"))
        self.edit_btn.setObjectName("dialogSecondaryButton")
        self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_btn.clicked.connect(self._edit_employee)

        self.delete_btn = QPushButton(tr("btn_delete"))
        self.delete_btn.setObjectName("drawerDangerButton")
        self.delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_btn.clicked.connect(self._delete_employee)

        toolbar.addWidget(self.add_btn)
        toolbar.addWidget(self.edit_btn)
        toolbar.addWidget(self.delete_btn)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, 7)
        self.table.setObjectName("employeeTable")
        self.table.setHorizontalHeaderLabels([
            tr("col_employee"),
            tr("col_role"),
            tr("col_months"),
            tr("col_gross"),
            tr("col_bonus"),
            tr("col_deductions"),
            tr("col_net"),
        ])
        style_data_table(self.table, 46)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        for col in range(3, 7):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        layout.addWidget(self.table, 1)

        footer = arrange(QHBoxLayout(), spacing=12)
        footer.addWidget(label(tr("employees_hint"), "dialogHint"), 1)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        select_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        select_button.setText(tr("btn_select_employee"))
        select_button.setObjectName("dialogPrimaryButton")
        select_button.setMinimumWidth(170)
        select_button.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_button.setText(tr("btn_back"))
        cancel_button.setObjectName("dialogSecondaryButton")
        cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        footer.addWidget(self.buttons)
        layout.addLayout(footer)

        self.table.itemDoubleClicked.connect(lambda _item: self.accept())
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self._reload_table(select_id=current_employee_id)

    def _reload_table(self, select_id: int | None = None):
        self._employees = self.database.employees()
        self._records = {
            emp.id: self.database.months(emp.id, self.year) for emp in self._employees
        }
        total_months = sum(len(recs) for recs in self._records.values())
        total_net = sum(
            rec.net for recs in self._records.values() for rec in recs.values()
        )
        self.stat_emp_val.setText(str(len(self._employees)))
        self.stat_rec_val.setText(str(total_months))
        self.stat_net_val.setText(money(total_net))

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._employees))
        selected_row = -1
        for row, emp in enumerate(self._employees):
            records = self._records[emp.id]
            gross = sum(rec.gross for rec in records.values())
            bonus = sum(rec.bonus for rec in records.values())
            deductions = sum(rec.deductions for rec in records.values())
            net = gross + bonus - deductions

            name_item = QTableWidgetItem(emp.name)
            name_item.setData(Qt.ItemDataRole.UserRole, emp.id)
            name_item.setTextAlignment(LEFT | MIDDLE)

            role_item = QTableWidgetItem(emp.role or "—")
            role_item.setTextAlignment(LEFT | MIDDLE)

            months_item = NumericTableItem(str(len(records)), len(records))
            months_item.setTextAlignment(CENTER)

            gross_item = NumericTableItem(money(gross), gross)
            gross_item.setTextAlignment(RIGHT | MIDDLE)

            bonus_item = NumericTableItem(money(bonus), bonus)
            bonus_item.setTextAlignment(RIGHT | MIDDLE)

            ded_item = NumericTableItem(money(deductions), deductions)
            ded_item.setTextAlignment(RIGHT | MIDDLE)

            net_item = NumericTableItem(money(net), net)
            net_item.setTextAlignment(RIGHT | MIDDLE)

            for col, item in enumerate(
                (name_item, role_item, months_item, gross_item, bonus_item, ded_item, net_item)
            ):
                self.table.setItem(row, col, item)
            if select_id is not None and emp.id == select_id:
                selected_row = row

        self.table.setSortingEnabled(True)
        self._apply_filter(self.search_input.text())
        if select_id is not None:
            for row in range(self.table.rowCount()):
                item = self.table.item(row, 0)
                if item and item.data(Qt.ItemDataRole.UserRole) == select_id and not self.table.isRowHidden(row):
                    self.table.selectRow(row)
                    break
        self.update_buttons()

    def _apply_filter(self, query: str):
        needle = query.strip().lower()
        for row in range(self.table.rowCount()):
            name = (self.table.item(row, 0).text() if self.table.item(row, 0) else "").lower()
            role = (self.table.item(row, 1).text() if self.table.item(row, 1) else "").lower()
            hidden = bool(needle) and needle not in name and needle not in role
            self.table.setRowHidden(row, hidden)

    def update_buttons(self):
        has_sel = self.selected_employee_id() is not None
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(has_sel)
        self.edit_btn.setEnabled(has_sel)
        self.delete_btn.setEnabled(has_sel)

    def selected_employee_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0 or self.table.isRowHidden(row):
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _add_employee(self):
        dlg = EmployeeFormDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name, initials, role, base_salary = dlg.values()
            created = self.database.add_employee(name, initials, role, base_salary)
            self.data_changed.emit()
            self._reload_table(select_id=created.id)

    def _edit_employee(self):
        emp_id = self.selected_employee_id()
        if emp_id is None:
            return
        emp = self.database.get_employee(emp_id)
        if emp is None:
            return
        dlg = EmployeeFormDialog(emp, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name, initials, role, base_salary = dlg.values()
            self.database.update_employee(emp_id, name, initials, role, base_salary)
            self.data_changed.emit()
            self._reload_table(select_id=emp_id)

    def _delete_employee(self):
        emp_id = self.selected_employee_id()
        if emp_id is None:
            return
        emp = self.database.get_employee(emp_id)
        if emp is None:
            return
        answer = QMessageBox.question(
            self,
            tr("delete_employee_title"),
            tr("delete_employee_confirm", name=emp.name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.database.delete_employee(emp_id)
            self.data_changed.emit()
            self._reload_table()


class ReportsDialog(QDialog):
    """Filterable, sortable payroll report dialog with CSV and PDF export."""

    def __init__(self, database: Database, default_year: int = REPORT_YEAR, parent=None):
        super().__init__(parent)
        self.database = database
        self.all_rows = database.all_records(year=None)
        self.filtered_rows: list[tuple[Employee, int, int, MonthRecord]] = []

        self.setWindowTitle(tr("reports_title"))
        self.setObjectName("dataDialog")
        self.setMinimumSize(940, 540)
        self.resize(1160, 680)

        layout = arrange(QVBoxLayout(self), (26, 24, 26, 22), 14)
        add_dialog_heading(layout, tr("reports_heading"), tr("reports_subtitle"))

        summary = arrange(QHBoxLayout(), spacing=10)
        _, self.stat_rows = add_dialog_stat(summary, tr("stat_report_rows"), "0")
        _, self.stat_gross = add_dialog_stat(summary, tr("stat_total_gross"), money(0))
        _, self.stat_bonus = add_dialog_stat(summary, tr("stat_total_bonus"), money(0))
        _, self.stat_net = add_dialog_stat(summary, tr("stat_total_net"), money(0))
        layout.addLayout(summary)

        filters = arrange(QHBoxLayout(), spacing=10)
        self.year_filter = QComboBox()
        self.year_filter.setObjectName("filterCombo")
        self.year_filter.addItem(tr("filter_all_years"), None)
        for yr in database.available_years():
            self.year_filter.addItem(tr("year_label", year=yr), yr)
        default_yr_idx = self.year_filter.findData(default_year)
        if default_yr_idx >= 0:
            self.year_filter.setCurrentIndex(default_yr_idx)

        self.emp_filter = QComboBox()
        self.emp_filter.setObjectName("filterCombo")
        self.emp_filter.addItem(tr("filter_all_employees"), None)
        for emp in database.employees():
            self.emp_filter.addItem(emp.name, emp.id)

        self.month_filter = QComboBox()
        self.month_filter.setObjectName("filterCombo")
        self.month_filter.addItem(tr("filter_all_months"), None)
        for m in range(1, 13):
            self.month_filter.addItem(month_name(m), m)

        filters.addWidget(self.year_filter)
        filters.addWidget(self.emp_filter, 1)
        filters.addWidget(self.month_filter)
        filters.addStretch()
        layout.addLayout(filters)

        self.table = QTableWidget(0, 7)
        self.table.setObjectName("reportTable")
        self.table.setHorizontalHeaderLabels([
            tr("col_employee"),
            tr("col_month"),
            tr("col_gross"),
            tr("col_bonus"),
            tr("col_deductions"),
            tr("col_net"),
            tr("col_work_time"),
        ])
        style_data_table(self.table)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        for col in range(2, 7):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        layout.addWidget(self.table, 1)

        footer = arrange(QHBoxLayout(), spacing=10)
        footer.addWidget(label(tr("reports_hint"), "dialogHint"), 1)

        self.pdf_button = QPushButton(tr("btn_export_pdf"))
        self.pdf_button.setObjectName("dialogSecondaryButton")
        self.pdf_button.setMinimumWidth(150)
        self.pdf_button.setCursor(Qt.CursorShape.PointingHandCursor)

        self.export_button = QPushButton(tr("btn_export_csv"))
        self.export_button.setObjectName("exportReport")
        self.export_button.setMinimumWidth(160)
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)

        self.close_button = QPushButton(tr("btn_close"))
        self.close_button.setObjectName("dialogSecondaryButton")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)

        footer.addWidget(self.pdf_button)
        footer.addWidget(self.export_button)
        footer.addWidget(self.close_button)
        layout.addLayout(footer)

        self.year_filter.currentIndexChanged.connect(self._refresh)
        self.emp_filter.currentIndexChanged.connect(self._refresh)
        self.month_filter.currentIndexChanged.connect(self._refresh)
        self.pdf_button.clicked.connect(self.export_pdf)
        self.export_button.clicked.connect(self.export_csv)
        self.close_button.clicked.connect(self.accept)
        self._refresh()

    def _refresh(self):
        sel_year = self.year_filter.currentData()
        sel_emp = self.emp_filter.currentData()
        sel_month = self.month_filter.currentData()
        self.filtered_rows = [
            row
            for row in self.all_rows
            if (sel_year is None or row[1] == sel_year)
            and (sel_emp is None or row[0].id == sel_emp)
            and (sel_month is None or row[2] == sel_month)
        ]

        total_gross = sum(r.gross for _, _, _, r in self.filtered_rows)
        total_bonus = sum(r.bonus for _, _, _, r in self.filtered_rows)
        total_net = sum(r.net for _, _, _, r in self.filtered_rows)
        self.stat_rows.setText(str(len(self.filtered_rows)))
        self.stat_gross.setText(money(total_gross))
        self.stat_bonus.setText(money(total_bonus))
        self.stat_net.setText(money(total_net))

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self.filtered_rows))
        for row_idx, (emp, yr, month, record) in enumerate(self.filtered_rows):
            items = (
                QTableWidgetItem(emp.name),
                NumericTableItem(f"{month_name(month)} {yr}", yr * 100 + month),
                NumericTableItem(money(record.gross), record.gross),
                NumericTableItem(money(record.bonus), record.bonus),
                NumericTableItem(money(record.deductions), record.deductions),
                NumericTableItem(money(record.net), record.net),
                NumericTableItem(work_time(record), record.work_hours),
            )
            for col, item in enumerate(items):
                alignment = LEFT if col == 0 else CENTER if col == 1 else RIGHT
                item.setTextAlignment(alignment | MIDDLE)
                self.table.setItem(row_idx, col, item)
        self.table.setSortingEnabled(True)

    def _filter_subtitle(self) -> str:
        return " · ".join((
            self.year_filter.currentText(),
            self.emp_filter.currentText(),
            self.month_filter.currentText(),
        ))

    def export_csv(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, tr("save_csv_title"), "salarypro-report.csv", "CSV (*.csv)"
        )
        if not filename:
            return
        try:
            with open(filename, "w", newline="", encoding="utf-8-sig") as report_file:
                writer = csv.writer(report_file)
                writer.writerow([
                    tr("col_employee"),
                    tr("col_year"),
                    tr("col_month"),
                    tr("col_gross"),
                    tr("col_bonus"),
                    tr("col_deductions"),
                    tr("col_net"),
                    tr("csv_col_days"),
                    tr("csv_col_hours"),
                ])
                for emp, yr, month, record in self.filtered_rows:
                    writer.writerow([
                        emp.name,
                        yr,
                        month_name(month),
                        record.gross,
                        record.bonus,
                        record.deductions,
                        record.net,
                        record.work_days,
                        record.work_hours,
                    ])
        except (OSError, csv.Error) as error:
            QMessageBox.critical(self, tr("export_error_title"), str(error))
            return
        QMessageBox.information(
            self, tr("export_saved_title"), tr("export_saved_body", path=filename)
        )

    def export_pdf(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, tr("save_pdf_title"), "salarypro-report.pdf", "PDF (*.pdf)"
        )
        if not filename:
            return
        try:
            export_report_pdf(Path(filename), self.filtered_rows, self._filter_subtitle())
        except OSError as error:
            QMessageBox.critical(self, tr("export_error_title"), str(error))
            return
        QMessageBox.information(
            self, tr("export_saved_title"), tr("export_saved_body", path=filename)
        )


class AssistantWorker(QThread):
    answered = Signal(str)
    failed = Signal(str)
    confirmation_requested = Signal(str, object, object)
    data_changed = Signal()

    def __init__(self, database, base_url, model, api_key, conversation):
        super().__init__()
        self.database = database
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.conversation = conversation

    def confirm_change(self, description: str) -> bool:
        completed = threading.Event()
        result = {"approved": False}
        self.confirmation_requested.emit(description, completed, result)
        if not completed.wait(300):
            return False
        return result["approved"]

    def run(self):
        try:
            assistant = OpenAICompatibleAssistant(
                self.database,
                self.base_url,
                self.model,
                self.api_key,
                self.confirm_change,
                self.data_changed.emit,
            )
            self.answered.emit(assistant.chat(self.conversation))
        except AssistantError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(tr("ai_err_generic", error=error))


class AssistantDialog(QDialog):
    data_changed = Signal()

    def __init__(self, database: Database, parent=None):
        super().__init__(parent)
        self.database = database
        self.worker: AssistantWorker | None = None
        self.messages: list[dict] = []
        self._chat_history: list[tuple[str, str]] = []
        self.pending_question: str | None = None
        self.settings = QSettings("SalaryPRO", "SalaryPRO")
        self.saved_api_key = ""
        self.credential_error: str | None = None
        encrypted_key = self.settings.value("ai/api_key_encrypted", "")
        try:
            self.saved_api_key = unprotect_api_key(encrypted_key) if encrypted_key else ""
        except CredentialStoreError as error:
            self.credential_error = str(error)

        self.setObjectName("assistantDialog")
        self.setMinimumSize(740, 620)
        self.resize(920, 760)

        layout = arrange(QVBoxLayout(self), (24, 20, 24, 18), 10)

        top_row = arrange(QHBoxLayout(), spacing=10)
        head_wrap = QWidget()
        head_layout = arrange(QVBoxLayout(head_wrap), spacing=3)
        self.title_lbl = label(tr("ai_title"), "dialogTitle")
        self.subtitle_lbl = label(tr("ai_subtitle"), "dialogSubtitle")
        self.subtitle_lbl.setWordWrap(True)
        head_layout.addWidget(self.title_lbl)
        head_layout.addWidget(self.subtitle_lbl)
        top_row.addWidget(head_wrap, 1)

        self.clear_chat_btn = QPushButton(tr("ai_clear_chat"))
        self.clear_chat_btn.setObjectName("drawerGhostButton")
        self.clear_chat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_chat_btn.clicked.connect(self.clear_chat)

        self.settings_toggle = QPushButton()
        self.settings_toggle.setObjectName("drawerSecondaryButton")
        self.settings_toggle.setCheckable(True)
        self.settings_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_toggle.toggled.connect(self._toggle_settings)

        top_row.addWidget(self.clear_chat_btn, 0, Qt.AlignmentFlag.AlignTop)
        top_row.addWidget(self.settings_toggle, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top_row)

        # Collapsible settings + privacy container
        self.config_wrap = QWidget()
        config_layout = arrange(QVBoxLayout(self.config_wrap), spacing=10)

        self.privacy_notice = frame("assistantPrivacy")
        privacy_layout = arrange(QVBoxLayout(self.privacy_notice), (12, 9, 12, 9), 5)
        self.notice_label = label(tr("ai_privacy_text"), "assistantPrivacyText")
        self.notice_label.setWordWrap(True)
        privacy_layout.addWidget(self.notice_label)
        self.consent = QCheckBox(tr("ai_consent"))
        self.consent.setObjectName("assistantConsent")
        privacy_layout.addWidget(self.consent)
        config_layout.addWidget(self.privacy_notice)

        self.settings_frame = frame("assistantSettings")
        settings_layout = arrange(QFormLayout(self.settings_frame), (12, 10, 12, 10), 8)

        self.preset_combo = QComboBox()
        self.preset_combo.setObjectName("filterCombo")
        for preset_name, url, model in PROVIDER_PRESETS:
            self.preset_combo.addItem(preset_name, (url, model))
        self.preset_combo.addItem(tr("ai_preset_custom"), None)

        saved_url = self.settings.value(
            "ai/base_url",
            os.environ.get("SALARYPRO_AI_BASE_URL", "https://api.openai.com/v1"),
        )
        saved_model = self.settings.value(
            "ai/model", os.environ.get("SALARYPRO_AI_MODEL", "gpt-4o-mini")
        )
        self.endpoint_input = QLineEdit(saved_url)
        self.endpoint_input.setObjectName("assistantEndpoint")
        self.endpoint_input.setPlaceholderText("https://api.openai.com/v1")

        self.model_input = QLineEdit(saved_model)
        self.model_input.setObjectName("assistantModel")

        self.key_input = QLineEdit(os.environ.get("SALARYPRO_AI_API_KEY", ""))
        self.key_input.setObjectName("assistantApiKey")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText(tr("ai_key_ph"))

        key_row = QWidget()
        key_layout = arrange(QHBoxLayout(key_row), spacing=8)
        self.edit_key_button = QPushButton(tr("ai_edit_key"))
        self.edit_key_button.setObjectName("dialogSecondaryButton")
        self.edit_key_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_key_button.clicked.connect(self.edit_api_key)
        self.remove_key_button = QPushButton(tr("ai_remove_key"))
        self.remove_key_button.setObjectName("dialogSecondaryButton")
        self.remove_key_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_key_button.clicked.connect(self.remove_saved_api_key)
        key_layout.addWidget(self.key_input, 1)
        key_layout.addWidget(self.edit_key_button)
        key_layout.addWidget(self.remove_key_button)

        self.key_status = label("", "assistantKeyStatus")
        self.preset_lbl = label(tr("ai_preset_label"))
        self.endpoint_lbl = label(tr("ai_endpoint_label"))
        self.model_lbl = label(tr("ai_model_label"))
        self.key_lbl = label(tr("ai_key_label"))
        settings_layout.addRow(self.preset_lbl, self.preset_combo)
        settings_layout.addRow(self.endpoint_lbl, self.endpoint_input)
        settings_layout.addRow(self.model_lbl, self.model_input)
        settings_layout.addRow(self.key_lbl, key_row)
        settings_layout.addRow("", self.key_status)
        config_layout.addWidget(self.settings_frame)
        layout.addWidget(self.config_wrap)

        # Sync preset dropdown with saved URL
        matched_preset = False
        for i, (_, p_url, _) in enumerate(PROVIDER_PRESETS):
            if saved_url.rstrip("/") == p_url.rstrip("/"):
                self.preset_combo.setCurrentIndex(i)
                matched_preset = True
                break
        if not matched_preset:
            self.preset_combo.setCurrentIndex(len(PROVIDER_PRESETS))
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)

        # Restore consent if already granted for this exact endpoint
        consented_url = str(self.settings.value("ai/consented_url", "") or "")
        if consented_url and consented_url.rstrip("/") == saved_url.rstrip("/"):
            self.consent.setChecked(True)
        self.endpoint_input.textChanged.connect(self._on_endpoint_changed)
        self.consent.toggled.connect(self._on_consent_toggled)

        # Rich HTML chat display
        self.chat = QTextBrowser()
        self.chat.setObjectName("assistantChat")
        self.chat.setOpenExternalLinks(False)
        layout.addWidget(self.chat, 1)

        # Quick suggestion chips
        self.chips_wrap = QWidget()
        chips_layout = arrange(QHBoxLayout(self.chips_wrap), spacing=8)
        self.chip_buttons: list[QPushButton] = []
        for chip_key in ("ai_chip_1", "ai_chip_2", "ai_chip_3"):
            btn = QPushButton(tr(chip_key))
            btn.setObjectName("aiChip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, b=btn: self._use_chip(b.text()))
            self.chip_buttons.append(btn)
            chips_layout.addWidget(btn)
        chips_layout.addStretch()
        layout.addWidget(self.chips_wrap)

        self.status = label(tr("ai_status_ready"), "assistantStatus")
        layout.addWidget(self.status)

        compose = arrange(QHBoxLayout(), spacing=10)
        self.input = QPlainTextEdit()
        self.input.setObjectName("assistantInput")
        self.input.setPlaceholderText(tr("ai_input_ph"))
        self.input.setFixedHeight(68)
        self.input.installEventFilter(self)
        self.send_button = QPushButton(tr("ai_send"))
        self.send_button.setObjectName("assistantSend")
        self.send_button.setMinimumWidth(125)
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        compose.addWidget(self.input, 1)
        compose.addWidget(self.send_button)
        layout.addLayout(compose)
        self.send_button.clicked.connect(self.send_message)

        self.update_key_status()
        has_key = bool(self.saved_api_key or os.environ.get("SALARYPRO_AI_API_KEY", "").strip() or is_local_url(saved_url))
        is_configured = has_key and self.consent.isChecked()
        self.settings_toggle.setChecked(not is_configured)
        self._toggle_settings(not is_configured)
        self.retranslate()
        self._render_chat()

    def retranslate(self):
        self.setWindowTitle(tr("ai_window_title"))
        self.title_lbl.setText(tr("ai_title"))
        self.subtitle_lbl.setText(tr("ai_subtitle"))
        self.clear_chat_btn.setText(tr("ai_clear_chat"))
        self._update_toggle_text()
        self.notice_label.setText(tr("ai_privacy_text"))
        self.consent.setText(tr("ai_consent"))
        self.preset_lbl.setText(tr("ai_preset_label"))
        self.preset_combo.setItemText(len(PROVIDER_PRESETS), tr("ai_preset_custom"))
        self.endpoint_lbl.setText(tr("ai_endpoint_label"))
        self.model_lbl.setText(tr("ai_model_label"))
        self.key_lbl.setText(tr("ai_key_label"))
        self.key_input.setPlaceholderText(tr("ai_key_ph"))
        self.edit_key_button.setText(tr("ai_edit_key"))
        self.remove_key_button.setText(tr("ai_remove_key"))
        self.input.setPlaceholderText(tr("ai_input_ph"))
        self.send_button.setText(tr("ai_send"))
        for btn, key in zip(self.chip_buttons, ("ai_chip_1", "ai_chip_2", "ai_chip_3")):
            btn.setText(tr(key))
        self.update_key_status()
        self._render_chat()

    def _update_toggle_text(self):
        self.settings_toggle.setText(
            tr("ai_settings_toggle_hide")
            if self.settings_toggle.isChecked()
            else tr("ai_settings_toggle_show")
        )

    def _toggle_settings(self, visible: bool):
        self.config_wrap.setVisible(visible)
        self._update_toggle_text()

    def _on_preset_changed(self, index: int):
        data = self.preset_combo.itemData(index)
        if data is not None:
            url, model = data
            self.endpoint_input.setText(url)
            self.model_input.setText(model)

    def _on_endpoint_changed(self, text: str):
        consented = str(self.settings.value("ai/consented_url", "") or "")
        self.consent.setChecked(bool(consented and consented.rstrip("/") == text.strip().rstrip("/")))

    def _on_consent_toggled(self, checked: bool):
        if checked:
            self.settings.setValue("ai/consented_url", self.endpoint_input.text().strip())
        else:
            self.settings.remove("ai/consented_url")

    def eventFilter(self, watched, event):
        if watched is self.input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                    self.send_message()
                    return True
        return super().eventFilter(watched, event)

    def _use_chip(self, text: str):
        self.input.setPlainText(text)
        self.send_message()

    def clear_chat(self):
        if self.worker is not None and self.worker.isRunning():
            return
        self.messages.clear()
        self._chat_history.clear()
        self.chips_wrap.show()
        self.status.setText(tr("ai_status_ready"))
        self._render_chat()

    def _render_chat(self):
        blocks = []
        if not self._chat_history:
            blocks.append(
                f"<table width='100%' cellspacing='0' cellpadding='12' "
                f"style='background-color:#f3ece3;border:1px solid #e2d6ca;margin-bottom:8px;'>"
                f"<tr><td style='color:#4e3c32;'>"
                f"<span style='font-weight:700;font-size:12px;color:#645349;'>"
                f"{html.escape(tr('ai_speaker_ai'))}</span><br>"
                f"{html.escape(tr('ai_welcome'))}</td></tr></table>"
            )
        for kind, text in self._chat_history:
            if kind == "user":
                blocks.append(
                    f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:8px;'>"
                    f"<tr><td width='12%'></td><td width='88%'>"
                    f"<table width='100%' cellspacing='0' cellpadding='10' "
                    f"style='background-color:#ede4d9;border:1px solid #dfd1c3;'>"
                    f"<tr><td style='color:#2d211c;'>"
                    f"<span style='font-size:11px;font-weight:700;color:#645349;'>"
                    f"{html.escape(tr('ai_speaker_user'))}</span><br>"
                    f"{html.escape(text).replace(chr(10), '<br>')}</td></tr></table>"
                    f"</td></tr></table>"
                )
            elif kind == "assistant":
                blocks.append(
                    f"<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:8px;'>"
                    f"<tr><td width='92%'>"
                    f"<table width='100%' cellspacing='0' cellpadding='10' "
                    f"style='background-color:#fffcf7;border:1px solid #e2d6ca;'>"
                    f"<tr><td style='color:#2d211c;'>"
                    f"<span style='font-size:11px;font-weight:700;color:#5a6116;'>"
                    f"{html.escape(tr('ai_speaker_ai'))}</span><br>"
                    f"{_format_markdown_html(text)}</td></tr></table>"
                    f"</td><td width='8%'></td></tr></table>"
                )
            else:
                blocks.append(
                    f"<table width='100%' cellspacing='0' cellpadding='10' "
                    f"style='background-color:#fbe9e7;border:1px solid #e5b7b1;margin-bottom:8px;'>"
                    f"<tr><td style='color:#7a271a;'>"
                    f"<span style='font-size:11px;font-weight:700;'>"
                    f"{html.escape(tr('ai_speaker_err'))}</span><br>"
                    f"{html.escape(text)}</td></tr></table>"
                )
        self.chat.setHtml(
            "<html><body style='font-family:\"Segoe UI\";font-size:13.5px;margin:4px;'>"
            + "".join(blocks)
            + "</body></html>"
        )
        sb = self.chat.verticalScrollBar()
        sb.setValue(sb.maximum())

    def append_chat(self, kind: str, text: str):
        self._chat_history.append((kind, text))
        self.chips_wrap.setVisible(not self._chat_history)
        self._render_chat()

    def send_message(self):
        if self.worker is not None and self.worker.isRunning():
            return
        question = self.input.toPlainText().strip()
        if not question:
            self.status.setText(tr("ai_status_empty"))
            return
        if not self.consent.isChecked():
            self.settings_toggle.setChecked(True)
            self.status.setText(tr("ai_status_no_consent"))
            return
        base_url = self.endpoint_input.text().strip()
        model = self.model_input.text().strip()
        api_key = self.key_input.text().strip()
        if not api_key:
            api_key = os.environ.get("SALARYPRO_AI_API_KEY", "").strip()
        if not api_key:
            api_key = self.saved_api_key
        if not api_key and not is_local_url(base_url):
            self.settings_toggle.setChecked(True)
            self.status.setText(self.credential_error or tr("ai_status_no_key"))
            self.key_input.setFocus()
            return
        if not base_url or not model:
            self.settings_toggle.setChecked(True)
            self.status.setText(tr("ai_status_no_url"))
            return

        if self.key_input.text().strip():
            try:
                self.save_api_key(api_key)
            except CredentialStoreError as error:
                self.status.setText(str(error))
                return
            self.key_input.clear()
        self.settings.setValue("ai/base_url", base_url)
        self.settings.setValue("ai/model", model)
        self.settings.setValue("ai/consented_url", base_url)
        self.settings_toggle.setChecked(False)

        self.input.clear()
        self.pending_question = question
        self.append_chat("user", question)
        self.status.setText(tr("ai_status_thinking"))
        self.send_button.setEnabled(False)
        self.input.setEnabled(False)
        self.worker = AssistantWorker(
            self.database,
            base_url,
            model,
            api_key,
            [*self.messages[-20:], {"role": "user", "content": question}],
        )
        self.worker.answered.connect(self.on_answered)
        self.worker.failed.connect(self.on_failed)
        self.worker.confirmation_requested.connect(self.confirm_change)
        self.worker.data_changed.connect(self.data_changed)
        self.worker.finished.connect(self.on_finished)
        self.worker.start()

    def save_api_key(self, api_key: str):
        encrypted = protect_api_key(api_key)
        self.settings.setValue("ai/api_key_encrypted", encrypted)
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            self.settings.remove("ai/api_key_encrypted")
            self.settings.sync()
            raise CredentialStoreError(tr("cred_save_err"))
        self.saved_api_key = api_key
        self.credential_error = None
        self.key_input.hide()
        self.update_key_status()

    def edit_api_key(self):
        self.key_input.clear()
        self.key_input.show()
        self.edit_key_button.hide()
        self.key_input.setFocus()
        self.key_status.setText(tr("ai_key_edit_hint"))

    def update_key_status(self):
        has_environment_key = bool(os.environ.get("SALARYPRO_AI_API_KEY", "").strip())
        if has_environment_key:
            self.key_status.setText(tr("ai_key_env"))
        elif self.saved_api_key:
            self.key_status.setText(tr("ai_key_saved"))
        elif self.credential_error:
            self.key_status.setText(tr("ai_key_err"))
        else:
            self.key_status.setText(tr("ai_key_empty"))
        has_saved_key = bool(self.saved_api_key)
        self.key_input.setVisible(not has_saved_key or self.key_input.isVisible())
        self.edit_key_button.setVisible(has_saved_key and not self.key_input.isVisible())
        self.remove_key_button.setEnabled(bool(self.saved_api_key or self.credential_error))

    def remove_saved_api_key(self):
        if not self.saved_api_key and not self.credential_error:
            return
        answer = QMessageBox.question(
            self,
            tr("ai_remove_key_title"),
            tr("ai_remove_key_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.settings.remove("ai/api_key_encrypted")
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            self.status.setText(tr("ai_remove_key_fail"))
            return
        self.saved_api_key = ""
        self.credential_error = None
        self.key_input.clear()
        self.key_input.show()
        self.edit_key_button.hide()
        self.update_key_status()
        self.status.setText(tr("ai_remove_key_done"))

    def confirm_change(self, description: str, completed, result):
        answer = QMessageBox.question(
            self,
            tr("ai_confirm_title"),
            f"{description}\n\n{tr('ai_confirm_suffix')}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        result["approved"] = answer == QMessageBox.StandardButton.Yes
        completed.set()

    def on_answered(self, answer: str):
        question = self.pending_question
        if question is None:
            self.on_failed(tr("ai_err_lost"))
            return
        self.messages.append({"role": "user", "content": question})
        self.messages.append({"role": "assistant", "content": answer})
        self.append_chat("assistant", answer)
        self.pending_question = None
        self.status.setText(tr("ai_status_done"))

    def on_failed(self, error: str):
        self.append_chat("error", error)
        self.pending_question = None
        self.status.setText(tr("ai_status_fail"))

    def on_finished(self):
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None
        self.send_button.setEnabled(True)
        self.input.setEnabled(True)
        self.input.setFocus()

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self.status.setText(tr("ai_status_wait_close"))
            event.ignore()
            return
        super().closeEvent(event)

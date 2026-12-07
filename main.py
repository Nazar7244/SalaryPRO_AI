"""SalaryPRO Windows desktop overview."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QDir, QEvent, QObject, QSettings, QStandardPaths, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
)
from shiboken6 import isValid

from database import Database, REPORT_MONTHS, REPORT_YEAR
from dialogs import AssistantDialog, EmployeeDialog, PayrollFormDialog, ReportsDialog
from i18n import get_lang, money, month_name, set_lang, tr, work_time
from pdf_export import export_payslip_pdf
from widgets import DetailsPanel, MIDDLE, Metric, Timeline, app_icon, arrange, frame, icon


ROOT = Path(__file__).resolve().parent


class Overview(QObject):
    def __init__(self, window, database: Database):
        super().__init__(window)
        self.window = window
        self.database = database
        self.settings = QSettings("SalaryPRO", "SalaryPRO")
        saved_lang = str(self.settings.value("ui/lang", "kk") or "kk")
        set_lang(saved_lang)

        self.employee_by_id = {employee.id: employee for employee in database.employees()}
        self.records = {}
        self.year = REPORT_YEAR
        self.window_start_month = REPORT_MONTHS[0]  # Default: 8 -> (8, 9, 10)
        self.month = REPORT_MONTHS[1]  # Default: 9 (September)
        self.details_mode: str | None = None
        self.previous_focus = None
        self.assistant_dialog: AssistantDialog | None = None

        # Add compact language switch pill to topBar
        self.lang_button = QPushButton()
        self.lang_button.setObjectName("langButton")
        self.lang_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lang_button.clicked.connect(self.toggle_language)
        window.headerLayout.addWidget(self.lang_button)

        for tab in (
            window.overviewTab,
            window.employeesTab,
            window.reportsTab,
            window.assistantTab,
        ):
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
        for tab, symbol in (
            (window.employeesTab, "people"),
            (window.reportsTab, "reports"),
            (window.assistantTab, "assistant"),
        ):
            tab.ensurePolished()
            tab.setIcon(icon(symbol, tab.palette().buttonText().color()))

        # Replace static reportYear badge with compact interactive period + year pills
        window.titleLayout.removeWidget(window.reportYear)
        self.period_pill = frame("periodPill")
        period_layout = arrange(QHBoxLayout(self.period_pill), (4, 2, 4, 2), 2)
        self.prev_months_btn = QPushButton("‹")
        self.prev_months_btn.setObjectName("periodStep")
        self.prev_months_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_months_btn.clicked.connect(lambda: self.shift_months(-1))

        self.next_months_btn = QPushButton("›")
        self.next_months_btn.setObjectName("periodStep")
        self.next_months_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_months_btn.clicked.connect(lambda: self.shift_months(1))

        self.prev_year_btn = QPushButton("‹")
        self.prev_year_btn.setObjectName("periodStep")
        self.prev_year_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_year_btn.clicked.connect(lambda: self.change_year(self.year - 1))

        self.next_year_btn = QPushButton("›")
        self.next_year_btn.setObjectName("periodStep")
        self.next_year_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_year_btn.clicked.connect(lambda: self.change_year(self.year + 1))

        self.year_pill = frame("periodPill")
        year_layout = arrange(QHBoxLayout(self.year_pill), (4, 2, 4, 2), 2)
        year_layout.addWidget(self.prev_year_btn)
        year_layout.addWidget(window.reportYear)
        year_layout.addWidget(self.next_year_btn)

        self.period_range_label = QPushButton()
        self.period_range_label.setObjectName("periodStep")
        self.period_range_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.period_range_label.clicked.connect(self.reset_to_default_period)
        period_layout.addWidget(self.prev_months_btn)
        period_layout.addWidget(self.period_range_label)
        period_layout.addWidget(self.next_months_btn)

        window.titleLayout.addWidget(self.period_pill, 0, MIDDLE)
        window.titleLayout.addSpacing(8)
        window.titleLayout.addWidget(self.year_pill, 0, MIDDLE)

        # Summary metrics bar
        self.summary_work = Metric(tr("work_time"), name="summaryStat")
        self.summary_bonus = Metric(tr("bonus"), name="summaryStat")
        self.summary_net = Metric(tr("net"), action=True, name="summaryNet")
        for metric, stretch in (
            (self.summary_work, 4),
            (self.summary_bonus, 3),
            (self.summary_net, 3),
        ):
            rule = frame("summaryRule")
            rule.setFixedWidth(1)
            rule.setMinimumHeight(42)
            window.summaryMetrics.addWidget(rule)
            window.summaryMetrics.addWidget(metric.widget, stretch)
        window.summaryLayout.setStretch(2, 1)
        window.summaryLayout.setStretch(3, 3)
        self.summary_net.widget.clicked.connect(lambda: self.open_details(self.month, "pay"))

        # Timeline
        self.timeline = Timeline(window.timelineHost)
        window.timelineLayout.addWidget(self.timeline)
        self.timeline.month_selected.connect(self.select_month)
        self.timeline.pay_clicked.connect(lambda m: self.open_details(m, "pay"))
        self.timeline.timesheet_clicked.connect(
            lambda m, day: self.open_details(m, "timesheet", focus_day=day)
        )
        self.timeline.add_month_clicked.connect(self.open_payroll_editor)

        # Details drawer
        self.details = DetailsPanel(window.bodyHost)
        self.details.close_button.clicked.connect(self.close_details)
        self.details.day_hours_changed.connect(self.on_day_hours_changed)
        self.details.fill_standard_requested.connect(self.fill_current_timesheet)
        self.details.clear_hours_requested.connect(self.clear_current_timesheet)
        self.details.edit_payroll_requested.connect(lambda: self.open_payroll_editor(self.month))
        self.details.delete_payroll_requested.connect(self.delete_current_payroll)
        self.details.export_payslip_requested.connect(self.export_current_payslip)
        self.details.add_payroll_requested.connect(lambda: self.open_payroll_editor(self.month))

        window.bodyHost.installEventFilter(self)
        window.installEventFilter(self)

        # Keyboard shortcuts
        QShortcut(QKeySequence("Escape"), window).activated.connect(self.close_details)
        QShortcut(QKeySequence("Ctrl+1"), window).activated.connect(self.return_to_overview)
        QShortcut(QKeySequence("Ctrl+2"), window).activated.connect(self.show_employees)
        QShortcut(QKeySequence("Ctrl+3"), window).activated.connect(self.show_reports)
        QShortcut(QKeySequence("Ctrl+4"), window).activated.connect(self.show_assistant)
        QShortcut(QKeySequence("Ctrl+N"), window).activated.connect(
            lambda: self.open_payroll_editor(self.month)
        )
        QShortcut(QKeySequence("Alt+Left"), window).activated.connect(lambda: self.shift_months(-1))
        QShortcut(QKeySequence("Alt+Right"), window).activated.connect(lambda: self.shift_months(1))

        for employee in self.employee_by_id.values():
            window.employeePicker.addItem(employee.name, employee.id)
        window.employeePicker.currentIndexChanged.connect(self.change_employee)
        window.overviewTab.clicked.connect(self.return_to_overview)
        window.employeesTab.clicked.connect(self.show_employees)
        window.reportsTab.clicked.connect(self.show_reports)
        window.assistantTab.clicked.connect(self.show_assistant)

        self.apply_translations()
        self.change_employee()

    def current_employee(self):
        return self.employee_by_id.get(self.window.employeePicker.currentData())

    def visible_months(self) -> tuple[int, int, int]:
        s = self.window_start_month
        return (s, s + 1, s + 2)

    def toggle_language(self):
        new_lang = "ru" if get_lang() == "kk" else "kk"
        set_lang(new_lang)
        self.settings.setValue("ui/lang", new_lang)
        self.apply_translations()
        self.change_employee()
        if self.assistant_dialog is not None:
            self.assistant_dialog.retranslate()

    def apply_translations(self):
        self.window.setWindowTitle(tr("window_title"))
        self.window.overviewTab.setText(tr("tab_overview"))
        self.window.employeesTab.setText(tr("tab_employees"))
        self.window.reportsTab.setText(tr("tab_reports"))
        self.window.assistantTab.setText(tr("tab_assistant"))
        self.window.assistantTab.setAccessibleName(tr("tab_assistant_acc"))
        self.lang_button.setText("ҚАЗ" if get_lang() == "kk" else "РУС")
        self.lang_button.setToolTip(tr("lang_button_tip"))
        self.window.pageTitle.setText(tr("page_title"))
        self.window.employeePicker.setAccessibleName(tr("employee_picker_acc"))
        self.prev_months_btn.setToolTip(tr("period_prev_tip"))
        self.next_months_btn.setToolTip(tr("period_next_tip"))
        self.prev_year_btn.setToolTip(tr("year_prev_tip"))
        self.next_year_btn.setToolTip(tr("year_next_tip"))
        self.summary_work.set_caption(tr("work_time"))
        self.summary_bonus.set_caption(tr("bonus"))
        self.summary_net.set_caption(tr("net"))
        self.timeline.retranslate()
        self.details.retranslate()
        self._update_period_labels()

    def _update_period_labels(self):
        months = self.visible_months()
        self.window.reportYear.setText(tr("year_label", year=self.year))
        self.period_range_label.setText(f"{month_name(months[0])[:3]} – {month_name(months[2])[:3]}")
        self.prev_months_btn.setEnabled(self.window_start_month > 1)
        self.next_months_btn.setEnabled(self.window_start_month < 10)
        self.prev_year_btn.setEnabled(self.year > 2000)
        self.next_year_btn.setEnabled(self.year < 2100)

    def shift_months(self, delta: int):
        new_start = max(1, min(10, self.window_start_month + delta))
        if new_start == self.window_start_month:
            return
        self.window_start_month = new_start
        months = self.visible_months()
        self.timeline.set_months(months)
        if self.month not in months:
            self.month = months[1]
        self._update_period_labels()
        self.timeline.update_records(self.records, self.year)
        self.select_month(self.month)

    def reset_to_default_period(self):
        self.year = REPORT_YEAR
        self.window_start_month = REPORT_MONTHS[0]
        self.month = REPORT_MONTHS[1]
        self.timeline.set_months(self.visible_months())
        self._update_period_labels()
        self.change_employee()

    def change_year(self, new_year: int):
        new_year = max(2000, min(2100, new_year))
        if new_year == self.year:
            return
        self.year = new_year
        self._update_period_labels()
        self.change_employee()

    def change_employee(self):
        employee = self.current_employee()
        self.employee_name = employee.name if employee else tr("no_employee")
        self.window.avatar.setText(employee.initials if employee else "—")
        if employee and employee.role:
            self.window.employeeLabel.setText(f"{tr('employee_label')} · {employee.role}")
        else:
            self.window.employeeLabel.setText(tr("employee_label"))
        self.records = self.database.months(employee.id, self.year) if employee else {}
        self.timeline.set_months(self.visible_months())
        self.timeline.update_records(self.records, self.year)
        self._update_period_labels()
        self.select_month(self.month)

    def _previous_month_record(self, month: int):
        employee = self.current_employee()
        if employee is None:
            return None
        if month > 1:
            return self.records.get(month - 1)
        prev_year_records = self.database.months(employee.id, self.year - 1)
        return prev_year_records.get(12)

    def select_month(self, month: int, focus_day: int = 0):
        self.month = month
        self.timeline.set_selected_month(month)
        record = self.records.get(month)
        self.summary_work.set_value(work_time(record) if record is not None else "—")
        self.summary_bonus.set_value(money(record.bonus) if record is not None else "—")
        self.summary_net.set_value(money(record.net) if record is not None else "—")
        self.summary_net.widget.setEnabled(record is not None)
        if self.details_mode is not None:
            self.details.set_details(
                self.employee_name,
                self.year,
                month,
                self.details_mode,
                record,
                prev_record=self._previous_month_record(month),
                focus_day=focus_day,
            )

    def open_details(self, month: int, mode: str, focus_day: int = 0):
        opening = self.details_mode is None
        if opening:
            self.previous_focus = QApplication.focusWidget()
        self.details_mode = mode
        self.select_month(month, focus_day=focus_day)
        self.position_details()
        self.details.show()
        self.details.raise_()
        if opening:
            self.details.close_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def close_details(self):
        if self.details_mode is None:
            return
        if self.previous_focus is not None and isValid(self.previous_focus):
            self.previous_focus.setFocus(Qt.FocusReason.OtherFocusReason)
        self.previous_focus = None
        self.details_mode = None
        self.details.hide()
        self.position_details()

    def on_day_hours_changed(self, day: int, hours: int):
        employee = self.current_employee()
        if employee is None or self.month not in self.records:
            return
        self.database.save_work_hours(employee.id, self.year, self.month, day, hours)
        self.records = self.database.months(employee.id, self.year)
        self.timeline.update_records(self.records, self.year)
        self.select_month(self.month, focus_day=day)

    def fill_current_timesheet(self):
        employee = self.current_employee()
        if employee is None or self.month not in self.records:
            return
        self.database.fill_standard_timesheet(employee.id, self.year, self.month, 8)
        self.records = self.database.months(employee.id, self.year)
        self.timeline.update_records(self.records, self.year)
        self.select_month(self.month)

    def clear_current_timesheet(self):
        employee = self.current_employee()
        if employee is None or self.month not in self.records:
            return
        self.database.clear_timesheet(employee.id, self.year, self.month)
        self.records = self.database.months(employee.id, self.year)
        self.timeline.update_records(self.records, self.year)
        self.select_month(self.month)

    def open_payroll_editor(self, month: int):
        employee = self.current_employee()
        if employee is None:
            return
        existing = self.records.get(month)
        dlg = PayrollFormDialog(employee, self.year, month, existing, self.window)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            gross, bonus, deductions, fill_std = dlg.values()
            self.database.save_payroll(
                employee.id,
                self.year,
                month,
                gross,
                bonus,
                deductions,
                fill_standard_hours=fill_std,
            )
            self.month = month
            self.change_employee()

    def delete_current_payroll(self):
        employee = self.current_employee()
        if employee is None or self.month not in self.records:
            return
        answer = QMessageBox.question(
            self.window,
            tr("delete_payroll_title"),
            tr(
                "delete_payroll_confirm",
                employee=employee.name,
                month=month_name(self.month),
                year=self.year,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.database.delete_payroll(employee.id, self.year, self.month)
            self.change_employee()

    def export_current_payslip(self):
        employee = self.current_employee()
        record = self.records.get(self.month)
        if employee is None or record is None:
            return
        default_name = f"payslip-{self.year}-{self.month:02}.pdf"
        filename, _ = QFileDialog.getSaveFileName(
            self.window, tr("save_payslip_title"), default_name, "PDF (*.pdf)"
        )
        if not filename:
            return
        try:
            export_payslip_pdf(Path(filename), employee, self.year, self.month, record)
        except OSError as error:
            QMessageBox.critical(self.window, tr("export_error_title"), str(error))
            return
        QMessageBox.information(
            self.window, tr("export_saved_title"), tr("export_saved_body", path=filename)
        )

    def return_to_overview(self):
        self.close_details()
        self.window.overviewScroll.verticalScrollBar().setValue(0)

    def records_by_employee(self):
        return {
            employee_id: self.database.months(employee_id, self.year)
            for employee_id in self.employee_by_id
        }

    def show_employees(self):
        dialog = EmployeeDialog(
            self.database,
            self.year,
            self.window.employeePicker.currentData(),
            self.window,
        )
        dialog.data_changed.connect(self.refresh_employees)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            employee_id = dialog.selected_employee_id()
            self.refresh_employees(select_id=employee_id)
            self.return_to_overview()

    def show_reports(self):
        ReportsDialog(self.database, default_year=self.year, parent=self.window).exec()

    def show_assistant(self):
        if self.assistant_dialog is None:
            self.assistant_dialog = AssistantDialog(self.database, self.window)
            self.assistant_dialog.data_changed.connect(self.refresh_employees)
        self.assistant_dialog.show()
        self.assistant_dialog.raise_()
        self.assistant_dialog.activateWindow()

    def refresh_employees(self, select_id: int | None = None):
        target_id = select_id if select_id is not None else self.window.employeePicker.currentData()
        blocked = self.window.employeePicker.blockSignals(True)
        self.employee_by_id = {
            employee.id: employee for employee in self.database.employees()
        }
        self.window.employeePicker.clear()
        for employee in self.employee_by_id.values():
            self.window.employeePicker.addItem(employee.name, employee.id)
        selected_index = self.window.employeePicker.findData(target_id)
        if selected_index >= 0:
            self.window.employeePicker.setCurrentIndex(selected_index)
        self.window.employeePicker.blockSignals(blocked)
        self.change_employee()

    def eventFilter(self, watched, event):
        if (
            watched is self.window
            and event.type() == QEvent.Type.Close
            and self.assistant_dialog is not None
            and self.assistant_dialog.worker is not None
            and self.assistant_dialog.worker.isRunning()
        ):
            QMessageBox.warning(
                self.window,
                tr("ai_busy_title"),
                tr("ai_busy_body"),
            )
            return True
        if event.type() == QEvent.Type.Resize:
            self.position_details()
        return False

    def position_details(self):
        host = self.window.bodyHost
        width = min(360, max(320, int(host.width() * 0.27)))
        reserved = width if self.details_mode is not None and host.width() >= 1140 else 0
        self.window.bodyLayout.setContentsMargins(0, 0, reserved, 0)
        self.details.setGeometry(host.width() - width, 0, width, host.height())


def create_window(database_path: Path):
    QDir.setSearchPaths("salarypro", [str(ROOT)])
    window = QUiLoader().load(str(ROOT / "overview.ui"))
    window.setWindowIcon(app_icon())
    window.setStyleSheet((ROOT / "styles.qss").read_text(encoding="utf-8"))
    window.overview = Overview(window, Database(database_path))
    available = window.screen().availableGeometry()
    window.resize(
        min(window.width(), available.width() - 20),
        min(window.height(), available.height() - 50),
    )
    return window


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("SalaryPRO")
    app.setWindowIcon(app_icon())
    data = Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )
    try:
        window = create_window(data / "salarypro.sqlite3")
    except (OSError, RuntimeError, sqlite3.Error) as error:
        print(error, file=sys.stderr)
        QMessageBox.critical(None, "SalaryPRO", tr("app_open_error"))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

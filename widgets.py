"""Reusable UI widgets, interactive charts, and details drawer for SalaryPRO."""

from __future__ import annotations

import calendar

from PySide6.QtCore import Property, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedLayout,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database import MonthRecord, REPORT_MONTHS, REPORT_YEAR
from i18n import money, month_name, signed_money, tr, weekday_name, work_time


LEFT = Qt.AlignmentFlag.AlignLeft
RIGHT = Qt.AlignmentFlag.AlignRight
CENTER = Qt.AlignmentFlag.AlignCenter
MIDDLE = Qt.AlignmentFlag.AlignVCenter
SORT_ROLE = Qt.ItemDataRole.UserRole + 10


def label(text: str, name: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(name)
    return widget


def frame(name: str) -> QFrame:
    widget = QFrame()
    widget.setObjectName(name)
    return widget


def arrange(layout, margins=(0, 0, 0, 0), spacing=0):
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def add_dialog_heading(layout, title: str, subtitle: str):
    heading = QWidget()
    heading.setObjectName("dialogHeading")
    heading_layout = arrange(QVBoxLayout(heading), spacing=4)
    title_lbl = label(title, "dialogTitle")
    heading_layout.addWidget(title_lbl)
    description = label(subtitle, "dialogSubtitle")
    description.setWordWrap(True)
    heading_layout.addWidget(description)
    layout.addWidget(heading)
    return title_lbl, description


def add_dialog_stat(layout, caption: str, value: str):
    card = frame("dialogStat")
    card_layout = arrange(QVBoxLayout(card), (14, 10, 14, 10), 3)
    caption_lbl = label(caption, "dialogStatCaption")
    value_lbl = label(value, "dialogStatValue")
    card_layout.addWidget(caption_lbl)
    card_layout.addWidget(value_lbl)
    layout.addWidget(card, 1)
    return caption_lbl, value_lbl


def style_data_table(table: QTableWidget, row_height: int = 44):
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(row_height)
    table.horizontalHeader().setMinimumHeight(42)
    table.horizontalHeader().setHighlightSections(False)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setWordWrap(False)
    table.setTextElideMode(Qt.TextElideMode.ElideRight)


class NumericTableItem(QTableWidgetItem):
    """Table item that sorts by a numeric key rather than formatted display text."""

    def __init__(self, text: str, sort_value: float | int):
        super().__init__(text)
        self.setData(SORT_ROLE, sort_value)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        left = self.data(SORT_ROLE)
        right = other.data(SORT_ROLE)
        if left is not None and right is not None:
            return left < right
        return super().__lt__(other)


def app_icon() -> QIcon:
    """Vector-drawn SalaryPRO badge icon for taskbar and title bar."""
    result = QIcon()
    for px in (32, 64, 128):
        pixmap = QPixmap(px, px)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#322622"))
        r = px * 0.22
        painter.drawRoundedRect(QRectF(0, 0, px, px), r, r)
        # Chartreuse mini bars + dot (SalaryPRO motif)
        painter.setBrush(QColor("#e4e953"))
        bar_w = px * 0.14
        gap = px * 0.08
        start_x = px * 0.22
        bottom_y = px * 0.78
        heights = (px * 0.24, px * 0.40, px * 0.56)
        for i, h in enumerate(heights):
            x = start_x + i * (bar_w + gap)
            painter.drawRoundedRect(QRectF(x, bottom_y - h, bar_w, h), px * 0.04, px * 0.04)
        painter.end()
        result.addPixmap(pixmap)
    return result


def icon(name: str, color: QColor, size: int = 20) -> QIcon:
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 24, size / 24)
    pen = QPen(color)
    pen.setWidthF(1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if name == "calendar":
        painter.drawRoundedRect(QRectF(3, 5, 18, 16), 3, 3)
        painter.drawLine(3, 10, 21, 10)
        painter.drawLine(8, 3, 8, 7)
        painter.drawLine(16, 3, 16, 7)
    elif name == "people":
        painter.drawEllipse(QRectF(5, 4, 6, 6))
        painter.drawArc(QRectF(2, 12, 12, 10), 0, 180 * 16)
        painter.drawArc(QRectF(13, 4, 6, 6), -90 * 16, 180 * 16)
        painter.drawArc(QRectF(12, 12, 10, 10), 0, 75 * 16)
    elif name == "assistant":
        painter.drawRoundedRect(QRectF(4, 7, 16, 13), 4, 4)
        painter.drawLine(12, 3, 12, 7)
        painter.drawEllipse(QRectF(10.5, 1.5, 3, 3))
        painter.drawEllipse(QRectF(8, 11, 2, 2))
        painter.drawEllipse(QRectF(14, 11, 2, 2))
        painter.drawLine(9, 17, 15, 17)
    elif name == "plus":
        painter.drawLine(12, 5, 12, 19)
        painter.drawLine(5, 12, 19, 12)
    elif name == "edit":
        painter.drawLine(14, 5, 19, 10)
        painter.drawLine(5, 19, 9, 18)
        painter.drawLine(5, 19, 6, 15)
        painter.drawLine(6, 15, 16, 5)
        painter.drawLine(9, 18, 19, 8)
    elif name == "trash":
        painter.drawLine(4, 7, 20, 7)
        painter.drawLine(9, 4, 15, 4)
        painter.drawRoundedRect(QRectF(6, 7, 12, 13), 2, 2)
        painter.drawLine(10, 11, 10, 16)
        painter.drawLine(14, 11, 14, 16)
    elif name == "pdf":
        painter.drawRoundedRect(QRectF(5, 3, 14, 18), 2, 2)
        painter.drawLine(8, 9, 16, 9)
        painter.drawLine(8, 13, 16, 13)
        painter.drawLine(8, 17, 13, 17)
    else:
        painter.drawLine(5, 20, 5, 14)
        painter.drawLine(12, 20, 12, 9)
        painter.drawLine(19, 20, 19, 4)
    painter.end()
    result = QIcon()
    result.addPixmap(pixmap, QIcon.Mode.Normal)
    result.addPixmap(pixmap, QIcon.Mode.Disabled)
    return result


class Metric:
    def __init__(self, caption: str, *, action=False, horizontal=False, name=""):
        self.action = action
        self.horizontal = horizontal
        self.widget = QPushButton() if action else QFrame()
        self.widget.setObjectName(name)
        self._base_caption = caption
        self.caption = label(caption, "metricCaption")
        self.value = label("—", "metricValue")
        layout_type = QHBoxLayout if horizontal else QVBoxLayout
        layout = arrange(layout_type(self.widget), (10, 5, 10, 5), 3)
        layout.addWidget(self.caption)
        if horizontal:
            layout.addStretch()
        else:
            self.value.setWordWrap(True)
        layout.addWidget(self.value)
        if action:
            self.widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
            self.widget.setCursor(Qt.CursorShape.PointingHandCursor)
            self.caption.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.value.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            if horizontal:
                arrow = label("›", "metricArrow")
                arrow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                layout.addWidget(arrow)
            else:
                self.caption.setText(caption + "  ›")
                self.widget.setMinimumHeight(58)

    def set_caption(self, caption: str):
        self._base_caption = caption
        if self.action and not self.horizontal:
            self.caption.setText(caption + "  ›")
        else:
            self.caption.setText(caption)

    def set_value(self, value: str):
        self.value.setText(value)
        if isinstance(self.widget, QPushButton):
            self.widget.setAccessibleName(f"{self._base_caption} · {value}")


class HoursChart(QAbstractButton):
    day_clicked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("hoursChart")
        self._ink = QColor("#49342b")
        self._grid = QColor("#ebe3da")
        self._axis = QColor("#67554b")
        self._accent = QColor("#c5ca28")
        self.hours: tuple[int, ...] = ()
        self._year = REPORT_YEAR
        self._month = 9
        self._hover_day = 0
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.retranslate()

    ink = Property(QColor, lambda self: self._ink, lambda self, value: setattr(self, "_ink", value))
    grid = Property(QColor, lambda self: self._grid, lambda self, value: setattr(self, "_grid", value))
    axis = Property(QColor, lambda self: self._axis, lambda self, value: setattr(self, "_axis", value))

    def retranslate(self):
        self.setAccessibleName(tr("chart_acc"))
        self.setToolTip(tr("chart_tip"))

    def sizeHint(self):
        return QSize(285, 154)

    def minimumSizeHint(self):
        return QSize(142, 154)

    def set_hours(self, hours: tuple[int, ...], year: int = REPORT_YEAR, month: int = 9):
        self.hours = hours
        self._year = year
        self._month = month
        self._hover_day = 0
        self.update()

    def _geometry_metrics(self):
        rows = max(12, max(self.hours)) if self.hours else 12
        columns = len(self.hours) if self.hours else 30
        cell = min((self.width() - 34) / columns, (self.height() - 30) / rows)
        left = 27 + (self.width() - 34 - columns * cell) / 2
        bottom = self.height() - 24 - (self.height() - 30 - rows * cell) / 2
        return rows, columns, cell, left, bottom

    def _day_at_pos(self, x: float, y: float) -> int:
        if not self.hours:
            return 0
        rows, columns, cell, left, bottom = self._geometry_metrics()
        top = bottom - rows * cell
        if x < left or x > left + columns * cell or y < top - 4 or y > bottom + 18:
            return 0
        col = int((x - left) / cell)
        if 0 <= col < columns:
            return col + 1
        return 0

    def mouseMoveEvent(self, event):
        day = self._day_at_pos(event.position().x(), event.position().y())
        if day != self._hover_day:
            self._hover_day = day
            if day > 0 and day <= len(self.hours):
                wd = weekday_name(calendar.weekday(self._year, self._month, day))
                self.setToolTip(
                    tr(
                        "chart_day_tip",
                        day=day,
                        month=self._month,
                        weekday=wd,
                        hours=self.hours[day - 1],
                    )
                )
            else:
                self.setToolTip(tr("chart_tip"))
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_day != 0:
            self._hover_day = 0
            self.setToolTip(tr("chart_tip"))
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            day = self._day_at_pos(event.position().x(), event.position().y())
            self.day_clicked.emit(day)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        if not self.hours:
            return
        painter = QPainter(self)
        painter.setFont(self.font())
        rows, columns, cell, left, bottom = self._geometry_metrics()
        gap = min(2.0, cell / 4.0)
        hover_col = self._hover_day - 1

        if 0 <= hover_col < columns:
            col_rect = QRectF(
                left + hover_col * cell - gap / 2,
                bottom - rows * cell - 2,
                cell,
                rows * cell + 4,
            )
            painter.fillRect(col_rect, QColor(228, 233, 83, 65))

        for column, hrs in enumerate(self.hours):
            is_hovered = column == hover_col
            for row in range(rows):
                if row < hrs:
                    color = QColor("#292914") if is_hovered else self._ink
                else:
                    color = QColor("#e3d7c9") if is_hovered else self._grid
                rect = QRectF(
                    left + column * cell,
                    bottom - (row + 1) * cell,
                    cell - gap,
                    cell - gap,
                )
                painter.fillRect(rect, color)

        painter.setPen(self._axis)
        step = 4 if rows <= 16 else 6
        for h_tick in range(0, rows + 1, step):
            y = bottom - h_tick * cell
            painter.drawText(QRectF(left - 28, y - 8, 22, 16), RIGHT | MIDDLE, f"{h_tick}")
        for day in (1, 5, 10, 15, 20, 25, columns):
            if day <= columns:
                x = left + (day - 0.5) * cell
                painter.drawText(QRectF(x - 10, bottom + 4, 20, 16), CENTER, f"{day:02}")
        if self.hasFocus():
            painter.setPen(QPen(self._axis, 1, Qt.PenStyle.DotLine))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)


class MonthCard(QFrame):
    add_requested = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("monthCard")
        self.pages = arrange(QStackedLayout(self))

        populated = QWidget()
        content = arrange(QVBoxLayout(populated), (10, 10, 10, 10), 8)
        highlights = frame("highlights")
        highlight_layout = arrange(QVBoxLayout(highlights), (5, 4, 5, 4), 2)
        self.bonus = Metric(tr("bonus"), horizontal=True, name="bonusRow")
        self.net = Metric(tr("net"), action=True, horizontal=True, name="netRow")
        highlight_layout.addWidget(self.bonus.widget)
        highlight_layout.addWidget(self.net.widget)
        content.addWidget(highlights)

        graph = frame("graphFrame")
        graph_layout = arrange(QVBoxLayout(graph), (10, 8, 10, 5), 1)
        self.chart_title = QPushButton(tr("chart_title"))
        self.chart_title.setObjectName("chartTitle")
        self.chart_title.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chart = HoursChart()
        graph_layout.addWidget(self.chart_title)
        graph_layout.addWidget(self.chart)
        self.legend = label(tr("chart_legend"), "chartLegend")
        self.legend.setAlignment(RIGHT)
        graph_layout.addWidget(self.legend)
        content.addWidget(graph)

        self.work = Metric(tr("work_time"), name="workRow")
        content.addWidget(self.work.widget)
        self.pages.addWidget(populated)

        empty = QWidget()
        empty_layout = arrange(QVBoxLayout(empty), (16, 16, 16, 16), 12)
        empty_layout.addStretch()
        calendar_label = label("", "emptyIcon")
        empty_layout.addWidget(calendar_label, 0, CENTER)
        self.empty_message = label(tr("empty_data"), "emptyMessage")
        self.empty_message.setWordWrap(True)
        self.empty_message.setAlignment(CENTER)
        empty_layout.addWidget(self.empty_message)
        self.add_button = QPushButton(tr("add_month_data"))
        self.add_button.setObjectName("emptyAddButton")
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(self.add_requested.emit)
        empty_layout.addWidget(self.add_button, 0, CENTER)
        empty_layout.addStretch()
        self.pages.addWidget(empty)
        calendar_label.ensurePolished()
        calendar_label.setPixmap(
            icon("calendar", calendar_label.palette().windowText().color(), 38).pixmap(38)
        )
        self._last_record: MonthRecord | None = None
        self._last_year = REPORT_YEAR
        self._last_month = 9

    def retranslate(self):
        self.bonus.set_caption(tr("bonus"))
        self.net.set_caption(tr("net"))
        self.work.set_caption(tr("work_time"))
        self.chart_title.setText(tr("chart_title"))
        self.legend.setText(tr("chart_legend"))
        self.empty_message.setText(tr("empty_data"))
        self.add_button.setText(tr("add_month_data"))
        self.chart.retranslate()
        if self._last_record is not None:
            self.work.set_value(work_time(self._last_record))

    def set_active(self, active: bool):
        if self.property("active") != active:
            self.setProperty("active", active)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()

    def update_record(self, record: MonthRecord | None, year: int = REPORT_YEAR, month: int = 9):
        self._last_record = record
        self._last_year = year
        self._last_month = month
        missing = record is None
        if self.property("empty") != missing:
            self.setProperty("empty", missing)
            self.style().unpolish(self)
            self.style().polish(self)
            self.update()
        self.pages.setCurrentIndex(1 if missing else 0)
        if record is not None:
            self.bonus.set_value(money(record.bonus))
            self.net.set_value(money(record.net))
            self.work.set_value(work_time(record))
            self.chart.set_hours(record.daily_hours, year, month)


class Timeline(QWidget):
    month_selected = Signal(int)
    pay_clicked = Signal(int)
    timesheet_clicked = Signal(int, int)
    add_month_clicked = Signal(int)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("timeline")
        self._line = QColor("#9e8b7b")
        self.visible_months: tuple[int, int, int] = REPORT_MONTHS
        self._year = REPORT_YEAR
        root_layout = arrange(QVBoxLayout(self), (0, 2, 0, 0))
        self.columns = arrange(QHBoxLayout(), spacing=15)
        root_layout.addLayout(self.columns)
        self.group = QButtonGroup(self)
        self.slot_buttons: list[QPushButton] = []
        self.slot_cards: list[MonthCard] = []

        for slot in range(3):
            column = arrange(QVBoxLayout(), spacing=30)
            self.columns.addLayout(column, 1)
            button = QPushButton(month_name(self.visible_months[slot]))
            button.setObjectName("monthButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            column.addWidget(button, 0, LEFT)
            button.ensurePolished()
            button.setIcon(icon("calendar", button.palette().buttonText().color()))
            self.group.addButton(button, slot)
            self.slot_buttons.append(button)

            card = MonthCard(self)
            self.slot_cards.append(card)
            offset = arrange(QHBoxLayout(), (17, 0, 0, 0))
            offset.addWidget(card)
            column.addLayout(offset, 1)

            card.net.widget.clicked.connect(
                lambda checked=False, s=slot: self.pay_clicked.emit(self.visible_months[s])
            )
            card.chart_title.clicked.connect(
                lambda checked=False, s=slot: self.timesheet_clicked.emit(self.visible_months[s], 0)
            )
            card.chart.day_clicked.connect(
                lambda day, s=slot: self.timesheet_clicked.emit(self.visible_months[s], day)
            )
            card.add_requested.connect(
                lambda s=slot: self.add_month_clicked.emit(self.visible_months[s])
            )

        self.group.idClicked.connect(lambda slot: self.month_selected.emit(self.visible_months[slot]))

    line = Property(QColor, lambda self: self._line, lambda self, value: setattr(self, "_line", value))

    @property
    def buttons(self) -> dict[int, QPushButton]:
        return {m: self.slot_buttons[i] for i, m in enumerate(self.visible_months)}

    @property
    def cards(self) -> dict[int, MonthCard]:
        return {m: self.slot_cards[i] for i, m in enumerate(self.visible_months)}

    def set_months(self, months: tuple[int, int, int]):
        self.visible_months = months
        for slot, month in enumerate(months):
            self.slot_buttons[slot].setText(month_name(month))
        self.update()

    def retranslate(self):
        for slot, month in enumerate(self.visible_months):
            self.slot_buttons[slot].setText(month_name(month))
            self.slot_cards[slot].retranslate()

    def set_selected_month(self, month: int):
        for slot, m in enumerate(self.visible_months):
            is_selected = m == month
            self.slot_buttons[slot].setChecked(is_selected)
            self.slot_cards[slot].set_active(is_selected)

    def update_records(self, records: dict[int, MonthRecord], year: int = REPORT_YEAR):
        self._year = year
        for slot, month in enumerate(self.visible_months):
            self.slot_cards[slot].update_record(records.get(month), year, month)
            self.columns.setStretch(slot, 4 if month in records else 2)
        self.update()

    def paintEvent(self, event):
        if not self.slot_buttons:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self._line, 1))
        y = self.slot_buttons[0].geometry().center().y() + 0.5
        painter.drawLine(0, int(y), self.width() - 1, int(y))
        for button, card_widget in zip(self.slot_buttons, self.slot_cards):
            card = card_widget.geometry()
            x = button.x() + 7.5
            top = card.y() + 22.5
            path = QPainterPath()
            path.moveTo(x, y)
            path.lineTo(x, top - 9)
            path.quadTo(x, top, x + 9, top)
            path.lineTo(card.x() + 1, top)
            painter.drawPath(path)


class HoursSpinDelegate(QStyledItemDelegate):
    """Inline 0..24 hour spinbox editor for the daily timesheet table."""

    def createEditor(self, parent, option, index):
        spin = QSpinBox(parent)
        spin.setRange(0, 24)
        spin.setSuffix(f" {tr('hours_short')}")
        spin.setAlignment(RIGHT)
        return spin

    def setEditorData(self, editor, index):
        val = index.data(Qt.ItemDataRole.UserRole)
        editor.setValue(int(val) if val is not None else 0)

    def setModelData(self, editor, model, index):
        val = editor.value()
        model.setData(index, val, Qt.ItemDataRole.UserRole)
        model.setData(index, f"{val} {tr('hours_short')}", Qt.ItemDataRole.DisplayRole)


class DetailsPanel(QFrame):
    day_hours_changed = Signal(int, int)
    fill_standard_requested = Signal()
    clear_hours_requested = Signal()
    edit_payroll_requested = Signal()
    delete_payroll_requested = Signal()
    export_payslip_requested = Signal()
    add_payroll_requested = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("detailsPanel")
        self._updating_table = False
        self._current_mode = "timesheet"

        layout = arrange(QVBoxLayout(self), (20, 17, 20, 18), 12)
        heading = arrange(QHBoxLayout(), spacing=6)
        self.title = label(tr("drawer_timesheet"), "drawerTitle")
        self.close_button = QPushButton("×")
        self.close_button.setObjectName("closePanel")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        heading.addWidget(self.title, 1)
        heading.addWidget(self.close_button)
        layout.addLayout(heading)

        context = frame("drawerContext")
        context_layout = arrange(QVBoxLayout(context), (12, 8, 12, 8), 2)
        self.employee = label("", "drawerEmployee")
        self.employee.setWordWrap(True)
        self.month = label("", "drawerMonth")
        context_layout.addWidget(self.employee)
        context_layout.addWidget(self.month)
        layout.addWidget(context)

        self.pages = QStackedLayout()
        layout.addLayout(self.pages, 1)

        # Page 0: Attendance / Timesheet
        attendance = QWidget()
        attendance_layout = arrange(QVBoxLayout(attendance), spacing=8)
        self.total = label("", "drawerTotal")
        attendance_layout.addWidget(self.total)
        self.timesheet_hint = label(tr("timesheet_hint"), "drawerHint")
        self.timesheet_hint.setWordWrap(True)
        attendance_layout.addWidget(self.timesheet_hint)
        self.table = QTableWidget(0, 2)
        self.table.setObjectName("dayTable")
        self.table.setHorizontalHeaderLabels([tr("col_day"), tr("col_work_time")])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(31)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setItemDelegateForColumn(1, HoursSpinDelegate(self.table))
        self.table.itemChanged.connect(self._on_day_item_changed)
        attendance_layout.addWidget(self.table, 1)

        ts_actions = arrange(QHBoxLayout(), spacing=8)
        self.fill_button = QPushButton(tr("fill_8h"))
        self.fill_button.setObjectName("drawerSecondaryButton")
        self.fill_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fill_button.clicked.connect(self.fill_standard_requested.emit)
        self.clear_button = QPushButton(tr("clear_hours"))
        self.clear_button.setObjectName("drawerGhostButton")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self.clear_hours_requested.emit)
        ts_actions.addWidget(self.fill_button, 1)
        ts_actions.addWidget(self.clear_button)
        attendance_layout.addLayout(ts_actions)
        self.pages.addWidget(attendance)

        # Page 1: Payroll breakdown
        pay = QWidget()
        pay_layout = arrange(QVBoxLayout(pay), spacing=8)
        self.pay_rows: list[Metric] = []
        self._pay_keys = ("gross", "bonus", "deductions", "net")
        for key in self._pay_keys:
            name = "drawerNet" if key == "net" else "drawerPayRow"
            metric = Metric(tr(key), horizontal=True, name=name)
            self.pay_rows.append(metric)
            pay_layout.addWidget(metric.widget)

        self.extra_card = frame("drawerExtraCard")
        extra_layout = arrange(QVBoxLayout(self.extra_card), (10, 8, 10, 8), 4)
        self.hourly_metric = Metric(tr("hourly_rate"), horizontal=True, name="drawerMiniRow")
        self.delta_metric = Metric(tr("vs_prev_month"), horizontal=True, name="drawerMiniRow")
        extra_layout.addWidget(self.hourly_metric.widget)
        extra_layout.addWidget(self.delta_metric.widget)
        pay_layout.addWidget(self.extra_card)
        pay_layout.addStretch()

        self.edit_pay_button = QPushButton(tr("edit_payroll"))
        self.edit_pay_button.setObjectName("drawerPrimaryButton")
        self.edit_pay_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_pay_button.clicked.connect(self.edit_payroll_requested.emit)
        pay_layout.addWidget(self.edit_pay_button)

        pay_secondary = arrange(QHBoxLayout(), spacing=8)
        self.payslip_button = QPushButton(tr("export_payslip"))
        self.payslip_button.setObjectName("drawerSecondaryButton")
        self.payslip_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.payslip_button.clicked.connect(self.export_payslip_requested.emit)
        self.delete_pay_button = QPushButton(tr("delete_payroll"))
        self.delete_pay_button.setObjectName("drawerDangerButton")
        self.delete_pay_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_pay_button.clicked.connect(self.delete_payroll_requested.emit)
        pay_secondary.addWidget(self.payslip_button, 1)
        pay_secondary.addWidget(self.delete_pay_button)
        pay_layout.addLayout(pay_secondary)
        self.pages.addWidget(pay)

        # Page 2: Empty
        empty_wrap = QWidget()
        empty_layout = arrange(QVBoxLayout(empty_wrap), spacing=12)
        empty_layout.addStretch()
        self.empty_label = label(tr("empty_data"), "emptyMessage")
        self.empty_label.setAlignment(CENTER)
        empty_layout.addWidget(self.empty_label)
        self.empty_add_button = QPushButton(tr("add_month_data"))
        self.empty_add_button.setObjectName("drawerPrimaryButton")
        self.empty_add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_add_button.clicked.connect(self.add_payroll_requested.emit)
        empty_layout.addWidget(self.empty_add_button, 0, CENTER)
        empty_layout.addStretch()
        self.pages.addWidget(empty_wrap)

        self.retranslate()
        self.hide()

    def retranslate(self):
        self.setAccessibleName(tr("drawer_acc"))
        self.close_button.setAccessibleName(tr("drawer_close_tip"))
        self.close_button.setToolTip(tr("drawer_close_tip"))
        self.title.setText(
            tr("drawer_timesheet") if self._current_mode == "timesheet" else tr("drawer_payroll")
        )
        self.table.setHorizontalHeaderLabels([tr("col_day"), tr("col_work_time")])
        self.timesheet_hint.setText(tr("timesheet_hint"))
        self.fill_button.setText(tr("fill_8h"))
        self.clear_button.setText(tr("clear_hours"))
        for metric, key in zip(self.pay_rows, self._pay_keys):
            metric.set_caption(tr(key))
        self.hourly_metric.set_caption(tr("hourly_rate"))
        self.delta_metric.set_caption(tr("vs_prev_month"))
        self.edit_pay_button.setText(tr("edit_payroll"))
        self.payslip_button.setText(tr("export_payslip"))
        self.delete_pay_button.setText(tr("delete_payroll"))
        self.empty_label.setText(tr("empty_data"))
        self.empty_add_button.setText(tr("add_month_data"))

    def _on_day_item_changed(self, item: QTableWidgetItem):
        if self._updating_table or item.column() != 1:
            return
        day = item.row() + 1
        hours = item.data(Qt.ItemDataRole.UserRole)
        if hours is not None:
            self.day_hours_changed.emit(day, int(hours))

    def highlight_day(self, day: int):
        if day > 0 and day <= self.table.rowCount():
            self.table.selectRow(day - 1)
            item = self.table.item(day - 1, 0)
            if item:
                self.table.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def set_details(
        self,
        employee: str,
        year: int,
        month: int,
        mode: str,
        record: MonthRecord | None,
        prev_record: MonthRecord | None = None,
        focus_day: int = 0,
    ):
        self._current_mode = mode
        self.title.setText(
            tr("drawer_timesheet") if mode == "timesheet" else tr("drawer_payroll")
        )
        self.employee.setText(employee)
        self.month.setText(tr("drawer_month_fmt", month=month_name(month), year=year))
        if record is None:
            self.pages.setCurrentIndex(2)
        elif mode == "timesheet":
            self.pages.setCurrentIndex(0)
            self.total.setText(work_time(record))
            self._updating_table = True
            self.table.setRowCount(len(record.daily_hours))
            bold_font = QFont(self.table.font())
            bold_font.setWeight(QFont.Weight.DemiBold)
            weekend_brush = QBrush(QColor("#8e7b6d"))
            muted_brush = QBrush(QColor("#9c8a7d"))
            active_brush = QBrush(QColor("#2d211c"))
            for day, hrs in enumerate(record.daily_hours, 1):
                wd_idx = calendar.weekday(year, month, day)
                is_weekend = wd_idx >= 5
                day_item = QTableWidgetItem(f"{day:02}.{month:02} · {weekday_name(wd_idx)}")
                day_item.setFlags(day_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if is_weekend:
                    day_item.setForeground(weekend_brush)

                hrs_item = QTableWidgetItem(f"{hrs} {tr('hours_short')}")
                hrs_item.setData(Qt.ItemDataRole.UserRole, hrs)
                hrs_item.setTextAlignment(RIGHT | MIDDLE)
                if hrs > 0:
                    hrs_item.setFont(bold_font)
                    hrs_item.setForeground(active_brush)
                else:
                    hrs_item.setForeground(muted_brush)

                self.table.setItem(day - 1, 0, day_item)
                self.table.setItem(day - 1, 1, hrs_item)
            self._updating_table = False
            if focus_day > 0:
                self.highlight_day(focus_day)
            else:
                self.table.scrollToTop()
        else:
            self.pages.setCurrentIndex(1)
            for metric, value in zip(
                self.pay_rows,
                (record.gross, record.bonus, -record.deductions, record.net),
            ):
                metric.set_value(money(value))
            if record.work_hours > 0:
                rate_str = money(record.hourly_rate).replace("₸", tr("hour_per_unit"))
                self.hourly_metric.set_value(rate_str)
            else:
                self.hourly_metric.set_value("—")
            if prev_record is not None:
                diff = record.net - prev_record.net
                self.delta_metric.set_value(signed_money(diff))
                self.delta_metric.widget.show()
            else:
                self.delta_metric.widget.hide()

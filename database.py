"""SQLite storage and schema migrations for SalaryPRO."""

from __future__ import annotations

import calendar
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


REPORT_YEAR = 2026
REPORT_MONTHS = (8, 9, 10)
SCHEMA_VERSION = 2

SCHEMA_V2 = (
    """CREATE TABLE IF NOT EXISTS employee (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        initials TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT '',
        base_salary INTEGER NOT NULL DEFAULT 0 CHECK (base_salary >= 0)
    )""",
    """CREATE TABLE IF NOT EXISTS payroll (
        employee_id INTEGER NOT NULL REFERENCES employee(id) ON DELETE CASCADE,
        year INTEGER NOT NULL CHECK (year BETWEEN 1900 AND 2200),
        month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
        gross INTEGER NOT NULL CHECK (gross >= 0),
        bonus INTEGER NOT NULL CHECK (bonus >= 0),
        deductions INTEGER NOT NULL CHECK (deductions BETWEEN 0 AND gross + bonus),
        PRIMARY KEY (employee_id, year, month)
    )""",
    """CREATE TABLE IF NOT EXISTS timesheet (
        employee_id INTEGER NOT NULL,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL,
        day INTEGER NOT NULL CHECK (day BETWEEN 1 AND 31),
        hours INTEGER NOT NULL CHECK (hours BETWEEN 0 AND 24),
        PRIMARY KEY (employee_id, year, month, day),
        FOREIGN KEY (employee_id, year, month)
            REFERENCES payroll(employee_id, year, month) ON DELETE CASCADE
    )""",
)

DEMO_EMPLOYEES = (
    (1, "Айдана С.", "АС", "Өнім менеджері", 340_000),
    (2, "Нұрлан Ә.", "НӘ", "Бағдарламашы", 360_000),
    (3, "Меруерт Қ.", "МҚ", "Дизайнер", 310_000),
)

# Employee, month, working days, base pay, bonus, deductions.
DEMO_PAYROLL = (
    (1, 8, 19, 332_000, 30_000, 42_000),
    (1, 9, 21, 342_000, 90_000, 52_000),
    (2, 8, 20, 350_000, 45_000, 47_000),
    (2, 9, 20, 360_000, 55_000, 50_000),
    (2, 10, 21, 365_000, 60_000, 51_000),
    (3, 8, 18, 285_000, 25_000, 36_000),
    (3, 9, 19, 300_000, 35_000, 40_000),
    (3, 10, 22, 325_000, 50_000, 44_000),
)


@dataclass(frozen=True)
class Employee:
    id: int
    name: str
    initials: str
    role: str = ""
    base_salary: int = 0


@dataclass(frozen=True)
class MonthRecord:
    gross: int
    bonus: int
    deductions: int
    daily_hours: tuple[int, ...]

    @property
    def work_days(self) -> int:
        return sum(hours > 0 for hours in self.daily_hours)

    @property
    def work_hours(self) -> int:
        return sum(self.daily_hours)

    @property
    def total_accrued(self) -> int:
        return self.gross + self.bonus

    @property
    def net(self) -> int:
        return self.gross + self.bonus - self.deductions

    @property
    def hourly_rate(self) -> int:
        return round(self.net / self.work_hours) if self.work_hours > 0 else 0


def make_initials(name: str) -> str:
    """Derive 1-2 uppercase initials from an employee name."""
    parts = [part.strip(".,- ") for part in name.strip().split() if part.strip(".,- ")]
    if not parts:
        return "?"
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return parts[0][:2].upper()


def standard_weekday_hours(year: int, month: int, hours_per_day: int = 8) -> tuple[int, ...]:
    """Return a tuple of hours for every day in the month (hours_per_day on Mon-Fri, 0 on Sat-Sun)."""
    days = calendar.monthrange(year, month)[1]
    return tuple(
        hours_per_day if calendar.weekday(year, month, day) < 5 else 0
        for day in range(1, days + 1)
    )


def demo_hours(employee_id: int, month: int, work_days: int) -> tuple[int, ...]:
    days = calendar.monthrange(REPORT_YEAR, month)[1]
    weekdays = [day for day in range(1, days + 1) if calendar.weekday(REPORT_YEAR, month, day) < 5]
    shift = (employee_id + month) % len(weekdays)
    scheduled = sorted((weekdays[shift:] + weekdays[:shift])[:work_days])
    hours = [0] * days
    paired_days = work_days - work_days % 2
    for index, day in enumerate(scheduled):
        hours[day - 1] = (10, 6, 9, 7, 8, 8)[index % 6] if index < paired_days else 8
    return tuple(hours)


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in SCHEMA_V2:
                    connection.execute(statement)
                connection.executemany(
                    "INSERT INTO employee (id, name, initials, role, base_salary) VALUES (?, ?, ?, ?, ?)",
                    DEMO_EMPLOYEES,
                )
                for employee_id, month, work_days, gross, bonus, deductions in DEMO_PAYROLL:
                    key = (employee_id, REPORT_YEAR, month)
                    connection.execute(
                        "INSERT INTO payroll VALUES (?, ?, ?, ?, ?, ?)",
                        (*key, gross, bonus, deductions),
                    )
                    hours = demo_hours(employee_id, month, work_days)
                    connection.executemany(
                        "INSERT INTO timesheet VALUES (?, ?, ?, ?, ?)",
                        ((*key, day, count) for day, count in enumerate(hours, 1)),
                    )
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            elif version == 1:
                self._migrate_v1_to_v2(connection)

    @staticmethod
    def _migrate_v1_to_v2(connection: sqlite3.Connection) -> None:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(employee)").fetchall()
        }
        if "role" not in columns:
            connection.execute("ALTER TABLE employee ADD COLUMN role TEXT NOT NULL DEFAULT ''")
        if "base_salary" not in columns:
            connection.execute(
                "ALTER TABLE employee ADD COLUMN base_salary INTEGER NOT NULL DEFAULT 0"
            )
        demo_meta = {emp_id: (role, salary) for emp_id, _, _, role, salary in DEMO_EMPLOYEES}
        for emp_id, (role, salary) in demo_meta.items():
            connection.execute(
                """UPDATE employee
                   SET role = CASE WHEN role = '' THEN ? ELSE role END,
                       base_salary = CASE WHEN base_salary = 0 THEN ? ELSE base_salary END
                   WHERE id = ?""",
                (role, salary, emp_id),
            )
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def employees(self) -> list[Employee]:
        with closing(self.connect()) as connection:
            return [
                Employee(*row)
                for row in connection.execute(
                    "SELECT id, name, initials, role, base_salary FROM employee ORDER BY id"
                )
            ]

    def get_employee(self, employee_id: int) -> Employee | None:
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT id, name, initials, role, base_salary FROM employee WHERE id = ?",
                (employee_id,),
            ).fetchone()
        return Employee(*row) if row else None

    def add_employee(
        self,
        name: str,
        initials: str = "",
        role: str = "",
        base_salary: int = 0,
    ) -> Employee:
        clean_name = name.strip()
        clean_initials = initials.strip() or make_initials(clean_name)
        clean_role = role.strip()
        if not clean_name or len(clean_name) > 120:
            raise ValueError("Employee name must contain 1-120 characters.")
        if not clean_initials or len(clean_initials) > 12:
            raise ValueError("Employee initials must contain 1-12 characters.")
        if len(clean_role) > 120:
            raise ValueError("Employee role must be at most 120 characters.")
        if base_salary < 0:
            raise ValueError("Base salary cannot be negative.")
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                "INSERT INTO employee (name, initials, role, base_salary) VALUES (?, ?, ?, ?)",
                (clean_name, clean_initials, clean_role, int(base_salary)),
            )
            employee_id = cursor.lastrowid
        return Employee(employee_id, clean_name, clean_initials, clean_role, int(base_salary))

    def update_employee(
        self,
        employee_id: int,
        name: str,
        initials: str,
        role: str = "",
        base_salary: int = 0,
    ) -> Employee:
        clean_name = name.strip()
        clean_initials = initials.strip() or make_initials(clean_name)
        clean_role = role.strip()
        if not clean_name or len(clean_name) > 120:
            raise ValueError("Employee name must contain 1-120 characters.")
        if not clean_initials or len(clean_initials) > 12:
            raise ValueError("Employee initials must contain 1-12 characters.")
        if len(clean_role) > 120:
            raise ValueError("Employee role must be at most 120 characters.")
        if base_salary < 0:
            raise ValueError("Base salary cannot be negative.")
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                """UPDATE employee
                   SET name = ?, initials = ?, role = ?, base_salary = ?
                   WHERE id = ?""",
                (clean_name, clean_initials, clean_role, int(base_salary), employee_id),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Employee ID {employee_id} does not exist.")
        return Employee(employee_id, clean_name, clean_initials, clean_role, int(base_salary))

    def delete_employee(self, employee_id: int) -> bool:
        with closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM timesheet WHERE employee_id = ?", (employee_id,))
            connection.execute("DELETE FROM payroll WHERE employee_id = ?", (employee_id,))
            cursor = connection.execute("DELETE FROM employee WHERE id = ?", (employee_id,))
            return cursor.rowcount > 0

    def save_payroll(
        self,
        employee_id: int,
        year: int,
        month: int,
        gross: int,
        bonus: int,
        deductions: int,
        *,
        fill_standard_hours: bool = False,
    ) -> None:
        if year < 1900 or year > 2200:
            raise ValueError("Year must be between 1900 and 2200.")
        if month not in range(1, 13):
            raise ValueError("Month must be between 1 and 12.")
        if min(gross, bonus, deductions) < 0:
            raise ValueError("Payroll amounts cannot be negative.")
        if deductions > gross + bonus:
            raise ValueError("Deductions cannot exceed gross pay plus bonus.")
        with closing(self.connect()) as connection, connection:
            existed = (
                connection.execute(
                    "SELECT 1 FROM payroll WHERE employee_id = ? AND year = ? AND month = ?",
                    (employee_id, year, month),
                ).fetchone()
                is not None
            )
            connection.execute(
                """INSERT INTO payroll
                   (employee_id, year, month, gross, bonus, deductions)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(employee_id, year, month) DO UPDATE SET
                       gross = excluded.gross,
                       bonus = excluded.bonus,
                       deductions = excluded.deductions""",
                (employee_id, year, month, int(gross), int(bonus), int(deductions)),
            )
            days = calendar.monthrange(year, month)[1]
            if fill_standard_hours and not existed:
                default_hours = standard_weekday_hours(year, month, 8)
                connection.executemany(
                    """INSERT OR IGNORE INTO timesheet
                       (employee_id, year, month, day, hours) VALUES (?, ?, ?, ?, ?)""",
                    (
                        (employee_id, year, month, day, count)
                        for day, count in enumerate(default_hours, 1)
                    ),
                )
            else:
                connection.executemany(
                    """INSERT OR IGNORE INTO timesheet
                       (employee_id, year, month, day, hours) VALUES (?, ?, ?, ?, 0)""",
                    ((employee_id, year, month, day) for day in range(1, days + 1)),
                )

    def delete_payroll(self, employee_id: int, year: int, month: int) -> bool:
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "DELETE FROM timesheet WHERE employee_id = ? AND year = ? AND month = ?",
                (employee_id, year, month),
            )
            cursor = connection.execute(
                "DELETE FROM payroll WHERE employee_id = ? AND year = ? AND month = ?",
                (employee_id, year, month),
            )
            return cursor.rowcount > 0

    def save_work_hours(
        self, employee_id: int, year: int, month: int, day: int, hours: int
    ) -> None:
        if month not in range(1, 13):
            raise ValueError("Month must be between 1 and 12.")
        if day not in range(1, calendar.monthrange(year, month)[1] + 1):
            raise ValueError("Day is outside the selected month.")
        if hours not in range(25):
            raise ValueError("Work hours must be between 0 and 24.")
        with closing(self.connect()) as connection, connection:
            connection.execute(
                """INSERT INTO timesheet (employee_id, year, month, day, hours)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(employee_id, year, month, day) DO UPDATE SET
                       hours = excluded.hours""",
                (employee_id, year, month, day, int(hours)),
            )

    def save_work_hours_bulk(
        self, employee_id: int, year: int, month: int, day_hours: dict[int, int]
    ) -> None:
        if month not in range(1, 13):
            raise ValueError("Month must be between 1 and 12.")
        days_in_month = calendar.monthrange(year, month)[1]
        validated: list[tuple[int, int]] = []
        for day, hours in day_hours.items():
            if day not in range(1, days_in_month + 1):
                raise ValueError(f"Day {day} is outside the selected month.")
            if hours not in range(25):
                raise ValueError("Work hours must be between 0 and 24.")
            validated.append((day, int(hours)))
        with closing(self.connect()) as connection, connection:
            connection.executemany(
                """INSERT INTO timesheet (employee_id, year, month, day, hours)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(employee_id, year, month, day) DO UPDATE SET
                       hours = excluded.hours""",
                ((employee_id, year, month, day, hours) for day, hours in validated),
            )

    def fill_standard_timesheet(
        self, employee_id: int, year: int, month: int, hours_per_day: int = 8
    ) -> tuple[int, ...]:
        if hours_per_day not in range(25):
            raise ValueError("Work hours must be between 0 and 24.")
        schedule = standard_weekday_hours(year, month, hours_per_day)
        self.save_work_hours_bulk(
            employee_id,
            year,
            month,
            {day: count for day, count in enumerate(schedule, 1)},
        )
        return schedule

    def clear_timesheet(self, employee_id: int, year: int, month: int) -> tuple[int, ...]:
        days = calendar.monthrange(year, month)[1]
        self.save_work_hours_bulk(
            employee_id,
            year,
            month,
            {day: 0 for day in range(1, days + 1)},
        )
        return (0,) * days

    def months(self, employee_id: int, year: int) -> dict[int, MonthRecord]:
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """SELECT p.month, p.gross, p.bonus, p.deductions, t.day, t.hours
                   FROM payroll AS p
                   LEFT JOIN timesheet AS t USING (employee_id, year, month)
                   WHERE p.employee_id = ? AND p.year = ?
                   ORDER BY p.month, t.day""",
                (employee_id, year),
            ).fetchall()
        payroll = {}
        daily = {}
        for month, gross, bonus, deductions, day, hours in rows:
            if month not in payroll:
                payroll[month] = gross, bonus, deductions
                daily[month] = [0] * calendar.monthrange(year, month)[1]
            if day is not None and day <= len(daily[month]):
                daily[month][day - 1] = hours
        return {
            month: MonthRecord(*pay, tuple(daily[month]))
            for month, pay in payroll.items()
        }

    def available_years(self) -> list[int]:
        with closing(self.connect()) as connection:
            rows = connection.execute(
                "SELECT DISTINCT year FROM payroll ORDER BY year"
            ).fetchall()
        years = {REPORT_YEAR} | {row[0] for row in rows}
        return sorted(years)

    def all_records(
        self, year: int | None = None
    ) -> list[tuple[Employee, int, int, MonthRecord]]:
        employees = {emp.id: emp for emp in self.employees()}
        years = [year] if year is not None else self.available_years()
        result: list[tuple[Employee, int, int, MonthRecord]] = []
        for yr in years:
            for emp in employees.values():
                for month, record in sorted(self.months(emp.id, yr).items()):
                    result.append((emp, yr, month, record))
        return result

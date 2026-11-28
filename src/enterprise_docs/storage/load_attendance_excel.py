"""Load the synthetic attendance workbook into a constrained SQLite schema."""

from __future__ import annotations

import argparse
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from openpyxl import load_workbook


SCHEMA_PATH = Path(__file__).with_name("schema.sql")

SHEETS: dict[str, tuple[str, ...]] = {
    "Employees": (
        "employee_id",
        "employee_name",
        "department",
        "location",
        "email",
        "join_date",
        "manager_name",
        "is_active",
        "annual_leave_entitlement_days",
    ),
    "Attendance": (
        "attendance_id",
        "employee_id",
        "work_date",
        "day_name",
        "attendance_status",
        "check_in_time",
        "check_out_time",
        "scheduled_hours",
        "worked_hours",
        "leave_hours",
        "leave_type",
        "leave_request_id",
        "approval_status",
        "notes",
    ),
    "Leave Requests": (
        "leave_request_id",
        "employee_id",
        "leave_type",
        "start_date",
        "end_date",
        "leave_days",
        "leave_hours",
        "approval_status",
        "requested_on",
        "reason",
    ),
}


def normalize_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, bool):
        return int(value)
    if value == "":
        return None
    return value


def read_sheet_rows(workbook_path: Path, sheet_name: str) -> list[tuple[Any, ...]]:
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    if sheet_name not in workbook.sheetnames:
        raise ValueError(f"Required worksheet is missing: {sheet_name}")

    rows = workbook[sheet_name].iter_rows(values_only=True)
    actual_headers = tuple(next(rows))
    expected_headers = SHEETS[sheet_name]
    if actual_headers != expected_headers:
        raise ValueError(
            f"Unexpected columns in {sheet_name}: expected {expected_headers}, got {actual_headers}"
        )
    return [tuple(normalize_value(value) for value in row) for row in rows]


def insert_rows(
    connection: sqlite3.Connection,
    table: str,
    columns: Iterable[str],
    rows: list[tuple[Any, ...]],
) -> None:
    column_list = tuple(columns)
    placeholders = ", ".join("?" for _ in column_list)
    names = ", ".join(column_list)
    connection.executemany(
        f"INSERT INTO {table} ({names}) VALUES ({placeholders})",  # noqa: S608 - fixed table names
        rows,
    )


def load_workbook_into_sqlite(workbook_path: Path, database_path: Path) -> dict[str, int]:
    if not workbook_path.is_file():
        raise FileNotFoundError(workbook_path)

    data = {sheet: read_sheet_rows(workbook_path, sheet) for sheet in SHEETS}
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        connection.execute("BEGIN")
        try:
            connection.execute("DELETE FROM attendance")
            connection.execute("DELETE FROM leave_requests")
            connection.execute("DELETE FROM employees")
            insert_rows(connection, "employees", SHEETS["Employees"], data["Employees"])
            insert_rows(
                connection,
                "leave_requests",
                SHEETS["Leave Requests"],
                data["Leave Requests"],
            )
            insert_rows(connection, "attendance", SHEETS["Attendance"], data["Attendance"])
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise ValueError(f"Foreign-key violations after load: {violations}")
        except Exception:
            connection.rollback()
            raise
        else:
            connection.commit()

    return {
        "employees": len(data["Employees"]),
        "attendance": len(data["Attendance"]),
        "leave_requests": len(data["Leave Requests"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    counts = load_workbook_into_sqlite(args.workbook, args.database)
    print(", ".join(f"{table}={count}" for table, count in counts.items()))


if __name__ == "__main__":
    main()

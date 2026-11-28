PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS employees (
    employee_id TEXT PRIMARY KEY,
    employee_name TEXT NOT NULL,
    department TEXT NOT NULL,
    location TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    join_date TEXT NOT NULL CHECK (join_date = date(join_date)),
    manager_name TEXT NOT NULL,
    is_active INTEGER NOT NULL CHECK (is_active IN (0, 1)),
    annual_leave_entitlement_days INTEGER NOT NULL CHECK (annual_leave_entitlement_days >= 0)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    leave_request_id TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL,
    leave_type TEXT NOT NULL CHECK (leave_type IN ('Annual Leave', 'Sick Leave', 'Casual Leave')),
    start_date TEXT NOT NULL CHECK (start_date = date(start_date)),
    end_date TEXT NOT NULL CHECK (end_date = date(end_date)),
    leave_days REAL NOT NULL CHECK (leave_days >= 0),
    leave_hours REAL NOT NULL CHECK (leave_hours >= 0),
    approval_status TEXT NOT NULL CHECK (approval_status IN ('Pending', 'Approved', 'Rejected', 'Cancelled')),
    requested_on TEXT NOT NULL CHECK (requested_on = date(requested_on)),
    reason TEXT,
    FOREIGN KEY (employee_id) REFERENCES employees(employee_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CHECK (end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS attendance (
    attendance_id TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL,
    work_date TEXT NOT NULL CHECK (work_date = date(work_date)),
    day_name TEXT NOT NULL,
    attendance_status TEXT NOT NULL CHECK (
        attendance_status IN ('Present', 'Work From Home', 'Leave', 'Half Day', 'Absent')
    ),
    check_in_time TEXT,
    check_out_time TEXT,
    scheduled_hours REAL NOT NULL CHECK (scheduled_hours >= 0),
    worked_hours REAL NOT NULL CHECK (worked_hours >= 0),
    leave_hours REAL NOT NULL CHECK (leave_hours >= 0),
    leave_type TEXT CHECK (
        leave_type IS NULL OR leave_type IN ('Annual Leave', 'Sick Leave', 'Casual Leave')
    ),
    leave_request_id TEXT,
    approval_status TEXT CHECK (
        approval_status IS NULL OR approval_status IN ('Pending', 'Approved', 'Rejected', 'Cancelled')
    ),
    notes TEXT,
    FOREIGN KEY (employee_id) REFERENCES employees(employee_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (leave_request_id) REFERENCES leave_requests(leave_request_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (employee_id, work_date),
    CHECK (worked_hours + leave_hours <= scheduled_hours),
    CHECK (
        (attendance_status IN ('Leave', 'Half Day') AND leave_request_id IS NOT NULL)
        OR (attendance_status NOT IN ('Leave', 'Half Day'))
    )
);

CREATE INDEX IF NOT EXISTS idx_attendance_employee_date
    ON attendance(employee_id, work_date);

CREATE INDEX IF NOT EXISTS idx_attendance_status_date
    ON attendance(attendance_status, work_date);

CREATE INDEX IF NOT EXISTS idx_leave_requests_employee_dates
    ON leave_requests(employee_id, start_date, end_date);

CREATE INDEX IF NOT EXISTS idx_leave_requests_type_status
    ON leave_requests(leave_type, approval_status);

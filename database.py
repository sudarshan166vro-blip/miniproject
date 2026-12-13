import json
import os
import sqlite3
from contextlib import contextmanager

from werkzeug.security import generate_password_hash

DATABASE = os.environ.get(
    "DATABASE_PATH",
    os.path.join(os.path.dirname(__file__), "classroom_scheduler.db"),
)
os.makedirs(os.path.dirname(os.path.abspath(DATABASE)), exist_ok=True)
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
SLOT_LABELS = ["09:00 - 10:00", "10:00 - 11:00", "11:15 - 12:15",
               "12:15 - 13:15", "14:00 - 15:00", "15:00 - 16:00"]


@contextmanager
def get_connection():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
    finally:
        db.close()


def init_db():
    with get_connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL, name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS faculty (
                id INTEGER PRIMARY KEY, faculty_code TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL, department TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS faculty_availability (
                id INTEGER PRIMARY KEY, faculty_id INTEGER NOT NULL REFERENCES faculty(id) ON DELETE CASCADE,
                day TEXT NOT NULL, slot_index INTEGER NOT NULL,
                UNIQUE(faculty_id, day, slot_index)
            );
            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                faculty_id INTEGER NOT NULL REFERENCES faculty(id) ON DELETE RESTRICT,
                department TEXT NOT NULL, semester INTEGER NOT NULL, weekly_lectures INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS classrooms (
                id INTEGER PRIMARY KEY, room_number TEXT UNIQUE NOT NULL, capacity INTEGER NOT NULL,
                facilities TEXT NOT NULL DEFAULT '[]', available INTEGER NOT NULL DEFAULT 1,
                lights_on INTEGER NOT NULL DEFAULT 0, board_on INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS student_groups (
                id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, department TEXT NOT NULL,
                semester INTEGER NOT NULL, section TEXT NOT NULL, student_count INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS timetable (
                id INTEGER PRIMARY KEY, day TEXT NOT NULL, slot_index INTEGER NOT NULL,
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                faculty_id INTEGER NOT NULL REFERENCES faculty(id) ON DELETE RESTRICT,
                classroom_id INTEGER NOT NULL REFERENCES classrooms(id) ON DELETE RESTRICT,
                group_id INTEGER NOT NULL REFERENCES student_groups(id) ON DELETE CASCADE,
                UNIQUE(day, slot_index, faculty_id), UNIQUE(day, slot_index, classroom_id),
                UNIQUE(day, slot_index, group_id)
            );
            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY, activity TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        _ensure_column(db, "classrooms", "building", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(db, "classrooms", "floor", "TEXT NOT NULL DEFAULT ''")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS faculty_preferences (
                id INTEGER PRIMARY KEY,
                faculty_id INTEGER NOT NULL REFERENCES faculty(id) ON DELETE CASCADE,
                day TEXT NOT NULL,
                slot_index INTEGER NOT NULL,
                UNIQUE(faculty_id, day, slot_index)
            );
            CREATE TABLE IF NOT EXISTS classroom_bookings (
                id INTEGER PRIMARY KEY,
                classroom_id INTEGER NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
                day TEXT NOT NULL,
                slot_index INTEGER NOT NULL,
                purpose TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(classroom_id, day, slot_index)
            );
            """
        )
        if db.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0:
            username = os.environ.get("ADMIN_USERNAME", "admin")
            password = os.environ.get("ADMIN_PASSWORD", "admin123")
            db.execute(
                "INSERT INTO admins(username,password_hash,name) VALUES(?,?,?)",
                (username, generate_password_hash(password), "College Administrator"),
            )
        if db.execute("SELECT COUNT(*) FROM faculty").fetchone()[0] == 0:
            _seed_data(db)
        db.commit()


def _ensure_column(db, table, column, definition):
    existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _seed_data(db):
    faculty = [
        ("FAC-101", "Ms. Thanu Deepu George", "AIM", DAYS),
        ("FAC-102", "Ms. Sushma", "AIM", DAYS),
        ("FAC-103", "Ms. Maninder Kaur", "AIM", DAYS),
        ("FAC-104", "Ms. Ramyashree P M", "AIM", DAYS),
        ("FAC-201", "Dr. Sanjeev P Kaulgud", "AIM", DAYS),
        ("FAC-202", "Mr. Ramesh Prasad R", "AIM", DAYS),
        ("FAC-203", "Ms. Sivasankari S S", "AIM", DAYS),
        ("FAC-204", "Dr. Umamaheshwaran", "AIM", DAYS),
    ]
    faculty_ids = {}
    for code, name, department, days in faculty:
        cursor = db.execute(
            "INSERT INTO faculty(faculty_code,name,department) VALUES(?,?,?)",
            (code, name, department),
        )
        faculty_ids[name] = cursor.lastrowid
        for day in days:
            for slot in range(len(SLOT_LABELS)):
                db.execute(
                    "INSERT INTO faculty_availability(faculty_id,day,slot_index) VALUES(?,?,?)",
                    (cursor.lastrowid, day, slot),
                )
    rooms = [
        ("A-101", 60, ["Projector", "Smart Board", "AC"]),
        ("A-102", 45, ["Projector", "AC"]),
        ("B-201", 50, ["Smart Board", "AC"]),
        ("B-202", 35, ["Projector"]),
        ("C-301", 70, ["Projector", "Smart Board", "AC"]),
    ]
    for room, capacity, facilities in rooms:
        db.execute(
            "INSERT INTO classrooms(room_number,capacity,facilities) VALUES(?,?,?)",
            (room, capacity, json.dumps(facilities)),
        )
    groups = [
        ("AIM-S5-B1", "AIM", 5, "B1", 48),
        ("AIM-S5-B2", "AIM", 5, "B2", 42),
    ]
    for name, department, semester, section, size in groups:
        db.execute(
            """INSERT INTO student_groups(name,department,semester,section,student_count)
               VALUES(?,?,?,?,?)""",
            (name, department, semester, section, size),
        )
    subjects = [
        ("24AIM51", "Operating System", "Ms. Thanu Deepu George", "AIM", 5, 3),
        ("24CSK52", "Design and Analysis of Algorithms", "Ms. Sushma", "AIM", 5, 3),
        ("24CSLK52", "Design and Analysis of Algorithms Lab", "Ms. Sushma", "AIM", 5, 2),
        ("24AIM53", "Deep Learning", "Dr. Sanjeev P Kaulgud", "AIM", 5, 2),
        ("24AIL53", "Deep Learning Lab", "Dr. Sanjeev P Kaulgud", "AIM", 5, 3),
        ("24AIM54", "MLOps", "Ms. Ramyashree P M", "AIM", 5, 2),
    ]
    for code, name, faculty_name, department, semester, lectures in subjects:
        db.execute(
            """INSERT INTO subjects(code,name,faculty_id,department,semester,weekly_lectures)
               VALUES(?,?,?,?,?,?)""",
            (code, name, faculty_ids[faculty_name], department, semester, lectures),
        )
    db.execute("INSERT INTO activity_log(activity) VALUES(?)", ("Demo workspace initialized",))


def _required(data, key, label):
    value = str(data.get(key, "")).strip()
    if not value:
        raise ValueError(f"{label} is required.")
    return value


def _integer(data, key, label, minimum=1):
    try:
        value = int(data.get(key, ""))
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number.")
    if value < minimum:
        raise ValueError(f"{label} must be at least {minimum}.")
    return value


def _parse_periods(values, label):
    periods = set()
    for value in values:
        parts = value.split(":")
        day = parts[0]
        if day not in DAYS:
            raise ValueError(f"{label} contains an invalid day.")
        if len(parts) == 1:
            periods.update((day, slot) for slot in range(len(SLOT_LABELS)))
            continue
        if len(parts) != 2:
            raise ValueError(f"{label} contains an invalid period.")
        try:
            slot_index = int(parts[1])
        except ValueError as exc:
            raise ValueError(f"{label} contains an invalid period.") from exc
        if slot_index < 0 or slot_index >= len(SLOT_LABELS):
            raise ValueError(f"{label} contains an invalid period.")
        periods.add((day, slot_index))
    return periods


def _save_availability(db, faculty_id, periods):
    db.execute("DELETE FROM faculty_availability WHERE faculty_id=?", (faculty_id,))
    for day, slot_index in _parse_periods(periods, "Availability"):
        db.execute(
            "INSERT INTO faculty_availability(faculty_id,day,slot_index) VALUES(?,?,?)",
            (faculty_id, day, slot_index),
        )


def _save_preferences(db, faculty_id, periods):
    db.execute("DELETE FROM faculty_preferences WHERE faculty_id=?", (faculty_id,))
    for day, slot_index in _parse_periods(periods, "Preferred periods"):
        db.execute(
            "INSERT INTO faculty_preferences(faculty_id,day,slot_index) VALUES(?,?,?)",
            (faculty_id, day, slot_index),
        )


def add_faculty(data):
    try:
        with get_connection() as db:
            cursor = db.execute(
                "INSERT INTO faculty(faculty_code,name,department) VALUES(?,?,?)",
                (_required(data, "faculty_code", "Faculty ID"),
                 _required(data, "name", "Name"), _required(data, "department", "Department")),
            )
            _save_availability(
                db, cursor.lastrowid, data.get("availability", data.get("availability_slots", []))
            )
            _save_preferences(db, cursor.lastrowid, data.get("preferred_periods", []))
            db.execute("INSERT INTO activity_log(activity) VALUES(?)", ("Faculty member added",))
            db.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("That faculty ID is already in use.") from exc


def update_faculty(faculty_id, data):
    try:
        with get_connection() as db:
            cursor = db.execute(
                "UPDATE faculty SET faculty_code=?,name=?,department=? WHERE id=?",
                (_required(data, "faculty_code", "Faculty ID"), _required(data, "name", "Name"),
                 _required(data, "department", "Department"), faculty_id),
            )
            if not cursor.rowcount:
                raise ValueError("Faculty member not found.")
            _save_availability(
                db, faculty_id, data.get("availability", data.get("availability_slots", []))
            )
            _save_preferences(db, faculty_id, data.get("preferred_periods", []))
            db.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("That faculty ID is already in use.") from exc


def add_subject(data):
    _subject_write(data)


def update_subject(subject_id, data):
    _subject_write(data, subject_id)


def _subject_write(data, subject_id=None):
    try:
        values = (
            _required(data, "code", "Subject code"), _required(data, "name", "Subject name"),
            _integer(data, "faculty_id", "Assigned faculty"), _required(data, "department", "Department"),
            _integer(data, "semester", "Semester"),
            _integer(data, "weekly_lectures", "Weekly lectures"),
        )
        with get_connection() as db:
            if subject_id:
                cursor = db.execute(
                    """UPDATE subjects SET code=?,name=?,faculty_id=?,department=?,semester=?,
                       weekly_lectures=? WHERE id=?""", values + (subject_id,),
                )
                if not cursor.rowcount:
                    raise ValueError("Subject not found.")
            else:
                db.execute(
                    """INSERT INTO subjects(code,name,faculty_id,department,semester,weekly_lectures)
                       VALUES(?,?,?,?,?,?)""", values,
                )
            db.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("Subject code must be unique, and the selected faculty must exist.") from exc


def add_room(data):
    _room_write(data)


def update_room(room_id, data):
    _room_write(data, room_id)


def _room_write(data, room_id=None):
    facilities = [item for item in data.getlist("facilities") if item in ("Projector", "Smart Board", "AC")] \
        if hasattr(data, "getlist") else []
    available = 1 if data.get("available") else 0
    values = (
        _required(data, "room_number", "Room number"),
        _integer(data, "capacity", "Room capacity"),
        json.dumps(facilities),
        available,
        str(data.get("building", "")).strip(),
        str(data.get("floor", "")).strip(),
    )
    try:
        with get_connection() as db:
            if room_id:
                cursor = db.execute(
                    """UPDATE classrooms SET room_number=?,capacity=?,facilities=?,available=?,
                       building=?,floor=?
                       WHERE id=?""", values + (room_id,),
                )
                if not cursor.rowcount:
                    raise ValueError("Classroom not found.")
            else:
                db.execute(
                    """INSERT INTO classrooms(room_number,capacity,facilities,available,building,floor)
                       VALUES(?,?,?,?,?,?)""", values,
                )
            db.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("That room number is already in use.") from exc


def add_group(data):
    _group_write(data)


def update_group(group_id, data):
    _group_write(data, group_id)


def _group_write(data, group_id=None):
    values = (
        _required(data, "name", "Group name"), _required(data, "department", "Department"),
        _integer(data, "semester", "Semester"),
        _required(data, "section", "Section"), _integer(data, "student_count", "Student count"),
    )
    try:
        with get_connection() as db:
            if group_id:
                cursor = db.execute(
                    """UPDATE student_groups SET name=?,department=?,semester=?,section=?,
                       student_count=? WHERE id=?""", values + (group_id,),
                )
                if not cursor.rowcount:
                    raise ValueError("Student group not found.")
            else:
                db.execute(
                    """INSERT INTO student_groups(name,department,semester,section,student_count)
                       VALUES(?,?,?,?,?)""", values,
                )
            db.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("That group name is already in use.") from exc


def delete_record(table, record_id):
    if table not in ("faculty", "subjects", "classrooms", "student_groups"):
        raise ValueError("Invalid record type.")
    try:
        with get_connection() as db:
            cursor = db.execute(f"DELETE FROM {table} WHERE id=?", (record_id,))
            if not cursor.rowcount:
                raise ValueError("Record not found.")
            db.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("This record is used by existing subjects or timetable entries. Remove those first.") from exc


def add_classroom_booking(classroom_id, data):
    day = _required(data, "day", "Day")
    if day not in DAYS:
        raise ValueError("Select a valid weekday.")
    slot_index = _integer(data, "slot_index", "Time period", minimum=0)
    if slot_index >= len(SLOT_LABELS):
        raise ValueError("Select a valid time period.")
    purpose = _required(data, "purpose", "Booking purpose")
    if len(purpose) > 120:
        raise ValueError("Booking purpose must be 120 characters or fewer.")
    try:
        with get_connection() as db:
            room = db.execute(
                "SELECT available FROM classrooms WHERE id=?", (classroom_id,)
            ).fetchone()
            if not room:
                raise ValueError("Classroom not found.")
            if not room["available"]:
                raise ValueError("This classroom is marked unavailable.")
            scheduled = db.execute(
                """SELECT 1 FROM timetable
                   WHERE classroom_id=? AND day=? AND slot_index=?""",
                (classroom_id, day, slot_index),
            ).fetchone()
            if scheduled:
                raise ValueError("This classroom already has a scheduled class in that period.")
            db.execute(
                """INSERT INTO classroom_bookings(classroom_id,day,slot_index,purpose)
                   VALUES(?,?,?,?)""",
                (classroom_id, day, slot_index, purpose),
            )
            db.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("This classroom is already booked for that period.") from exc


def delete_classroom_booking(booking_id):
    with get_connection() as db:
        cursor = db.execute("DELETE FROM classroom_bookings WHERE id=?", (booking_id,))
        if not cursor.rowcount:
            raise ValueError("Booking not found.")
        db.commit()


def _rows(sql):
    with get_connection() as db:
        return db.execute(sql).fetchall()


def get_faculty():
    rows = _rows(
        """SELECT f.*,
                  (SELECT COUNT(*) FROM subjects s WHERE s.faculty_id=f.id) AS subject_count,
                  (SELECT GROUP_CONCAT(s.name, ', ') FROM subjects s WHERE s.faculty_id=f.id) AS subjects,
                  (SELECT COUNT(*) FROM timetable t WHERE t.faculty_id=f.id) AS weekly_workload,
                  GROUP_CONCAT(DISTINCT a.day) AS availability_days
           FROM faculty f LEFT JOIN faculty_availability a ON a.faculty_id=f.id
           GROUP BY f.id ORDER BY f.name"""
    )
    faculty = []
    for row in rows:
        item = dict(row)
        saved_days = set((item["availability_days"] or "").split(","))
        item["availability_days"] = ", ".join(day for day in DAYS if day in saved_days)
        faculty.append(item)
    return faculty


def get_subjects():
    return _rows(
        """SELECT s.*, f.name AS faculty_name FROM subjects s JOIN faculty f ON f.id=s.faculty_id
           ORDER BY s.code"""
    )


def get_rooms():
    rows = _rows("SELECT * FROM classrooms ORDER BY room_number")
    result = []
    for row in rows:
        item = dict(row)
        item["facilities_list"] = json.loads(item["facilities"])
        result.append(item)
    return result


def get_classroom_bookings():
    return _rows(
        """SELECT b.*, c.room_number FROM classroom_bookings b
           JOIN classrooms c ON c.id=b.classroom_id
           ORDER BY b.day, b.slot_index, c.room_number"""
    )


def get_groups():
    return _rows("SELECT * FROM student_groups ORDER BY department, semester, name")

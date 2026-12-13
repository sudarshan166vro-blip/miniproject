import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import (
    DAYS,
    SLOT_LABELS,
    add_classroom_booking,
    add_faculty,
    add_group,
    add_room,
    add_subject,
    delete_record,
    delete_classroom_booking,
    get_classroom_bookings,
    get_connection,
    get_faculty,
    get_groups,
    get_rooms,
    get_subjects,
    init_db,
    update_faculty,
    update_group,
    update_room,
    update_subject,
)
from scheduler import generate_schedule, SchedulingError

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "classroom-demo-change-this-key")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def dashboard_data():
    today = DAYS[datetime.now().weekday()] if datetime.now().weekday() < 5 else ""
    with get_connection() as db:
        counts = {
            "classrooms": db.execute("SELECT COUNT(*) FROM classrooms").fetchone()[0],
            "faculty": db.execute("SELECT COUNT(*) FROM faculty").fetchone()[0],
            "subjects": db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
            "groups": db.execute("SELECT COUNT(*) FROM student_groups").fetchone()[0],
            "students": db.execute(
                "SELECT COALESCE(SUM(student_count), 0) FROM student_groups"
            ).fetchone()[0],
            "scheduled_today": db.execute(
                "SELECT COUNT(*) FROM timetable WHERE day = ?",
                (today,),
            ).fetchone()[0],
            "available_rooms": db.execute(
                "SELECT COUNT(*) FROM classrooms WHERE available = 1"
            ).fetchone()[0],
        }
        recent = db.execute(
            """SELECT activity, created_at FROM activity_log
               WHERE activity != 'Demo workspace initialized'
               ORDER BY id DESC LIMIT 5"""
        ).fetchall()
    return counts, recent


@app.route("/")
def index():
    return redirect(url_for("dashboard") if session.get("admin_id") else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with get_connection() as db:
            admin = db.execute("SELECT * FROM admins WHERE username = ?", (username,)).fetchone()
        if admin and check_password_hash(admin["password_hash"], password):
            session["admin_id"] = admin["id"]
            session["admin_name"] = admin["name"]
            flash("Welcome back. You are signed in.", "success")
            return redirect(url_for("dashboard"))
        flash("That username or password was not recognized.", "error")
    with get_connection() as db:
        demo_admin = db.execute(
            "SELECT password_hash FROM admins WHERE username='admin'"
        ).fetchone()
    show_demo_credentials = bool(
        demo_admin and check_password_hash(demo_admin["password_hash"], "admin123")
    )
    return render_template("login.html", show_demo_credentials=show_demo_credentials)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/student")
def student_view():
    groups = get_groups()
    requested_group_id = request.args.get("group", type=int)
    selected_group = next(
        (group for group in groups if group["id"] == requested_group_id), None
    )
    grid = {(day, slot): [] for day in DAYS for slot in range(len(SLOT_LABELS))}
    class_count = 0
    latest_update = None
    if selected_group:
        with get_connection() as db:
            classes = db.execute(
                """SELECT t.*, s.name AS subject_name, s.code AS subject_code,
                          f.name AS faculty_name, c.room_number
                   FROM timetable t JOIN subjects s ON s.id=t.subject_id
                   JOIN faculty f ON f.id=t.faculty_id
                   JOIN classrooms c ON c.id=t.classroom_id
                   WHERE t.group_id=? ORDER BY t.slot_index, t.day""",
                (selected_group["id"],),
            ).fetchall()
            latest_update = db.execute(
                """SELECT created_at FROM activity_log
                   WHERE activity LIKE 'Generated timetable%'
                   ORDER BY id DESC LIMIT 1"""
            ).fetchone()
        for item in classes:
            grid[(item["day"], item["slot_index"])].append(item)
        class_count = len(classes)
    return render_template(
        "student.html", groups=groups, selected_group=selected_group,
        group_not_found=requested_group_id is not None and selected_group is None,
        days=DAYS, slots=SLOT_LABELS, grid=grid, class_count=class_count,
        latest_update=latest_update,
    )


@app.route("/dashboard")
@login_required
def dashboard():
    stats, recent = dashboard_data()
    with get_connection() as db:
        today_classes = db.execute(
            """SELECT t.*, s.name AS subject_name, f.name AS faculty_name,
                      c.room_number, g.name AS group_name
               FROM timetable t JOIN subjects s ON s.id=t.subject_id
               JOIN faculty f ON f.id=t.faculty_id JOIN classrooms c ON c.id=t.classroom_id
               JOIN student_groups g ON g.id=t.group_id
               WHERE t.day=? ORDER BY t.slot_index""",
            (DAYS[datetime.now().weekday()] if datetime.now().weekday() < 5 else "",),
        ).fetchall()
    return render_template(
        "dashboard.html", stats=stats, recent=recent, today_classes=today_classes,
        slots=SLOT_LABELS,
    )


def _form_faculty():
    return {
        "faculty_code": request.form.get("faculty_code", "").strip(),
        "name": request.form.get("name", "").strip(),
        "department": request.form.get("department", "").strip(),
        "availability": request.form.getlist("availability"),
        "preferred_periods": request.form.getlist("preferred_periods"),
    }


@app.route("/faculty", methods=["GET", "POST"])
@login_required
def faculty():
    if request.method == "POST":
        try:
            add_faculty(_form_faculty())
            flash("Faculty member added.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("faculty"))
    return render_template(
        "faculty.html", faculty=get_faculty(), days=DAYS, slots=SLOT_LABELS
    )


@app.route("/faculty/<int:faculty_id>/edit", methods=["GET", "POST"])
@login_required
def faculty_edit(faculty_id):
    if request.method == "POST":
        try:
            update_faculty(faculty_id, _form_faculty())
            flash("Faculty details updated.", "success")
            return redirect(url_for("faculty"))
        except ValueError as exc:
            flash(str(exc), "error")
    with get_connection() as db:
        member = db.execute("SELECT * FROM faculty WHERE id=?", (faculty_id,)).fetchone()
        availability = db.execute(
            "SELECT day, slot_index FROM faculty_availability WHERE faculty_id=?",
            (faculty_id,),
        ).fetchall()
        preferences = db.execute(
            "SELECT day, slot_index FROM faculty_preferences WHERE faculty_id=?",
            (faculty_id,),
        ).fetchall()
    if not member:
        flash("Faculty member not found.", "error")
        return redirect(url_for("faculty"))
    selected_availability = [
        f"{row['day']}:{row['slot_index']}" for row in availability
    ]
    selected_preferences = [
        f"{row['day']}:{row['slot_index']}" for row in preferences
    ]
    return render_template(
        "faculty.html", faculty=get_faculty(), days=DAYS, slots=SLOT_LABELS,
        editing=member, selected_availability=selected_availability,
        selected_preferences=selected_preferences,
    )


@app.route("/faculty/<int:faculty_id>/delete", methods=["POST"])
@login_required
def faculty_delete(faculty_id):
    try:
        delete_record("faculty", faculty_id)
        flash("Faculty member deleted.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("faculty"))


@app.route("/faculty/<int:faculty_id>/timetable")
@login_required
def faculty_timetable(faculty_id):
    with get_connection() as db:
        person = db.execute("SELECT * FROM faculty WHERE id=?", (faculty_id,)).fetchone()
        if not person:
            flash("Faculty member not found.", "error")
            return redirect(url_for("faculty"))
        classes = db.execute(
            """SELECT t.day, t.slot_index, s.code AS subject_code, s.name AS subject_name,
                      c.room_number, g.name AS group_name
               FROM timetable t JOIN subjects s ON s.id=t.subject_id
               JOIN classrooms c ON c.id=t.classroom_id
               JOIN student_groups g ON g.id=t.group_id
               WHERE t.faculty_id=? ORDER BY t.day, t.slot_index""",
            (faculty_id,),
        ).fetchall()
    return render_template(
        "faculty_timetable.html", person=person, classes=classes,
        days=DAYS, slots=SLOT_LABELS,
    )


@app.route("/subjects", methods=["GET", "POST"])
@login_required
def subjects():
    if request.method == "POST":
        try:
            add_subject(request.form)
            flash("Subject added.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("subjects"))
    return render_template("subjects.html", subjects=get_subjects(), faculty=get_faculty())


@app.route("/subjects/<int:subject_id>/edit", methods=["GET", "POST"])
@login_required
def subject_edit(subject_id):
    if request.method == "POST":
        try:
            update_subject(subject_id, request.form)
            flash("Subject updated.", "success")
            return redirect(url_for("subjects"))
        except ValueError as exc:
            flash(str(exc), "error")
    with get_connection() as db:
        editing = db.execute("SELECT * FROM subjects WHERE id=?", (subject_id,)).fetchone()
    if not editing:
        flash("Subject not found.", "error")
        return redirect(url_for("subjects"))
    return render_template("subjects.html", subjects=get_subjects(), faculty=get_faculty(), editing=editing)


@app.route("/subjects/<int:subject_id>/delete", methods=["POST"])
@login_required
def subject_delete(subject_id):
    try:
        delete_record("subjects", subject_id)
        flash("Subject deleted.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("subjects"))


@app.route("/classrooms", methods=["GET", "POST"])
@login_required
def classrooms():
    if request.method == "POST":
        try:
            add_room(request.form)
            flash("Classroom added.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("classrooms"))
    rooms = get_classroom_records()
    readings = _monitoring_readings(rooms)
    occupancy = {item["room"]["id"]: item["occupancy"] for item in readings}
    return render_template(
        "classrooms.html", classrooms=rooms, simulated_occupancy=occupancy,
        days=DAYS, slots=SLOT_LABELS,
    )


def get_classroom_records():
    rooms = get_rooms()
    with get_connection() as db:
        counts = db.execute(
            "SELECT classroom_id, COUNT(*) AS scheduled_count FROM timetable GROUP BY classroom_id"
        ).fetchall()
    bookings = get_classroom_bookings()
    scheduled = {row["classroom_id"]: row["scheduled_count"] for row in counts}
    bookings_by_room = {}
    for booking in bookings:
        bookings_by_room.setdefault(booking["classroom_id"], []).append(booking)
    for room in rooms:
        room["scheduled_count"] = scheduled.get(room["id"], 0)
        room["bookings"] = bookings_by_room.get(room["id"], [])
    return rooms


@app.route("/classrooms/<int:room_id>/edit", methods=["GET", "POST"])
@login_required
def room_edit(room_id):
    if request.method == "POST":
        try:
            update_room(room_id, request.form)
            flash("Classroom updated.", "success")
            return redirect(url_for("classrooms"))
        except ValueError as exc:
            flash(str(exc), "error")
    editing = next((room for room in get_rooms() if room["id"] == room_id), None)
    if not editing:
        flash("Classroom not found.", "error")
        return redirect(url_for("classrooms"))
    rooms = get_classroom_records()
    readings = _monitoring_readings(rooms)
    occupancy = {item["room"]["id"]: item["occupancy"] for item in readings}
    return render_template(
        "classrooms.html", classrooms=rooms, simulated_occupancy=occupancy,
        editing=editing, days=DAYS, slots=SLOT_LABELS,
    )


@app.route("/classrooms/<int:room_id>/delete", methods=["POST"])
@login_required
def room_delete(room_id):
    try:
        delete_record("classrooms", room_id)
        flash("Classroom deleted.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("classrooms"))


@app.route("/classrooms/<int:room_id>/bookings", methods=["POST"])
@login_required
def room_booking_add(room_id):
    try:
        add_classroom_booking(room_id, request.form)
        flash("Classroom booking added.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("classrooms"))


@app.route("/classroom-bookings/<int:booking_id>/delete", methods=["POST"])
@login_required
def room_booking_delete(booking_id):
    try:
        delete_classroom_booking(booking_id)
        flash("Classroom booking cancelled.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("classrooms"))


@app.route("/groups", methods=["GET", "POST"])
@login_required
def groups():
    if request.method == "POST":
        try:
            add_group(request.form)
            flash("Student group added.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
        return redirect(url_for("groups"))
    return render_template("groups.html", groups=get_groups())


@app.route("/groups/<int:group_id>/edit", methods=["GET", "POST"])
@login_required
def group_edit(group_id):
    if request.method == "POST":
        try:
            update_group(group_id, request.form)
            flash("Student group updated.", "success")
            return redirect(url_for("groups"))
        except ValueError as exc:
            flash(str(exc), "error")
    with get_connection() as db:
        editing = db.execute("SELECT * FROM student_groups WHERE id=?", (group_id,)).fetchone()
    if not editing:
        flash("Student group not found.", "error")
        return redirect(url_for("groups"))
    return render_template("groups.html", groups=get_groups(), editing=editing)


@app.route("/groups/<int:group_id>/delete", methods=["POST"])
@login_required
def group_delete(group_id):
    try:
        delete_record("student_groups", group_id)
        flash("Student group deleted.", "success")
    except ValueError as exc:
        flash(str(exc), "error")
    return redirect(url_for("groups"))


@app.route("/timetable", methods=["GET", "POST"])
@login_required
def timetable():
    if request.method == "POST":
        try:
            count = generate_schedule()
            flash(f"Timetable generated successfully with {count} classes.", "success")
        except SchedulingError as exc:
            flash(str(exc), "error")
        return redirect(url_for("timetable"))
    faculty_filter = request.args.get("faculty", "")
    room_filter = request.args.get("room", "")
    group_filter = request.args.get("group", "")
    with get_connection() as db:
        query = """SELECT t.*, s.name AS subject_name, s.code AS subject_code,
                          f.name AS faculty_name, c.room_number, g.name AS group_name
                   FROM timetable t JOIN subjects s ON s.id=t.subject_id
                   JOIN faculty f ON f.id=t.faculty_id JOIN classrooms c ON c.id=t.classroom_id
                   JOIN student_groups g ON g.id=t.group_id WHERE 1=1"""
        params = []
        if faculty_filter:
            query += " AND t.faculty_id=?"
            params.append(faculty_filter)
        if room_filter:
            query += " AND t.classroom_id=?"
            params.append(room_filter)
        if group_filter:
            query += " AND t.group_id=?"
            params.append(group_filter)
        query += " ORDER BY t.slot_index, t.day"
        classes = db.execute(query, params).fetchall()
        total_class_count = db.execute("SELECT COUNT(*) FROM timetable").fetchone()[0]
    grid = {(day, slot): [] for day in DAYS for slot in range(len(SLOT_LABELS))}
    for item in classes:
        grid[(item["day"], item["slot_index"])].append(item)
    return render_template(
        "timetable.html", days=DAYS, slots=SLOT_LABELS, grid=grid,
        faculty=get_faculty(), classrooms=get_rooms(), groups=get_groups(),
        selected={"faculty": faculty_filter, "room": room_filter, "group": group_filter},
        class_count=len(classes), total_class_count=total_class_count,
    )


@app.route("/generate-timetable", methods=["GET", "POST"])
@login_required
def generate_timetable():
    if request.method == "POST":
        try:
            count = generate_schedule()
            flash(f"Timetable generated successfully with {count} classes.", "success")
            return redirect(url_for("timetable"))
        except SchedulingError as exc:
            flash(str(exc), "error")
    with get_connection() as db:
        counts = {
            "faculty": db.execute("SELECT COUNT(*) FROM faculty").fetchone()[0],
            "subjects": db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
            "groups": db.execute("SELECT COUNT(*) FROM student_groups").fetchone()[0],
            "rooms": db.execute(
                "SELECT COUNT(*) FROM classrooms WHERE available=1"
            ).fetchone()[0],
            "classes": db.execute("SELECT COUNT(*) FROM timetable").fetchone()[0],
            "bookings": db.execute("SELECT COUNT(*) FROM classroom_bookings").fetchone()[0],
        }
    return render_template("generate_timetable.html", counts=counts)


@app.route("/smart-classroom", methods=["GET", "POST"])
@login_required
def smart_classroom():
    if request.method == "POST":
        room_id = request.form.get("room_id", type=int)
        feature = request.form.get("feature")
        if feature not in ("lights_on", "board_on"):
            flash("Unknown control.", "error")
        else:
            with get_connection() as db:
                room = db.execute("SELECT id FROM classrooms WHERE id=?", (room_id,)).fetchone()
                if room:
                    db.execute(f"UPDATE classrooms SET {feature}=1-{feature} WHERE id=?", (room_id,))
                    db.commit()
                    flash("Simulated classroom control updated.", "success")
                else:
                    flash("Classroom not found.", "error")
        return redirect(url_for("smart_classroom"))
    return render_template("smart_classroom.html", readings=_monitoring_readings(get_rooms()))


def _monitoring_readings(rooms):
    readings = []
    for index, room in enumerate(rooms):
        occupancy = min(room["capacity"], [18, 32, 7, 24][index % 4])
        readings.append({
            "room": room,
            "occupancy": occupancy,
            "status": "Occupied" if occupancy > 0 else "Vacant",
            "temperature": [22.8, 24.1, 21.6, 23.4][index % 4],
            "air_quality": [34, 48, 29, 42][index % 4],
            "access": "Secure",
        })
    return readings


@app.route("/reports")
@login_required
def reports():
    with get_connection() as db:
        room_rows = db.execute(
            """SELECT c.id, c.room_number, c.capacity, COUNT(t.id) AS lectures
               FROM classrooms c LEFT JOIN timetable t ON t.classroom_id=c.id
               GROUP BY c.id ORDER BY c.room_number"""
        ).fetchall()
        faculty_rows = db.execute(
            """SELECT f.id, f.name, f.department, COUNT(t.id) AS lectures
               FROM faculty f LEFT JOIN timetable t ON t.faculty_id=f.id
               GROUP BY f.id ORDER BY lectures DESC, f.name"""
        ).fetchall()
        lecture_count = db.execute("SELECT COUNT(*) FROM timetable").fetchone()[0]
        available_rooms = db.execute("SELECT COUNT(*) FROM classrooms WHERE available=1").fetchone()[0]
        booked_slots = db.execute(
            """SELECT COUNT(*) FROM classroom_bookings b
               JOIN classrooms c ON c.id=b.classroom_id WHERE c.available=1"""
        ).fetchone()[0]
        scheduled_slots = db.execute(
            """SELECT COUNT(*) FROM timetable t
               JOIN classrooms c ON c.id=t.classroom_id WHERE c.available=1"""
        ).fetchone()[0]
    available_slots = max(
        0, available_rooms * len(DAYS) * len(SLOT_LABELS) - booked_slots - scheduled_slots
    )
    max_lectures = max([row["lectures"] for row in room_rows] or [1]) or 1
    max_workload = max([row["lectures"] for row in faculty_rows] or [1]) or 1
    return render_template(
        "reports.html", rooms=room_rows, faculty=faculty_rows, lecture_count=lecture_count,
        available_rooms=available_rooms, max_lectures=max_lectures, max_workload=max_workload,
        available_slots=available_slots,
        weekly_slot_capacity=len(DAYS) * len(SLOT_LABELS),
    )


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    with get_connection() as db:
        admin = db.execute(
            "SELECT id, username, password_hash FROM admins WHERE id=?",
            (session["admin_id"],),
        ).fetchone()
    if not admin:
        session.clear()
        return redirect(url_for("login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not username:
            flash("Username is required.", "error")
        elif not check_password_hash(admin["password_hash"], current_password):
            flash("Current password is incorrect.", "error")
        elif new_password and len(new_password) < 8:
            flash("New password must be at least 8 characters.", "error")
        elif new_password and new_password != confirm_password:
            flash("New password and confirmation do not match.", "error")
        else:
            try:
                password_hash = (
                    generate_password_hash(new_password)
                    if new_password else admin["password_hash"]
                )
                with get_connection() as db:
                    db.execute(
                        "UPDATE admins SET username=?,password_hash=? WHERE id=?",
                        (username, password_hash, admin["id"]),
                    )
                    db.commit()
                flash("Account settings updated.", "success")
                return redirect(url_for("settings"))
            except sqlite3.IntegrityError:
                flash("That username is already in use.", "error")
        admin = dict(admin)
        admin["username"] = username or admin["username"]
    return render_template("settings.html", admin={"username": admin["username"]})


with app.app_context():
    init_db()
    with get_connection() as db:
        needs_initial_schedule = (
            db.execute("SELECT COUNT(*) FROM timetable").fetchone()[0] == 0
            and db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] > 0
            and db.execute("SELECT COUNT(*) FROM student_groups").fetchone()[0] > 0
        )
    if needs_initial_schedule:
        try:
            generate_schedule()
        except SchedulingError as exc:
            app.logger.warning("Initial timetable generation failed: %s", exc)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")

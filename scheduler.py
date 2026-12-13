from collections import Counter, defaultdict

from database import DAYS, SLOT_LABELS, get_connection


class SchedulingError(Exception):
    pass


def generate_schedule():
    with get_connection() as db:
        subjects = db.execute("SELECT * FROM subjects ORDER BY id").fetchall()
        groups = db.execute("SELECT * FROM student_groups ORDER BY id").fetchall()
        rooms = db.execute("SELECT * FROM classrooms WHERE available=1 ORDER BY capacity").fetchall()
        faculty_availability = db.execute(
            "SELECT faculty_id, day, slot_index FROM faculty_availability"
        ).fetchall()
        faculty_preferences = db.execute(
            "SELECT faculty_id, day, slot_index FROM faculty_preferences"
        ).fetchall()
        bookings = db.execute(
            "SELECT classroom_id, day, slot_index FROM classroom_bookings"
        ).fetchall()
    if not subjects or not groups or not rooms:
        raise SchedulingError("Add at least one subject, student group, and available classroom before generating.")
    available = defaultdict(set)
    for row in faculty_availability:
        available[row["faculty_id"]].add((row["day"], row["slot_index"]))
    preferences = defaultdict(set)
    for row in faculty_preferences:
        preferences[row["faculty_id"]].add((row["day"], row["slot_index"]))
    booked_rooms = {
        (row["day"], row["slot_index"], row["classroom_id"])
        for row in bookings
    }

    jobs = []
    for group in groups:
        matching = [subject for subject in subjects
                    if subject["department"].casefold() == group["department"].casefold()
                    and subject["semester"] == group["semester"]]
        for subject in matching:
            for lecture_number in range(subject["weekly_lectures"]):
                jobs.append({
                    "subject": subject, "group": group, "lecture_number": lecture_number,
                })
    if not jobs:
        raise SchedulingError(
            "No subjects match a student group's department and semester. "
            "Check those fields on Subjects and Student Groups."
        )

    slots = [(day, slot) for day in DAYS for slot in range(len(SLOT_LABELS))]
    candidates = {}
    for job_index, job in enumerate(jobs):
        subject, group = job["subject"], job["group"]
        faculty_id = subject["faculty_id"]
        faculty_slots = available[faculty_id]
        options = []
        for day, slot in slots:
            if (day, slot) not in faculty_slots:
                continue
            for room in rooms:
                if room["capacity"] >= group["student_count"] \
                        and (day, slot, room["id"]) not in booked_rooms:
                    options.append((day, slot, room["id"]))
        candidates[job_index] = options
        if not options:
            raise SchedulingError(
                f"No valid slot and room for {subject['code']} / {group['name']}. "
                "Check faculty availability and classroom capacity."
            )

    order = sorted(range(len(jobs)), key=lambda index: (
        len(candidates[index]), jobs[index]["subject"]["weekly_lectures"] * -1,
        jobs[index]["group"]["student_count"] * -1,
    ))
    assignments = {}
    faculty_used, room_used, group_used = set(), set(), set()
    subject_day_counts = Counter()
    faculty_day_slots = defaultdict(list)
    group_day_slots = defaultdict(list)
    faculty_loads = Counter()
    attempts = [0]
    max_attempts = 500000

    def score(job, day, slot):
        subject, group = job["subject"], job["group"]
        faculty_id = subject["faculty_id"]
        same_subject_day = subject_day_counts[(subject["id"], group["id"], day)]
        faculty_slots = faculty_day_slots[(faculty_id, day)]
        group_slots = group_day_slots[(group["id"], day)]
        consecutive = sum(abs(slot - occupied) == 1 for occupied in faculty_slots)
        group_gap = min((abs(slot - occupied) for occupied in group_slots), default=0)
        preferred_periods = preferences[faculty_id]
        preference_penalty = (
            0 if not preferred_periods or (day, slot) in preferred_periods else 4
        )
        return (
            same_subject_day * 12
            + consecutive * 5
            + group_gap * 0.15
            + faculty_loads[faculty_id] * 0.1
            + preference_penalty
            + slot * 0.001
        )

    def place(position):
        if position == len(order):
            return True
        if attempts[0] >= max_attempts:
            return False
        index = order[position]
        job = jobs[index]
        subject, group = job["subject"], job["group"]
        faculty_id, group_id = subject["faculty_id"], group["id"]
        options = sorted(candidates[index], key=lambda option: score(job, option[0], option[1]))
        for day, slot, room_id in options:
            attempts[0] += 1
            slot_key = (day, slot)
            if (slot_key, faculty_id) in faculty_used or (slot_key, room_id) in room_used \
                    or (slot_key, group_id) in group_used:
                continue
            subject_day_key = (subject["id"], group_id, day)
            if subject_day_counts[subject_day_key] >= 1:
                continue
            faculty_used.add((slot_key, faculty_id))
            room_used.add((slot_key, room_id))
            group_used.add((slot_key, group_id))
            subject_day_counts[subject_day_key] += 1
            faculty_day_slots[(faculty_id, day)].append(slot)
            group_day_slots[(group_id, day)].append(slot)
            faculty_loads[faculty_id] += 1
            assignments[index] = (day, slot, room_id)
            if place(position + 1):
                return True
            del assignments[index]
            faculty_day_slots[(faculty_id, day)].remove(slot)
            group_day_slots[(group_id, day)].remove(slot)
            faculty_loads[faculty_id] -= 1
            subject_day_counts[subject_day_key] -= 1
            faculty_used.remove((slot_key, faculty_id))
            room_used.remove((slot_key, room_id))
            group_used.remove((slot_key, group_id))
        return False

    if not place(0):
        raise SchedulingError(
            "No conflict-free weekly timetable was found. Try adding rooms or faculty, "
            "expanding faculty availability, reducing lecture counts, or checking group sizes."
        )

    with get_connection() as db:
        db.execute("DELETE FROM timetable")
        for index, (day, slot, room_id) in assignments.items():
            job = jobs[index]
            db.execute(
                """INSERT INTO timetable(day,slot_index,subject_id,faculty_id,classroom_id,group_id)
                   VALUES(?,?,?,?,?,?)""",
                (day, slot, job["subject"]["id"], job["subject"]["faculty_id"],
                 room_id, job["group"]["id"]),
            )
        db.execute("INSERT INTO activity_log(activity) VALUES(?)",
                   (f"Generated timetable with {len(assignments)} classes",))
        db.commit()
    return len(assignments)

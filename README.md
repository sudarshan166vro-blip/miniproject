# Smart Classroom & Timetable Scheduler

A beginner-friendly college management demo built with Flask, SQLite, HTML, CSS, and JavaScript. It includes admin login, editable college records, an automatic weekly scheduler, a timetable view, simulated classroom monitoring, and reports.

## Run on Windows

1. Install Python 3.9 or newer.
2. Open PowerShell in this project folder.
3. (Optional) Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

4. Install dependencies and start the app:

   ```powershell
   pip install -r requirements.txt
   python app.py
   ```

5. Visit <http://127.0.0.1:5000>.

Demo login: **admin** / **admin123**.

The SQLite database (`classroom_scheduler.db`) is created beside `app.py` with sample records on first run. Delete that file only if you want to reset the demo data. Set the `SECRET_KEY` environment variable before deployment; the built-in key is for local demonstration only.

The provided course list and faculty names are loaded into the demo records. Faculty IDs and weekday availability use the app's existing demo defaults. B1/B2 student counts are carried over from the earlier demo records (48 and 42); confirm these values before relying on generated room-capacity assignments. For lab subjects, the first-listed instructor is assigned as the scheduling lead; other named faculty are present in the faculty directory.

Students can open `/student` to select their group and view or print its read-only weekly timetable. This demo view does not require a student account.

## Scheduling model

Subjects are matched to groups by department and semester. The generator assigns every required weekly lecture to a weekday/time slot and a sufficiently large, available classroom. Faculty availability is stored per weekday and is respected. Faculty, room, and group collisions are prevented; a subject is limited to one lecture per group per day to spread classes across the week. A bounded backtracking search favors fewer consecutive faculty periods and compact group days. If no valid schedule exists, the app explains the common records to check.

## Simulated monitoring

Occupancy, temperature, air quality, access, lights, and smart-board values are demo readings. The control buttons update simulated classroom settings in SQLite; no IoT hardware is connected.

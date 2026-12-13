# Smart Classroom & Timetable Scheduler

A beginner-friendly college management demo built with Flask, SQLite, HTML, CSS, and JavaScript. It includes admin account settings, editable college records, faculty period availability and preferences, classroom bookings, an automatic weekly scheduler, student and faculty timetable views, simulated classroom monitoring, and reports.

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

Existing SQLite files are upgraded additively when the app starts. The schema migration adds classroom building/floor fields and the faculty-preference and classroom-booking tables without replacing existing records.

## Deploy on Render

1. Push this project to a GitHub repository. Make sure `app.py`, `database.py`, `scheduler.py`, `requirements.txt`, `templates/`, and `static/` are at the repository root. Do not commit the local SQLite database or `.env` file.
2. In Render, choose **New → Web Service** and connect the repository.
3. Use these service settings:

   - **Language:** Python 3
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `gunicorn app:app`

4. Choose how you want the database handled:

   - **Free demo:** Skip the disk and leave `DATABASE_PATH` unset. Render's filesystem is temporary, so changes made in the app can be lost after a restart, spin-down, or deploy. On a fresh database, the app seeds the sample records and generates a timetable automatically.
   - **Persistent data:** Add a disk to the web service with mount path `/var/data`, then set `DATABASE_PATH` to `/var/data/classroom_scheduler.db`. Render disks require a paid service and support only one service instance; keep this SQLite app at one instance.

5. Before the first deploy, add these environment variables in Render:

   - `SECRET_KEY` = a long random value (generate one locally with `python -c "import secrets; print(secrets.token_hex(32))"`)
   - `ADMIN_USERNAME` = your chosen admin username
   - `ADMIN_PASSWORD` = a strong password of your choice

   Admin credentials are read when the database is first created. Set them before the first start; changing these variables later does not change an existing admin account.

6. Deploy. On a fresh database, the app creates the sample data and timetable automatically. Sign in with the admin credentials you configured. The student view is available at `/student`.

The provided course list and faculty names are loaded into the demo records. Faculty IDs and weekday availability use the app's existing demo defaults. B1/B2 student counts are carried over from the earlier demo records (48 and 42); confirm these values before relying on generated room-capacity assignments. For lab subjects, the first-listed instructor is assigned as the scheduling lead; other named faculty are present in the faculty directory.

Students can open `/student` to select their group and view or print its read-only weekly timetable. This demo view does not require a student account.

## Scheduling model

Subjects are matched to groups by department and semester. The generator assigns every required weekly lecture to a weekday/time slot and a sufficiently large, available classroom. Faculty availability is stored per teaching period; optional preferred periods influence placement without overriding hard constraints. Classroom bookings block rooms from scheduling at the reserved time. Faculty, room, and group collisions are prevented; a subject is limited to one lecture per group per day to spread classes across the week. The existing bounded backtracking scheduler favors balanced faculty workloads, fewer consecutive faculty periods, preferred periods and compact group days. If no valid schedule exists, the app explains the common records to check and keeps the existing schedule.

## Simulated monitoring

Occupancy, temperature, air quality, access, lights, and smart-board values are demo readings. The control buttons update simulated classroom settings in SQLite; no IoT hardware is connected.

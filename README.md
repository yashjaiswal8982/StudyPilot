# StudyPilot

**A Gamified Platform for Student Productivity and Goal Achievement**

> **Tagline:** Show up. Grind daily. Level up.  
> **Core Philosophy:** The Grindly Mindset.

StudyPilot transforms ordinary academic task management into a disciplined, game-inspired progression system. Students create academic missions, earn backend-verified XP, advance through levels, protect daily streaks, unlock achievement badges, connect with friends, climb weekly and overall leaderboards, and compete in head-to-head study challenges.

---

## Technology Stack

- **Backend:** Python 3, Flask
- **Database:** Flask-SQLAlchemy with SQLite (local development) and PostgreSQL-compatible configuration (`DATABASE_URL`)
- **Frontend:** HTML5, Custom CSS3, Vanilla JavaScript (Jinja2 templates)
- **Security:** `werkzeug.security` password hashing, session authentication, CSRF protection (`Flask-WTF`), server-side validation, strict ownership checks, and backend-only XP/level/reward calculation

---

## Project Structure

```text
studypilot/
├── app.py                      # Application entry point
├── config.py                   # Development, Testing, and Production configs (SQLite / PostgreSQL)
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variable template
├── .gitignore                  # Git ignore rules
├── README.md                   # Documentation and setup instructions
├── studypilot/
│   ├── __init__.py             # Flask app factory, CLI commands, error handlers
│   ├── extensions.py           # Shared SQLAlchemy and CSRFProtect instances
│   ├── models.py               # 10 relational database models
│   ├── utils.py                # Auth decorators, validators, session helpers
│   ├── services/
│   │   ├── gamification.py     # XP ledger, levels, daily streaks, achievements
│   │   ├── social.py           # Friends, leaderboards, friend challenges
│   │   └── seed.py             # Idempotent achievement & fictional demo data seeder
│   ├── routes/
│   │   ├── main.py             # Public landing page and /health endpoint
│   │   ├── auth.py             # Register, login, logout
│   │   ├── dashboard.py        # Authenticated student dashboard
│   │   ├── missions.py         # Mission CRUD, filters, sorting, completion
│   │   ├── achievements.py     # Achievements catalog & unlock tracking
│   │   ├── social.py           # Friends, public profiles, leaderboards, challenges
│   │   └── profile.py          # Profile view and settings
│   ├── templates/              # Jinja2 HTML5 templates
│   └── static/                 # Custom CSS3, Vanilla JS, and SVG logo
└── tests/                      # Pytest automated test suite
```

---

## Local Setup & Running in VS Code

1. **Open the project folder** (`studypilot`) in VS Code.
2. **Create and activate a virtual environment** in the VS Code terminal (PowerShell):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
4. **Configure environment variables:**
   Copy `.env.example` to `.env` and set a strong `SECRET_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
5. **Initialize the database:**
   ```powershell
   flask --app app init-db
   ```
6. **(Optional) Load fictional demo accounts for demonstration:**
   ```powershell
   flask --app app seed-demo
   ```
7. **Run the application:**
   ```powershell
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.

---

## Demo Accounts (Fictional)

After running `flask --app app seed-demo`, you can log in with any of these fictional accounts (password for all demo accounts: `DemoUser123!`):

| Name | Username | Email | Notes |
|---|---|---|---|
| Alex Rivera | `alex_rivera` | `alex.rivera@example.edu` | Level 4, 4-day streak, pending + completed missions, active challenge & incoming friend/challenge requests |
| Maya Lin | `maya_lin` | `maya.lin@example.edu` | Level 6, 8-day streak, XP Collector unlocked |
| Sam Patel | `sam_patel` | `sam.patel@example.edu` | Level 3, friend of Alex |
| Chloe Kim | `chloe_kim` | `chloe.kim@example.edu` | Level 2, pending friend request sent to Alex |

`seed-demo` is idempotent—running it again will not duplicate sample records.

---

## Gamification Rules

- **Mission XP:** Easy = `10 XP`, Medium = `25 XP`, Hard = `50 XP`
- **Bonus XP (awarded once per qualifying event):**
  - Complete all eligible daily missions: `+20 XP`
  - Reach a 7-day streak: `+50 XP`
  - Win an eligible friend challenge: `+30 XP`
- **Level Thresholds:** Level 1 (`0 XP`), Level 2 (`100 XP`), Level 3 (`250 XP`), Level 4 (`450 XP`), Level 5 (`700 XP`), Level 6 (`1000 XP`), continuing via $25(L-1)(L+2)$.

---

## Render Blueprint Deployment

StudyPilot includes a root [render.yaml](render.yaml) Blueprint defining:
- A Python web service named `studypilot` running `gunicorn --bind 0.0.0.0:$PORT app:app`
- A Render PostgreSQL database named `studypilot-db` linked via `DATABASE_URL` (`fromDatabase` `connectionString`)
- Automatic `SECRET_KEY` generation (`generateValue: true`) and `/health` health check

To deploy on Render:
1. Push this repository to GitHub (ensure `.env` and `instance/` are not committed).
2. In the Render Dashboard, choose **New + -> Blueprint** and select your repository.
3. Render automatically provisions `studypilot-db` and `studypilot` from `render.yaml`.
4. Optionally seed demo accounts once from the Render Shell:
   ```bash
   flask --app app seed-demo
   ```

## PostgreSQL Configuration (Manual / Custom Hosts)

By default, StudyPilot uses SQLite at `instance/studypilot.db`. To deploy with PostgreSQL:

1. Set `FLASK_ENV=production`
2. Set `SECRET_KEY` to a cryptographically random string
3. Set `DATABASE_URL` in your environment:
   ```text
   DATABASE_URL=postgresql+psycopg://db_user:db_password@host:5432/studypilot
   ```
   (`postgres://` and `postgresql://` URLs are automatically normalized to `postgresql+psycopg://`.)
4. Run `flask --app app init-db` against the production database (or let app startup create any missing tables non-destructively).

---

## Running Automated Tests

```powershell
pytest -v
```

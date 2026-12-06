# Mini CRM Workflow Automation Assistant

A clean, minimal AI-powered CRM workflow assistant built with **Python**, **FastAPI**, **Streamlit**, **PostgreSQL**, and **Google Gemini (`gemini-3.1-flash-lite`)**.

## Tech Stack
- **Backend API:** FastAPI + Uvicorn (with strict Pydantic request/response validation)
- **Frontend Dashboard:** Streamlit
- **Database:** PostgreSQL (`asyncpg`, auto-creates tables & seeds the 5 assignment sample leads)
- **AI Provider:** Google Gemini REST API (`gemini-3.1-flash-lite`)
- **Testing:** `pytest` against a real PostgreSQL database

## Features Implemented
1. **Lead Priority (`High` / `Medium` / `Low`)** with short reasons based on buying intent, deadlines, and overdue status.
2. **Duplicate Detection** using normalized email and phone numbers (explicit fields and embedded note text) without ever auto-merging or deleting records.
3. **Follow-up Reminders** comparing dates against `CRM_TODAY_DATE` (`2026-12-04` by default), suggesting sensible next steps/dates when missing, and protecting existing dates from silent overwrites without explicit human approval.
4. **AI Lead Assistant** using `gemini-3.1-flash-lite` to return a 1–2 line summary, buying intent (`High`/`Medium`/`Low`), and one suggested next action—with graceful fallback when the API key is missing or rate-limited (`429`).
5. **Lead Ingestion Endpoints** for simulated **Website** (`POST /leads/website`), **LinkedIn** (`POST /leads/linkedin`), and **Referral** (`POST /leads/referral`) leads.
6. **Run & Review Dashboard + Activity Log** persisted in PostgreSQL.

## Setup Instructions

### 1. Create and activate the virtual environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Create PostgreSQL databases
Create a database in PostgreSQL (and an optional separate test database):
```sql
CREATE DATABASE crm_db;
CREATE DATABASE crm_test_db;
```

### 3. Configure `.env`
Copy `.env.example` to `.env` and fill in your PostgreSQL URL and Gemini API key:
```powershell
Copy-Item .env.example .env
```
Edit `.env`:
- `DATABASE_URL`: PostgreSQL connection string (e.g. `postgresql://postgres:YOUR_PASSWORD@localhost:5432/crm_db`)
- `TEST_DATABASE_URL`: Optional test DB connection string for `pytest` (defaults to `DATABASE_URL` if unset)
- `GEMINI_API_KEY`: Your free-tier API key from Google AI Studio (`https://aistudio.google.com/`)
- `GEMINI_MODEL`: `gemini-3.1-flash-lite`
- `CRM_TODAY_DATE`: `2026-12-04` (matches the assignment sample data)

### 4. Run the FastAPI backend
```powershell
uvicorn api:app --reload
```
API docs are available at `http://127.0.0.1:8000/docs`.

### 5. Run the Streamlit frontend (in a second terminal)
```powershell
.\.venv\Scripts\Activate.ps1
streamlit run streamlit_app.py
```

### 6. Run `pytest` tests
```powershell
pytest -v
```

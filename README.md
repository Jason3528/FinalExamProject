# Home Service Route Planner

Description coming soon.

## Setup

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python app.py
```

Edit `.env` with real values before running.

## Environment variables

| Name | Purpose |
|---|---|
| SECRET_KEY | Signs Flask session cookies |
| ORS_API_KEY | OpenRouteService API key |
| AI_API_KEY | AI service key |
| DATABASE_PATH | SQLite file location |
| HOME_BASE_LAT / HOME_BASE_LON | Business location, used to favor nearby address matches |

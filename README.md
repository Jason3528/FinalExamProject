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
| CLASS_API_KEY | Class key used to request the AI key from the key service |
| KEY_SERVICE_URL | Base URL of the class key service |
| AI_MODEL | AI model name (gpt-5.4-nano) |
| DATABASE_PATH | SQLite file location |
| FLASK_DEBUG | Set to 1 for local development only (auto-reload and error pages) |
| HOME_BASE_LAT / HOME_BASE_LON | Business location, used to favor nearby address matches |

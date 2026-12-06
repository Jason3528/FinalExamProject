# Requirements Checklist

Project: Route Planner for Lawn Care Crews

## Presentation Tier (Client Side)

- [x] HTML pages built with Flask/Jinja templates, using a shared base layout. `templates/base.html` is extended by every page.
- [x] Custom CSS with a consistent color scheme and typography. `static/css/style.css`, no framework.
- [x] JavaScript used in a meaningful way. `static/js/main.js` checks the job form before it is sent, updates the quote live, and fetches customer text drafts.
- [x] Usable on both a computer and a phone. Tables become stacked cards on narrow screens.

## Application Tier (Server Side)

- [x] Flask application with at least three routes, one accepting POST. `app.py` has `/`, `/jobs`, `/jobs/new` (GET and POST), `/routes`, `/routes/plan` (POST), `/quote` (POST), and more.
- [x] Business logic in Python. `pricing.py` (quotes) and `routing.py` (stop ordering and schedule).
- [x] Input validation and error handling with friendly messages. `parse_quote_inputs` and `validate_job_form` in `app.py`, custom 404, 500, and CSRF error pages, and handled failures for every outside service.

## Data Tier

- [x] Data saved and loaded between sessions using SQLite. `db.py` and `schema.sql`. Records are created, read, updated, and deleted.

## Configuration and Security

- [x] All secrets loaded from environment variables. `os.getenv` in `app.py`, `geocoding.py`, `routing.py`, and `ai_messages.py`.
- [x] `.env` used locally, listed in `.gitignore`, and never committed. (see the final checks below).
- [x] `.env.example` with variable names and placeholder values.
- [x] No calls to external services from JavaScript. `main.js` only calls this app's own routes.

## Integration

- [x] At least one outside integration. HeiGIT geocoding and drive-time matrix, plus AI text drafts through the class key service.

## GitHub Repository and Documentation

- [x] Code is in a new GitHub repository created for this project (FinalExamProject). 
- [x] Repository is public, or the instructor is added as a collaborator. 
- [x] README.md explains what the app does, how to install and run it, and which environment variables it needs.
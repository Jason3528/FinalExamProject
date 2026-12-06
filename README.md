# Route Planner for Lawn Care Crews

A web app for a solo lawn care operator or small crew. It prices each job from the size of the lawn, puts the day's stops in the shortest driving order, and drafts the arrival-time text for each customer.

**The problem:** Quoting jobs by hand takes time, and driving between stops in the order the jobs happened to come in wastes hours every week. Time spent driving is time not billed.

**What it does:**

- **Quotes jobs.** Enter the customer, address, lawn size, and extras. The price and time estimate update as you type.
- **Finds addresses.** Each address is turned into map coordinates when the job is saved.
- **Plans the day.** Pick a date and a start time. The app orders the stops to cut driving, shows arrival times, total drive time and distance, quoted revenue, and revenue per hour, and shows how many minutes it saved compared with the order the jobs were entered.
- **Drafts customer texts.** One click writes a short message with the arrival window. You review and edit it before sending.
- **Keeps the books tidy.** Mark jobs completed or cancelled, and delete old ones from a collapsible list.

![How the app is built](docs/architecture.svg)

## How it is built

The app has three tiers.

| Tier | What it is | Where it lives |
|---|---|---|
| Presentation | Jinja templates, CSS, and JavaScript running in the browser | `templates/`, `static/` |
| Application | Flask routes, validation, pricing, route planning, and the outside service calls | `app.py`, `pricing.py`, `routing.py`, `geocoding.py`, `ai_messages.py` |
| Data | SQLite database with four tables (customers, jobs, routes, route_stops) | `db.py`, `schema.sql` |

## Outside services

- **HeiGIT geocoding** turns an address into latitude and longitude.
- **HeiGIT matrix** returns the drive time and distance between every pair of stops.
- **AI text drafts** use the class key service to get a key, then call the OpenAI model `gpt-5.4-nano`.

All outside calls are made by Flask. The browser only ever talks to this app.

## Install and run

You need Python 3.10 or newer.

```powershell
git clone https://github.com/Jason3528/FinalExamProject.git
cd FinalExamProject
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and fill in the values (see below), then start the app:

```powershell
python app.py
```

Open http://127.0.0.1:5000 in your browser. The database file `routes.db` is created automatically the first time the app runs.

On Mac or Linux, use `source venv/bin/activate` and `cp .env.example .env` instead.

If PowerShell refuses to activate the virtual environment, run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` once, or use Command Prompt.

## Environment variables

Copy `.env.example` to `.env` and set these. The `.env` file is ignored by Git and must never be committed.

| Name | What it is |
|---|---|
| `SECRET_KEY` | Signs session cookies and form tokens. Make one with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ORS_API_KEY` | Key for the HeiGIT / OpenRouteService geocoding and matrix services. Free signup at account.heigit.org |
| `CLASS_API_KEY` | Class key from the key generator page. Used to request the AI key |
| `KEY_SERVICE_URL` | Base URL of the class key service, from the class instructions |
| `AI_MODEL` | AI model name, `gpt-5.4-nano` |
| `DATABASE_PATH` | Where the SQLite file is stored. Default `routes.db` |
| `HOME_BASE_LAT`, `HOME_BASE_LON` | Where the crew starts and ends the day. Also used to favor nearby address matches |
| `FLASK_DEBUG` | Set to `1` for local development only. Leave at `0` otherwise |

## How pricing works

- $6.00 per 1,000 sq ft of lawn, with a $35.00 minimum charge
- Overgrown lawn: 25% more on the mowing price, and about 30% more time
- Weekly mow: 15% off the mowing price. Biweekly: 10% off
- Add-ons: edging $15, hedge trimming $30, leaf cleanup $40, fertilizing $25
- Time on site is 10 minutes of setup, 4 minutes per 1,000 sq ft, plus time for each add-on

The numbers are set at the top of `pricing.py`.

## How route planning works

1. Flask asks the matrix service for the drive time between every pair of stops, plus the home base.
2. For up to 8 stops, it tries every order and keeps the shortest. For more, it builds a nearest-stop-first route and improves it by reversing sections that shorten the drive. A route is limited to 25 jobs.
3. The route starts and ends at the home base. Arrival times are built from the start time, the drive times, and each job's time on site.

## Security

- Secrets are read from environment variables. None are in the code or the repository.
- Every form and fetch request carries a CSRF token.
- All input is validated on the server, and the browser checks it first for quicker feedback.
- Database queries use bound parameters, and templates escape output.
- Responses carry security headers, including a content security policy.
- The AI key is fetched at runtime, held in memory only, and never written to disk, logged, or sent to the browser.
- Debug mode is off unless `FLASK_DEBUG=1` is set.

## Project layout

```
app.py              Flask routes, validation, error handlers
pricing.py          Quote price and time calculation
routing.py          Drive-time matrix call, stop ordering, arrival times
geocoding.py        Address lookup
ai_messages.py      AI key retrieval, text drafts, wording check
db.py, schema.sql   SQLite connection and tables
templates/          Jinja pages (base.html is the shared layout)
static/             CSS and JavaScript
docs/               Architecture diagram
```

## Limits

- There is no login, so it is meant for one business running it locally.
- The geocoding, routing, and AI services have usage limits. The app shows a message instead of failing when a limit is reached.
- Free address lookups can match the wrong place for vague addresses. Include the city and state.

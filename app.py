import os
import re
import sqlite3
from datetime import date, datetime

from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

from ai_messages import AIError, generate_message
from db import get_db, init_db
from geocoding import GeocodingError, geocode_address
from pricing import ADDONS, SERVICE_TYPES, calculate_quote
from routing import (
    RoutingError,
    build_schedule,
    format_duration,
    get_home_base,
    plan_route,
)

load_dotenv()

app = Flask(__name__)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=64 * 1024,
)

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is missing. Copy .env.example to .env and set it.")

csrf = CSRFProtect(app)

ORS_API_KEY = os.getenv("ORS_API_KEY")
CLASS_API_KEY = os.getenv("CLASS_API_KEY")

JOB_STATUSES = ["pending", "completed", "cancelled"]
ARCHIVE_STATUSES = ("completed", "cancelled")
MAX_ROUTE_JOBS = 25
MILES_PER_KM = 0.621371
MIN_SQFT = 500
MAX_SQFT = 200000

init_db()


def parse_quote_inputs(form):
    errors = {}

    service_type = form.get("service_type", "")
    if service_type not in SERVICE_TYPES:
        errors["service_type"] = "Choose a service from the list."

    try:
        lawn_sqft = float(form.get("lawn_sqft", ""))
        if not (MIN_SQFT <= lawn_sqft <= MAX_SQFT):
            raise ValueError
    except ValueError:
        lawn_sqft = None
        errors["lawn_sqft"] = f"Enter the lawn size in square feet ({MIN_SQFT:,} to {MAX_SQFT:,})."

    addons = form.getlist("addons")
    if any(a not in ADDONS for a in addons):
        errors["addons"] = "One of the selected add-ons is not valid."

    overgrown = form.get("overgrown") == "on"

    values = {
        "service_type": service_type,
        "lawn_sqft": lawn_sqft,
        "addons": addons,
        "overgrown": overgrown,
    }
    return errors, values


def validate_job_form(form):
    errors, values = parse_quote_inputs(form)

    name = form.get("customer_name", "").strip()
    if not name:
        errors["customer_name"] = "Enter the customer's name."
    elif len(name) > 100:
        errors["customer_name"] = "Name must be 100 characters or fewer."

    phone = form.get("phone", "").strip()
    if phone and len(re.sub(r"\D", "", phone)) < 10:
        errors["phone"] = "Enter a phone number with at least 10 digits."

    email = form.get("email", "").strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        errors["email"] = "Enter a valid email address."

    address = form.get("address", "").strip()
    if not address:
        errors["address"] = "Enter the job address."
    elif len(address) > 200:
        errors["address"] = "Address must be 200 characters or fewer."

    try:
        scheduled_date = date.fromisoformat(form.get("scheduled_date", ""))
        if scheduled_date < date.today():
            errors["scheduled_date"] = "Pick today or a future date."
    except ValueError:
        errors["scheduled_date"] = "Pick a valid date."

    values.update(
        customer_name=name,
        phone=phone,
        email=email,
        address=address,
        scheduled_date=form.get("scheduled_date", ""),
    )
    return errors, values


def cached_coordinates(address):
    conn = get_db()
    row = conn.execute(
        """SELECT latitude, longitude FROM jobs
           WHERE lower(address) = lower(?) AND latitude IS NOT NULL LIMIT 1""",
        (address,),
    ).fetchone()
    conn.close()
    return (row["latitude"], row["longitude"]) if row else None


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/quote", methods=["POST"])
def quote():
    errors, values = parse_quote_inputs(request.form)
    if errors:
        return jsonify(errors=errors), 400
    result = calculate_quote(
        values["service_type"], values["lawn_sqft"], values["addons"], values["overgrown"]
    )
    return jsonify(result)


@app.route("/jobs/new", methods=["GET", "POST"])
def new_job():
    context = {
        "service_types": SERVICE_TYPES,
        "addons": ADDONS,
        "today": date.today().isoformat(),
        "errors": {},
        "values": {"service_type": "One-time mow", "addons": []},
    }

    if request.method == "GET":
        return render_template("new_job.html", **context)

    errors, values = validate_job_form(request.form)
    if errors:
        context.update(errors=errors, values=values)
        return render_template("new_job.html", **context), 400

    result = calculate_quote(
        values["service_type"], values["lawn_sqft"], values["addons"], values["overgrown"]
    )

    latitude = longitude = label = None
    warning = None
    cached = cached_coordinates(values["address"])
    if cached:
        latitude, longitude = cached
    else:
        try:
            location = geocode_address(values["address"])
            latitude = location["latitude"]
            longitude = location["longitude"]
            label = location["label"]
        except GeocodingError as err:
            if err.kind == "not_found":
                context.update(errors={"address": err.message}, values=values)
                return render_template("new_job.html", **context), 400
            warning = err.message

    conn = get_db()
    try:
        customer = conn.execute(
            "SELECT id FROM customers WHERE lower(name) = lower(?) AND phone = ?",
            (values["customer_name"], values["phone"]),
        ).fetchone()
        if customer:
            customer_id = customer["id"]
        else:
            cursor = conn.execute(
                "INSERT INTO customers (name, phone, email) VALUES (?, ?, ?)",
                (values["customer_name"], values["phone"], values["email"]),
            )
            customer_id = cursor.lastrowid

        conn.execute(
            """INSERT INTO jobs (customer_id, service_type, address, latitude, longitude,
                                 lawn_sqft, addons, overgrown, duration_minutes,
                                 quote_price, scheduled_date)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                customer_id,
                values["service_type"],
                values["address"],
                latitude,
                longitude,
                values["lawn_sqft"],
                ",".join(values["addons"]),
                int(values["overgrown"]),
                result["minutes"],
                result["price"],
                values["scheduled_date"],
            ),
        )
        conn.commit()
    except sqlite3.Error:
        app.logger.exception("Failed to save job")
        conn.rollback()
        flash("Something went wrong saving the job. Please try again.", "error")
        context.update(values=values)
        return render_template("new_job.html", **context), 500
    finally:
        conn.close()

    message = f"Job saved. Quote: ${result['price']:.2f}."
    if label:
        message += f" Located at {label}."
    flash(message, "success")
    if warning:
        flash(
            f"{warning} The job was saved without a location. "
            "Use Find location on the jobs page to try again.",
            "error",
        )
    return redirect(url_for("jobs"))


@app.route("/jobs")
def jobs():
    conn = get_db()
    rows = conn.execute(
        """SELECT jobs.*, customers.name AS customer_name
           FROM jobs JOIN customers ON customers.id = jobs.customer_id
           ORDER BY scheduled_date, jobs.id"""
    ).fetchall()
    conn.close()

    job_list = []
    for row in rows:
        job = dict(row)
        keys = [k for k in row["addons"].split(",") if k in ADDONS]
        job["addon_labels"] = ", ".join(ADDONS[k]["label"] for k in keys)
        job_list.append(job)

    active = [job for job in job_list if job["status"] not in ARCHIVE_STATUSES]
    archived = [job for job in job_list if job["status"] in ARCHIVE_STATUSES]
    archived.sort(key=lambda job: (job["scheduled_date"], job["id"]), reverse=True)
    cancelled_count = sum(1 for job in archived if job["status"] == "cancelled")

    return render_template(
        "jobs.html",
        active=active,
        archived=archived,
        cancelled_count=cancelled_count,
        statuses=JOB_STATUSES,
    )


@app.route("/jobs/<int:job_id>/status", methods=["POST"])
def update_status(job_id):
    status = request.form.get("status", "")
    if status not in JOB_STATUSES:
        flash("That status is not valid.", "error")
        return redirect(url_for("jobs"))

    conn = get_db()
    cursor = conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))
    conn.commit()
    conn.close()

    if cursor.rowcount == 0:
        flash("That job no longer exists.", "error")
    else:
        flash(f"Job marked {status}.", "success")
    return redirect(url_for("jobs"))


@app.route("/jobs/<int:job_id>/locate", methods=["POST"])
def locate_job(job_id):
    conn = get_db()
    try:
        job = conn.execute("SELECT address FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not job:
            flash("That job no longer exists.", "error")
            return redirect(url_for("jobs"))

        try:
            location = geocode_address(job["address"])
        except GeocodingError as err:
            flash(err.message, "error")
            return redirect(url_for("jobs"))

        conn.execute(
            "UPDATE jobs SET latitude = ?, longitude = ? WHERE id = ?",
            (location["latitude"], location["longitude"], job_id),
        )
        conn.commit()
    finally:
        conn.close()

    flash(f"Located at {location['label']}.", "success")
    return redirect(url_for("jobs"))


def delete_jobs(conn, job_ids):
    marks = ",".join("?" * len(job_ids))
    conn.execute(f"DELETE FROM route_stops WHERE job_id IN ({marks})", job_ids)
    conn.execute(f"DELETE FROM jobs WHERE id IN ({marks})", job_ids)
    conn.execute("DELETE FROM customers WHERE id NOT IN (SELECT customer_id FROM jobs)")
    conn.execute("DELETE FROM routes WHERE id NOT IN (SELECT route_id FROM route_stops)")


@app.route("/jobs/<int:job_id>/delete", methods=["POST"])
def delete_job(job_id):
    conn = get_db()
    try:
        row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            flash("That job no longer exists.", "error")
        elif row["status"] not in ARCHIVE_STATUSES:
            flash("Only completed or cancelled jobs can be deleted.", "error")
        else:
            delete_jobs(conn, [job_id])
            conn.commit()
            flash("Job deleted.", "success")
    except sqlite3.Error:
        app.logger.exception("Failed to delete job")
        conn.rollback()
        flash("Something went wrong deleting the job. Please try again.", "error")
    finally:
        conn.close()
    return redirect(url_for("jobs"))


@app.route("/jobs/delete-cancelled", methods=["POST"])
def delete_cancelled():
    conn = get_db()
    try:
        ids = [row["id"] for row in conn.execute("SELECT id FROM jobs WHERE status = 'cancelled'")]
        if not ids:
            flash("There are no cancelled jobs to delete.", "error")
        else:
            delete_jobs(conn, ids)
            conn.commit()
            flash(f"Deleted {len(ids)} cancelled job{'s' if len(ids) != 1 else ''}.", "success")
    except sqlite3.Error:
        app.logger.exception("Failed to delete cancelled jobs")
        conn.rollback()
        flash("Something went wrong deleting the jobs. Please try again.", "error")
    finally:
        conn.close()
    return redirect(url_for("jobs"))


def valid_date(text):
    try:
        return date.fromisoformat(text).isoformat()
    except (TypeError, ValueError):
        return None


def valid_time(text):
    try:
        return datetime.strptime(text, "%H:%M").strftime("%H:%M")
    except (TypeError, ValueError):
        return None


def fetch_route_stops(conn, route_id):
    return conn.execute(
        """SELECT route_stops.job_id, route_stops.stop_order,
                  route_stops.drive_minutes_from_previous,
                  jobs.address, jobs.service_type, jobs.duration_minutes,
                  jobs.quote_price, jobs.status, jobs.scheduled_date, jobs.addons, jobs.overgrown,
                  customers.name AS customer_name
           FROM route_stops
           JOIN jobs ON jobs.id = route_stops.job_id
           JOIN customers ON customers.id = jobs.customer_id
           WHERE route_stops.route_id = ?
           ORDER BY route_stops.stop_order""",
        (route_id,),
    ).fetchall()


def build_route_view(route, stops, pending_ids):
    stop_list = [dict(stop) for stop in stops]
    start_time = route["start_time"] or "08:00"
    schedule = build_schedule(start_time, stop_list, route["total_drive_minutes"])

    rows = [{**stop, **timing} for stop, timing in zip(stop_list, schedule["rows"])]
    on_site = sum(stop["duration_minutes"] for stop in stop_list)
    revenue = sum(stop["quote_price"] for stop in stop_list if stop["status"] != "cancelled")
    total_minutes = route["total_drive_minutes"] + on_site

    saved = None
    if route["baseline_drive_minutes"] is not None:
        saved = round(route["baseline_drive_minutes"] - route["total_drive_minutes"])

    in_route = {stop["job_id"] for stop in stop_list}
    outdated = bool(pending_ids - in_route) or any(s["status"] == "cancelled" for s in stop_list)

    return {
        "rows": rows,
        "start": schedule["start"],
        "finish": schedule["finish"],
        "return_drive": schedule["return_drive"],
        "start_time": start_time,
        "drive": format_duration(route["total_drive_minutes"]),
        "miles": round(route["total_distance_km"] * MILES_PER_KM, 1),
        "on_site": format_duration(on_site),
        "revenue": revenue,
        "per_hour": revenue / (total_minutes / 60) if total_minutes > 0 else 0,
        "saved": saved,
        "outdated": outdated,
    }


@app.route("/routes")
def route_planner():
    conn = get_db()
    try:
        selected = valid_date(request.args.get("date"))
        if selected is None:
            row = conn.execute(
                """SELECT MIN(scheduled_date) AS day FROM jobs
                   WHERE status = 'pending' AND scheduled_date >= ?""",
                (date.today().isoformat(),),
            ).fetchone()
            selected = row["day"] or date.today().isoformat()

        counts = conn.execute(
            """SELECT SUM(latitude IS NOT NULL) AS located,
                      SUM(latitude IS NULL) AS unlocated
               FROM jobs WHERE status = 'pending' AND scheduled_date = ?""",
            (selected,),
        ).fetchone()

        route = conn.execute(
            "SELECT * FROM routes WHERE route_date = ? ORDER BY id DESC LIMIT 1", (selected,)
        ).fetchone()

        route_view = None
        if route:
            stops = fetch_route_stops(conn, route["id"])
            pending_ids = {
                row["id"]
                for row in conn.execute(
                    """SELECT id FROM jobs WHERE status = 'pending'
                       AND scheduled_date = ? AND latitude IS NOT NULL""",
                    (selected,),
                )
            }
            route_view = build_route_view(route, stops, pending_ids)
    finally:
        conn.close()

    return render_template(
        "routes.html",
        selected_date=selected,
        located_count=counts["located"] or 0,
        unlocated_count=counts["unlocated"] or 0,
        route=route_view,
        start_time=route_view["start_time"] if route_view else "08:00",
    )


@app.route("/routes/plan", methods=["POST"])
def plan_route_page():
    selected = valid_date(request.form.get("date"))
    start_time = valid_time(request.form.get("start_time"))
    if selected is None or start_time is None:
        flash("Pick a valid date and start time.", "error")
        return redirect(url_for("route_planner"))
    back = url_for("route_planner", date=selected)

    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT id, latitude, longitude FROM jobs
               WHERE status = 'pending' AND scheduled_date = ? AND latitude IS NOT NULL
               ORDER BY id""",
            (selected,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        flash("There are no pending jobs with a location on that date.", "error")
        return redirect(back)
    if len(rows) > MAX_ROUTE_JOBS:
        flash(f"A route can have at most {MAX_ROUTE_JOBS} jobs.", "error")
        return redirect(back)

    try:
        plan = plan_route(get_home_base(), [dict(row) for row in rows])
    except RoutingError as err:
        flash(err.message, "error")
        return redirect(back)

    conn = get_db()
    try:
        for old in conn.execute("SELECT id FROM routes WHERE route_date = ?", (selected,)).fetchall():
            conn.execute("DELETE FROM route_stops WHERE route_id = ?", (old["id"],))
            conn.execute("DELETE FROM routes WHERE id = ?", (old["id"],))

        cursor = conn.execute(
            """INSERT INTO routes (route_date, total_distance_km, total_drive_minutes,
                                   start_time, baseline_drive_minutes)
               VALUES (?, ?, ?, ?, ?)""",
            (
                selected,
                plan["total_distance_km"],
                plan["total_drive_minutes"],
                start_time,
                plan["baseline_drive_minutes"],
            ),
        )
        for position, stop in enumerate(plan["stops"], start=1):
            conn.execute(
                """INSERT INTO route_stops (route_id, job_id, stop_order, drive_minutes_from_previous)
                   VALUES (?, ?, ?, ?)""",
                (cursor.lastrowid, stop["job"]["id"], position, stop["drive_minutes"]),
            )
        conn.commit()
    except sqlite3.Error:
        app.logger.exception("Failed to save route")
        conn.rollback()
        flash("Something went wrong saving the route. Please try again.", "error")
        return redirect(back)
    finally:
        conn.close()

    flash("Route planned.", "success")
    return redirect(back)


@app.route("/jobs/<int:job_id>/message", methods=["POST"])
def draft_message(job_id):
    conn = get_db()
    try:
        route = conn.execute(
            """SELECT routes.* FROM routes
               JOIN route_stops ON route_stops.route_id = routes.id
               WHERE route_stops.job_id = ? ORDER BY routes.id DESC LIMIT 1""",
            (job_id,),
        ).fetchone()
        stops = [dict(s) for s in fetch_route_stops(conn, route["id"])] if route else []
    finally:
        conn.close()

    index = next((i for i, stop in enumerate(stops) if stop["job_id"] == job_id), None)
    if index is None:
        return jsonify(error="Plan a route that includes this job first."), 400
    stop = stops[index]
    if stop["status"] != "pending":
        return jsonify(error="Messages can only be drafted for pending jobs."), 400

    schedule = build_schedule(route["start_time"] or "08:00", stops, route["total_drive_minutes"])
    visit_day = date.fromisoformat(stop["scheduled_date"])
    addon_keys = [key for key in stop["addons"].split(",") if key in ADDONS]

    facts = {
        "first_name": (stop["customer_name"].split() or ["there"])[0][:30],
        "service_type": stop["service_type"].lower(),
        "date": f"{visit_day:%A, %B} {visit_day.day}",
        "window": schedule["rows"][index]["window"],
        "addons": [ADDONS[key]["label"].lower() for key in addon_keys],
        "overgrown": bool(stop["overgrown"]),
    }

    try:
        message = generate_message(facts)
    except AIError as err:
        return jsonify(error=err.message), 503
    return jsonify(message=message)


@app.route("/health")
def health():
    return jsonify(
        status="ok",
        ors_key_loaded=bool(ORS_API_KEY),
        ai_key_loaded=bool(CLASS_API_KEY),
    )


@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if not app.debug:
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    return response


@app.errorhandler(CSRFError)
def csrf_error(error):
    return (
        render_template(
            "error.html",
            message="That form expired or was not valid. Go back, refresh the page, and try again.",
        ),
        400,
    )


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", message="We couldn't find that page."), 404


@app.errorhandler(500)
def server_error(error):
    return render_template("error.html", message="Something went wrong on our end."), 500


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")

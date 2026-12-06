import os
import re
import sqlite3
from datetime import date

from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for

from db import get_db, init_db
from geocoding import GeocodingError, geocode_address
from pricing import ADDONS, SERVICE_TYPES, calculate_quote

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is missing. Copy .env.example to .env and set it.")

ORS_API_KEY = os.getenv("ORS_API_KEY")
AI_API_KEY = os.getenv("AI_API_KEY")

JOB_STATUSES = ["pending", "completed", "cancelled"]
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

    return render_template("jobs.html", jobs=job_list, statuses=JOB_STATUSES)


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


@app.route("/health")
def health():
    return jsonify(
        status="ok",
        ors_key_loaded=bool(ORS_API_KEY),
        ai_key_loaded=bool(AI_API_KEY),
    )


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", message="We couldn't find that page."), 404


@app.errorhandler(500)
def server_error(error):
    return render_template("error.html", message="Something went wrong on our end."), 500


if __name__ == "__main__":
    app.run(debug=True)

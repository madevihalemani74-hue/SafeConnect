import os
import re
import sqlite3
from functools import wraps

from dotenv import load_dotenv

load_dotenv()

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash

from database import get_db, init_db

try:
    from twilio.rest import Client
    from twilio.base.exceptions import TwilioRestException
except ImportError:
    Client = None
    TwilioRestException = Exception


app = Flask(__name__)
app.secret_key = os.getenv(
    "FLASK_SECRET_KEY",
    "change-this-to-a-long-random-secret"
)

init_db()


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def send_sms(phone, message):
    account_sid = os.getenv("TWILIO_ACCOUNT_SID")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN")
    from_number = os.getenv("TWILIO_PHONE_NUMBER")

    if Client is None:
        return "NOT_CONFIGURED", None, "Twilio library not installed"

    if not account_sid or not auth_token or not from_number:
        return "NOT_CONFIGURED", None, "Twilio credentials missing"

    if not phone:
        return "FAILED", None, "Phone number missing"

    phone = str(phone).strip().replace(" ", "").replace("-", "")

    if phone.isdigit() and len(phone) == 10:
        phone = "+91" + phone
    elif phone.isdigit() and len(phone) == 12 and phone.startswith("91"):
        phone = "+" + phone

    if not phone.startswith("+"):
        return "FAILED", None, "Invalid phone number"

    try:
        client = Client(account_sid, auth_token)
        sms = client.messages.create(
            body=message,
            from_=from_number,
            to=phone
        )
        return "SUBMITTED", sms.sid, None

    except TwilioRestException:
        return "FAILED", None, "Skipped (Twilio trial limit)"

    except Exception as e:
        return "FAILED", None, str(e)


def notify_contacts(alert_id, user_id, latitude, longitude):
    conn = get_db()

    user = conn.execute(
        "SELECT name FROM users WHERE id=?",
        (user_id,)
    ).fetchone()

    contacts = conn.execute("""
        SELECT * FROM trusted_contacts
        WHERE user_id=?
        ORDER BY CASE priority
            WHEN 'Primary' THEN 1
            ELSE 2
        END
    """, (user_id,)).fetchall()

    results = []

    if not contacts:
        conn.close()
        return results

    user_name = user["name"] if user else "SafeConnect user"

    map_link = f"https://www.google.com/maps?q={latitude},{longitude}"

    message = (
        f"SAFEConnect emergency alert! "
        f"{user_name} has activated SOS. "
        f"Alert ID: {alert_id}. "
        f"Location: {map_link}"
    )

    for contact in contacts:

        sms_status = "NOT_CONSENTED"
        sms_sid = None
        error_message = None

        if contact["sms_consent"]:
            digits = re.sub(r"\D", "", contact["phone"])

            if len(digits) == 10:
                phone = "+91" + digits
            elif len(digits) == 12 and digits.startswith("91"):
                phone = "+" + digits
            elif contact["phone"].startswith("+") and len(digits) >= 10:
                phone = "+" + digits
            else:
                phone = None

            if phone:
                sms_status, sms_sid, error_message = send_sms(
                    phone, message
                )
            else:
                sms_status = "FAILED"
                error_message = "Invalid phone number format."

        conn.execute("""
            INSERT INTO notifications (
                alert_id, user_id, contact_id,
                contact_name, phone, priority,
                in_app_status, sms_status,
                sms_message_id, error_message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            alert_id,
            user_id,
            contact["id"],
            contact["contact_name"],
            contact["phone"],
            contact["priority"],
            "SAVED",
            sms_status,
            sms_sid,
            error_message
        ))

        results.append({
            "contact": contact["contact_name"],
            "priority": contact["priority"],
            "in_app": "Saved",
            "sms": sms_status,
            "error": error_message
        })

    conn.commit()
    conn.close()

    return results


@app.route("/")
def home():
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = generate_password_hash(request.form["password"])

        try:
            conn = get_db()
            conn.execute("""
                INSERT INTO users (name, email, password)
                VALUES (?, ?, ?)
            """, (name, email, password))
            conn.commit()
            conn.close()
            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            return "Email already registered."

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE email=?",
            (email,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]

            if user["role"] == "responder":
                return redirect(url_for("responder"))

            return redirect(url_for("dashboard"))

        return render_template(
            "login.html",
            error="Invalid email or password"
        )

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    if session.get("role") == "responder":
        return redirect(url_for("responder"))

    return render_template("dashboard.html", name=session["name"])


# TRUSTED CONTACTS

@app.route("/trusted-contacts", methods=["GET", "POST"])
@login_required
def trusted_contacts():
    conn = get_db()

    if request.method == "POST":
        name = request.form.get("contact_name", "").strip()
        phone = request.form.get("phone", "").strip()
        priority = request.form.get("priority", "")
        consent = 1 if request.form.get("sms_consent") == "yes" else 0

        if not name or not phone or priority not in ["Primary", "Secondary"]:
            conn.close()
            return "Enter valid contact details.", 400

        if priority == "Primary":
            existing = conn.execute("""
                SELECT id FROM trusted_contacts
                WHERE user_id=? AND priority='Primary'
            """, (session["user_id"],)).fetchone()

            if existing:
                conn.close()
                return "A primary contact already exists. Delete it first."

        conn.execute("""
            INSERT INTO trusted_contacts
            (user_id, contact_name, phone, priority, sms_consent)
            VALUES (?, ?, ?, ?, ?)
        """, (
            session["user_id"], name, phone, priority, consent
        ))

        conn.commit()

    contacts = conn.execute("""
        SELECT * FROM trusted_contacts
        WHERE user_id=?
        ORDER BY CASE priority
            WHEN 'Primary' THEN 1 ELSE 2
        END
    """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template(
        "trusted_contacts.html",
        contacts=contacts
    )


@app.route("/delete-contact/<int:contact_id>", methods=["POST"])
@login_required
def delete_contact(contact_id):
    conn = get_db()

    conn.execute("""
        DELETE FROM trusted_contacts
        WHERE id=? AND user_id=?
    """, (contact_id, session["user_id"]))

    conn.commit()
    conn.close()

    return redirect(url_for("trusted_contacts"))


# IN-APP NOTIFICATION HISTORY

@app.route("/notifications")
@login_required
def notifications():
    conn = get_db()

    records = conn.execute("""
        SELECT * FROM notifications
        WHERE user_id=?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template(
        "notifications.html",
        records=records
    )


# CREATE SOS AND NOTIFY CONTACTS

@app.route("/api/sos", methods=["POST"])
@login_required
def create_sos():
    if session.get("role") == "responder":
        return jsonify({"error": "Users only"}), 403

    data = request.get_json(silent=True) or {}

    try:
        latitude = float(data["latitude"])
        longitude = float(data["longitude"])
        battery = data.get("battery")
        battery = float(battery) if battery is not None else None

        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError()

    except (KeyError, TypeError, ValueError):
        return jsonify({
            "error": "Valid GPS coordinates are required."
        }), 400

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(
        "INSERT INTO incidents (title) VALUES (?)",
        ("Emergency SOS",)
    )
    incident_id = cursor.lastrowid

    cursor.execute("""
        INSERT INTO sos_alerts
        (user_id, incident_id, latitude, longitude, battery)
        VALUES (?, ?, ?, ?, ?)
    """, (
        session["user_id"], incident_id,
        latitude, longitude, battery
    ))

    alert_id = cursor.lastrowid

    cursor.execute("""
        INSERT INTO locations
        (alert_id, latitude, longitude, accuracy, battery)
        VALUES (?, ?, ?, ?, ?)
    """, (
        alert_id, latitude, longitude,
        data.get("accuracy"), battery
    ))

    conn.commit()
    conn.close()

    notification_results = notify_contacts(
        alert_id,
        session["user_id"],
        latitude,
        longitude
    )

    return jsonify({
        "message": "SOS created",
        "alert_id": alert_id,
        "incident_id": incident_id,
        "notifications": notification_results
    }), 201


# SAVE GPS UPDATES

@app.route("/api/location", methods=["POST"])
@login_required
def save_location():
    data = request.get_json(silent=True) or {}

    try:
        alert_id = int(data["alert_id"])
        latitude = float(data["latitude"])
        longitude = float(data["longitude"])
        accuracy = float(data["accuracy"]) if data.get("accuracy") is not None else None
        battery = float(data["battery"]) if data.get("battery") is not None else None

        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError()

    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Invalid location data"}), 400

    conn = get_db()

    alert = conn.execute("""
        SELECT id FROM sos_alerts
        WHERE id=? AND user_id=?
        AND status NOT IN ('Resolved', 'Cancelled')
    """, (alert_id, session["user_id"])).fetchone()

    if not alert:
        conn.close()
        return jsonify({"error": "Active alert not found"}), 404

    conn.execute("""
        INSERT INTO locations
        (alert_id, latitude, longitude, accuracy, battery)
        VALUES (?, ?, ?, ?, ?)
    """, (alert_id, latitude, longitude, accuracy, battery))

    conn.commit()
    conn.close()

    return jsonify({"message": "Location saved"})


# RESPONDER

@app.route("/responder")
@login_required
def responder():
    if session.get("role") != "responder":
        return "Access denied", 403

    conn = get_db()
    alerts = conn.execute("""
        SELECT sos_alerts.*, users.name
        FROM sos_alerts
        JOIN users ON sos_alerts.user_id=users.id
        ORDER BY sos_alerts.id DESC
    """).fetchall()
    conn.close()

    return render_template("responder.html", alerts=alerts)


@app.route("/api/alerts")
@login_required
def get_alerts():
    if session.get("role") != "responder":
        return jsonify({"error": "Access denied"}), 403

    conn = get_db()
    alerts = conn.execute("""
        SELECT sos_alerts.*, users.name
        FROM sos_alerts
        JOIN users ON users.id=sos_alerts.user_id
        ORDER BY sos_alerts.id DESC
    """).fetchall()
    conn.close()

    return jsonify([dict(a) for a in alerts])


@app.route("/api/alert/<int:alert_id>/status", methods=["POST"])
@login_required
def update_status(alert_id):
    if session.get("role") != "responder":
        return jsonify({"error": "Access denied"}), 403

    data = request.get_json(silent=True) or {}
    status = data.get("status")

    if status not in ["Acknowledged", "En Route", "Resolved"]:
        return jsonify({"error": "Invalid status"}), 400

    conn = get_db()
    cursor = conn.execute(
        "UPDATE sos_alerts SET status=? WHERE id=?",
        (status, alert_id)
    )
    conn.commit()
    conn.close()

    if cursor.rowcount == 0:
        return jsonify({"error": "Alert not found"}), 404

    return jsonify({"message": "Status updated"})


@app.route("/incident/<int:incident_id>")
@login_required
def incident(incident_id):
    conn = get_db()
    incident_data = conn.execute(
        "SELECT * FROM incidents WHERE id=?",
        (incident_id,)
    ).fetchone()
    conn.close()

    if not incident_data:
        return "Incident not found", 404

    return render_template(
        "incident.html",
        incident=incident_data
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
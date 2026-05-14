from __future__ import annotations

import json
import os
import secrets
import uuid
from pathlib import Path
from werkzeug.security import generate_password_hash, check_password_hash

import qrcode
from flask import Flask, render_template, request, session, url_for, redirect, flash, abort

BASE_DIR = Path(__file__).resolve().parent
QR_OUTPUT_DIR = BASE_DIR / "static" / "qrcodes"
USERS_FILE = BASE_DIR / "users.json"
QR_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)


def load_users():
    if USERS_FILE.exists():
        with open(USERS_FILE, 'r') as f:
            return json.load(f)
    return {}


def save_users(users):
    with open(USERS_FILE, 'w') as f:
        json.dump(users, f, indent=2)


def login_required(f):
    def decorated(*args, **kwargs):
        if 'user_email' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    decorated.__name__ = f.__name__
    return decorated


def build_employee_payload(form_data: dict[str, str]) -> str:
    all_details = {
        "employee_name": form_data["employee_name"].strip(),
        "email": form_data["email"].strip(),
        "employee_id": form_data["employee_id"].strip(),
        "role": form_data["role"].strip(),
        "phone_number": form_data["phone_number"].strip(),
        "designation": form_data["designation"].strip(),
    }
    name_designation = {
        "employee_name": form_data["employee_name"].strip(),
        "designation": form_data["designation"].strip(),
    }

    return "\n\n".join(
        [
            "1. Show all detail",
            json.dumps(all_details, indent=2),
            "2. Show only name and designation",
            json.dumps(name_designation, indent=2),
        ]
    )


def create_qr_code(payload: str) -> str:
    file_name = f"{uuid.uuid4().hex}.png"
    file_path = QR_OUTPUT_DIR / file_name

    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(payload)
    qr.make(fit=True)

    image = qr.make_image(fill_color="black", back_color="white")
    image.save(file_path)

    return file_name


def delete_qr_code(file_name: str) -> None:
    if not file_name:
        return

    file_path = QR_OUTPUT_DIR / file_name
    if file_path.exists():
        try:
            file_path.unlink()
        except PermissionError:
            pass


@app.route("/", methods=["GET"])
def index():
    if 'user_email' in session:
        return redirect(url_for('admin'))
    return redirect(url_for('login'))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")
        users = load_users()
        if email in users and check_password_hash(users[email]["password_hash"], password):
            session["user_email"] = email
            return redirect(url_for('admin'))
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        employee_name = request.form.get("employee_name")
        employee_id = request.form.get("employee_id")
        email = request.form.get("email")
        phone_number = request.form.get("phone_number")
        designation = request.form.get("designation")
        role = request.form.get("role")
        password = request.form.get("password")

        if not all([employee_name, employee_id, email, phone_number, designation, role, password]):
            flash("All fields are required.", "error")
            return render_template("register.html")

        users = load_users()
        if email in users:
            flash("Email already registered.", "error")
            return render_template("register.html")

        user_data = {
            "employee_name": employee_name,
            "employee_id": employee_id,
            "email": email,
            "phone_number": phone_number,
            "designation": designation,
            "role": role,
            "password_hash": generate_password_hash(password)
        }
        users[email] = user_data
        save_users(users)
        flash("Registration successful! You can now login.", "success")
        return redirect(url_for('login'))

    return render_template("register.html")


@app.route("/admin", methods=["GET", "POST"])
@login_required
def admin():
    form_values = {
        "employee_name": "",
        "email": "",
        "employee_id": "",
        "role": "",
        "phone_number": "",
        "designation": "",
    }
    qr_code_url = None
    current_qr_file = ""
    editing_enabled = True
    qr_locked = False

    saved_state = session.get("qr_state")
    if saved_state:
        form_values = saved_state.get("form_values", form_values)
        current_qr_file = saved_state.get("current_qr_file", "")
        editing_enabled = saved_state.get("editing_enabled", True)
        qr_locked = saved_state.get("qr_locked", False)

        if current_qr_file:
            qr_code_url = url_for("static", filename=f"qrcodes/{current_qr_file}")

    if request.method == "POST":
        form_values = {
            key: request.form.get(key, "")
            for key in form_values
        }
        current_qr_file = request.form.get("current_qr_file", "")
        action = request.form.get("action", "generate")

        if action == "reset":
            delete_qr_code(current_qr_file)
            form_values = {k: "" for k in form_values}
            current_qr_file = ""
            qr_code_url = None
            editing_enabled = True
            qr_locked = False
            session.pop("qr_state", None)
        elif action == "lock":
            delete_qr_code(current_qr_file)
            current_qr_file = create_qr_code("QR is not Found.")
            qr_code_url = url_for("static", filename=f"qrcodes/{current_qr_file}")
            editing_enabled = False
            qr_locked = True
        else:
            delete_qr_code(current_qr_file)
            current_qr_file = create_qr_code(build_employee_payload(form_values))
            qr_code_url = url_for("static", filename=f"qrcodes/{current_qr_file}")
            editing_enabled = False
            qr_locked = False

        if action != "reset":
            session["qr_state"] = {
                "form_values": form_values,
                "current_qr_file": current_qr_file,
                "editing_enabled": editing_enabled,
                "qr_locked": qr_locked,
            }

    users = load_users()
    qr_files = [f for f in os.listdir(QR_OUTPUT_DIR) if f.endswith('.png')]
    qr_count = len(qr_files)
    user_count = len(users)
    recent_qrs = sorted(qr_files)[-5:] if qr_files else []
    return render_template(
        "admin.html",
        form_values=form_values,
        qr_code_url=qr_code_url,
        current_qr_file=current_qr_file,
        editing_enabled=editing_enabled,
        qr_locked=qr_locked,
        qr_count=qr_count,
        user_count=user_count,
        recent_qrs=recent_qrs,
    )


@app.route("/logout")
def logout():
    session.pop("user_email", None)
    session.pop("qr_state", None)
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)


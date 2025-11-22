from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from datetime import datetime
import sqlite3
import os

app = Flask(__name__)
app.secret_key = 'secret123'

# Database file
DATABASE = os.path.join(os.path.dirname(__file__), 'busreserve.db')

# Admin credentials (kept simple for demo)
ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'password'


# -------------------------
# Database helpers
# -------------------------
def get_db():
    if 'db' not in g:
        conn = sqlite3.connect(DATABASE, detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    """Create tables if they don't exist."""
    db = sqlite3.connect(DATABASE)
    cur = db.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS buses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bus_type TEXT NOT NULL,
        destination TEXT NOT NULL,
        seats INTEGER NOT NULL,
        price REAL NOT NULL,
        booked_seats INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bus_id INTEGER NOT NULL,
        bus_type TEXT NOT NULL,
        destination TEXT NOT NULL,
        price REAL NOT NULL,
        passenger_name TEXT NOT NULL,
        payment_method TEXT,
        date TEXT NOT NULL,
        confirmed INTEGER NOT NULL DEFAULT 0,
        rejected INTEGER NOT NULL DEFAULT 0,
        approved_at TEXT,
        rejected_at TEXT,
        FOREIGN KEY(bus_id) REFERENCES buses(id)
    );

    CREATE TABLE IF NOT EXISTS feedbacks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message TEXT NOT NULL,
        name TEXT NOT NULL,
        date TEXT NOT NULL
    );
    """)
    db.commit()
    db.close()


def row_to_dict(row):
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def parse_booking_row(row):
    """Convert sqlite row to dict and parse ISO dates to datetime where appropriate."""
    if row is None:
        return None
    b = row_to_dict(row)
    # parse date strings to datetime objects for template compatibility
    for key in ('date', 'approved_at', 'rejected_at'):
        if b.get(key):
            try:
                b[key] = datetime.fromisoformat(b[key])
            except Exception:
                # keep as-is if parsing fails
                pass
    # convert confirmation/rejection flags to booleans
    b['confirmed'] = bool(b.get('confirmed'))
    b['rejected'] = bool(b.get('rejected'))
    return b


# Initialize DB on startup if missing
if not os.path.exists(DATABASE):
    init_db()


# -------------------------
# Simple data access layer
# -------------------------
def add_user(name, email, password):
    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
            (name, email, password)
        )
        db.commit()
        return True, None
    except sqlite3.IntegrityError as e:
        return False, "Email already registered."


def get_user_by_email(email):
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    return row_to_dict(row)


def add_bus_to_db(bus_type, destination, seats, price):
    db = get_db()
    cur = db.execute(
        "INSERT INTO buses (bus_type, destination, seats, price, booked_seats) VALUES (?, ?, ?, ?, ?)",
        (bus_type, destination, seats, price, 0)
    )
    db.commit()
    return cur.lastrowid


def get_all_buses():
    db = get_db()
    rows = db.execute("SELECT * FROM buses ORDER BY id DESC").fetchall()
    return [row_to_dict(r) for r in rows]


def get_available_buses():
    db = get_db()
    rows = db.execute("SELECT * FROM buses WHERE booked_seats < seats ORDER BY id DESC").fetchall()
    return [row_to_dict(r) for r in rows]


def get_bus(bus_id):
    db = get_db()
    row = db.execute("SELECT * FROM buses WHERE id = ?", (bus_id,)).fetchone()
    return row_to_dict(row)


def add_booking(bus_id, bus_type, destination, price, passenger_name, payment_method):
    db = get_db()
    now = datetime.now().isoformat()
    cur = db.execute(
        "INSERT INTO bookings (bus_id, bus_type, destination, price, passenger_name, payment_method, date) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (bus_id, bus_type, destination, price, passenger_name, payment_method, now)
    )
    db.commit()
    return cur.lastrowid


def get_booking(booking_id):
    db = get_db()
    row = db.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    return parse_booking_row(row)


def get_all_bookings():
    db = get_db()
    rows = db.execute("SELECT * FROM bookings ORDER BY id DESC").fetchall()
    return [parse_booking_row(r) for r in rows]


def get_bookings_for_passenger(name):
    db = get_db()
    rows = db.execute("SELECT * FROM bookings WHERE passenger_name = ? ORDER BY id DESC", (name,)).fetchall()
    return [parse_booking_row(r) for r in rows]


def add_feedback(message, name):
    db = get_db()
    now = datetime.now().isoformat()
    db.execute("INSERT INTO feedbacks (message, name, date) VALUES (?, ?, ?)", (message, name, now))
    db.commit()


def get_feedbacks_for_user(name):
    db = get_db()
    rows = db.execute("SELECT * FROM feedbacks WHERE name = ? ORDER BY id DESC", (name,)).fetchall()
    return [row_to_dict(r) for r in rows]


def get_all_feedbacks():
    db = get_db()
    rows = db.execute("SELECT * FROM feedbacks ORDER BY id DESC").fetchall()
    return [row_to_dict(r) for r in rows]


# -------------------------
# Domain helpers (transactions)
# -------------------------
def confirm_booking_tx(booking_id):
    """Confirm booking and increment bus booked seats in a transaction."""
    db = get_db()
    cur = db.cursor()
    try:
        cur.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,))
        row = cur.fetchone()
        if not row:
            return False, 'Booking not found.'

        booking = parse_booking_row(row)
        if booking.get('confirmed'):
            return False, 'Booking already confirmed.'
        if booking.get('rejected'):
            return False, 'Booking already rejected.'

        cur.execute("SELECT seats, booked_seats FROM buses WHERE id = ?", (booking['bus_id'],))
        bus_row = cur.fetchone()
        if not bus_row:
            return False, 'Associated bus not found.'
        seats = bus_row['seats']
        booked = bus_row['booked_seats']
        if booked >= seats:
            return False, 'Cannot confirm—bus is already full.'

        # update booking and bus atomically
        now = datetime.now().isoformat()
        cur.execute("UPDATE bookings SET confirmed = 1, approved_at = ? WHERE id = ?", (now, booking_id))
        cur.execute("UPDATE buses SET booked_seats = booked_seats + 1 WHERE id = ?", (booking['bus_id'],))
        db.commit()
        return True, 'Booking confirmed.'
    except Exception as e:
        db.rollback()
        return False, f'Error confirming booking: {e}'


def reject_booking_tx(booking_id):
    db = get_db()
    try:
        cur = db.cursor()
        cur.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,))
        row = cur.fetchone()
        if not row:
            return False, 'Booking not found.'
        booking = parse_booking_row(row)
        if booking.get('rejected'):
            return False, 'Booking already rejected.'
        if booking.get('confirmed'):
            return False, 'Booking already confirmed.'

        now = datetime.now().isoformat()
        cur.execute("UPDATE bookings SET rejected = 1, rejected_at = ? WHERE id = ?", (now, booking_id))
        db.commit()
        return True, 'Booking rejected.'
    except Exception as e:
        db.rollback()
        return False, f'Error rejecting booking: {e}'


# ------------------------------------------
# LANDING PAGE
# ------------------------------------------
@app.route('/')
def landing():
    return render_template('landing.html', current_year=datetime.now().year)


# ------------------------------------------
# CUSTOMER REGISTRATION
# ------------------------------------------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')

        if not (name and email and password):
            flash('All fields are required.', 'danger')
        else:
            ok, msg = add_user(name, email, password)
            if ok:
                flash('Registration successful! You can now log in.', 'success')
                return redirect(url_for('login'))
            else:
                flash(msg or 'Registration failed.', 'warning')
    return render_template('register.html')


# ------------------------------------------
# CUSTOMER LOGIN
# ------------------------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = get_user_by_email(email)
        if user and user['password'] == password:
            session['customer_name'] = user['name']
            session['customer_email'] = user['email']
            flash(f'Welcome back, {user["name"]}!', 'success')
            return redirect(url_for('profile'))
        else:
            flash('Invalid email or password.', 'danger')
    return render_template('login.html')


# ------------------------------------------
# ADMIN LOGIN
# ------------------------------------------
@app.route('/admin', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['admin_logged_in'] = True
            flash('Admin logged in', 'success')
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid credentials', 'danger')
    return render_template('admin_login.html')


# ------------------------------------------
# ADMIN DASHBOARD
# ------------------------------------------
@app.route('/admin/dashboard', methods=['GET', 'POST'])
def admin_dashboard():
    if not session.get('admin_logged_in'):
        return redirect(url_for('admin_login'))

    # Adding new bus from admin dashboard
    if request.method == 'POST' and request.form.get('_action') == 'add_bus':
        bus_type = request.form.get('bus_type')
        destination = request.form.get('destination')
        seats = request.form.get('seats')
        price = request.form.get('price')

        if not (bus_type and destination and seats and price):
            flash('All fields are required.', 'danger')
        else:
            try:
                seats_i = int(seats)
                price_f = float(price)
                add_bus_to_db(bus_type, destination, seats_i, price_f)
                flash('Bus added successfully!', 'success')
            except ValueError:
                flash('Seats must be an integer and price must be a number.', 'danger')

    # compute aggregates for the dashboard
    buses = get_all_buses()
    bookings = get_all_bookings()
    total_buses = len(buses)
    total_bookings = len(bookings)
    total_revenue = sum(b['price'] for b in bookings if b.get('confirmed'))
    pending_count = sum(1 for b in bookings if not b.get('confirmed') and not b.get('rejected'))

    return render_template(
        'admin_dashboard.html',
        buses=buses,
        bookings=bookings,
        total_buses=total_buses,
        total_bookings=total_bookings,
        total_revenue=total_revenue,
        pending_count=pending_count
    )


# ------------------------------------------
# ADMIN LOGOUT (supports POST; GET allowed for convenience)
# ------------------------------------------
@app.route('/admin/logout', methods=['POST', 'GET'])
def admin_logout():
    session.pop('admin_logged_in', None)
    flash('Logged out successfully.', 'info')
    return redirect(url_for('admin_login'))


# ------------------------------------------
# BOOKING PAGE (CUSTOMER)
# ------------------------------------------
@app.route('/book')
def book():
    if 'customer_name' not in session:
        flash('Please log in to book a seat.', 'warning')
        return redirect(url_for('login'))

    available_buses = get_available_buses()
    return render_template('booking.html', buses=available_buses)


@app.route('/book/confirm/<int:bus_id>', methods=['GET', 'POST'])
def confirm_booking(bus_id):
    if 'customer_name' not in session:
        flash('Please log in to continue booking.', 'warning')
        return redirect(url_for('login'))

    bus = get_bus(bus_id)
    if not bus:
        flash('Bus not found.', 'danger')
        return redirect(url_for('book'))
    if bus['booked_seats'] >= bus['seats']:
        flash('This bus is fully booked.', 'warning')
        return redirect(url_for('book'))

    if request.method == 'POST':
        passenger_name = session['customer_name']
        payment_method = request.form.get('payment')

        if not payment_method:
            flash('Please select a payment method.', 'danger')
        else:
            add_booking(bus_id, bus['bus_type'], bus['destination'], bus['price'], passenger_name, payment_method)
            flash('Booking placed! Awaiting admin confirmation.', 'success')
            return redirect(url_for('profile'))

    return render_template('confirm_booking.html', bus=bus)


# ------------------------------------------
# ADMIN: approve/reject bookings (POST)
# ------------------------------------------
@app.route('/admin/approve_booking/<int:booking_id>', methods=['POST'])
def admin_approve_booking(booking_id):
    if not session.get('admin_logged_in'):
        flash('You must be logged in as admin to approve bookings.', 'danger')
        return redirect(url_for('admin_login'))

    success, msg = confirm_booking_tx(booking_id)
    flash(msg, 'success' if success else 'danger')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/reject_booking/<int:booking_id>', methods=['POST'])
def admin_reject_booking(booking_id):
    if not session.get('admin_logged_in'):
        flash('You must be logged in as admin to reject bookings.', 'danger')
        return redirect(url_for('admin_login'))

    success, msg = reject_booking_tx(booking_id)
    flash(msg, 'success' if success else 'warning')
    return redirect(url_for('admin_dashboard'))


# ------------------------------------------
# ADMIN CONFIRM BOOKING (GET compatibility)
# ------------------------------------------
@app.route('/admin/confirm_booking/<int:booking_id>')
def admin_confirm_booking(booking_id):
    if not session.get('admin_logged_in'):
        flash('You must be logged in as admin to confirm bookings.', 'danger')
        return redirect(url_for('admin_login'))

    success, msg = confirm_booking_tx(booking_id)
    flash(msg, 'success' if success else 'danger')
    return redirect(url_for('admin_dashboard'))


# ------------------------------------------
# ADMIN SETTINGS
# ------------------------------------------
@app.route("/admin/settings", methods=["GET", "POST"])
def admin_settings():
    if not session.get('admin_logged_in'):
        flash('Please log in as admin.', 'warning')
        return redirect(url_for('admin_login'))

    if request.method == "POST":
        flash("Settings updated!", "success")
    return render_template("admin_settings.html")


# ------------------------------------------
# CUSTOMER PROFILE + FEEDBACK
# ------------------------------------------
@app.route('/profile', methods=['GET', 'POST'])
def profile():
    customer_name = session.get('customer_name')
    customer_email = session.get('customer_email')

    if not customer_name:
        flash('Please log in first.', 'warning')
        return redirect(url_for('login'))

    if request.method == 'POST':
        message = request.form.get('feedback')
        if message:
            add_feedback(message, customer_name)
            flash('Thank you for your feedback!', 'success')
            return redirect(url_for('profile'))

    user_bookings = get_bookings_for_passenger(customer_name)
    user_feedbacks = get_feedbacks_for_user(customer_name)

    return render_template(
        'profile.html',
        customer={'name': customer_name, 'email': customer_email},
        bookings=user_bookings,
        feedbacks=user_feedbacks,
        current_year=datetime.now().year
    )


# ------------------------------------------
# CUSTOMER LOGOUT
# ------------------------------------------
@app.route('/logout')
def logout():
    session.clear()
    flash('You have logged out successfully.', 'info')
    return redirect(url_for('landing'))


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
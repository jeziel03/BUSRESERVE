from flask import Flask, render_template, request, redirect, url_for, session, flash
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'secret123'

buses = []
bookings = []
feedbacks = []
users = []  # store registered users as dicts

ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'password'

# ------------------------------------------
# LANDING PAGE
# ------------------------------------------
@app.route('/')
def landing():
    return render_template('landing.html')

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
        elif any(u['email'] == email for u in users):
            flash('Email already registered.', 'warning')
        else:
            users.append({'name': name, 'email': email, 'password': password})
            flash('Registration successful! You can now log in.', 'success')
            return redirect(url_for('login'))

    return render_template('register.html')

# ------------------------------------------
# CUSTOMER LOGIN
# ------------------------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = next((u for u in users if u['email'] == email and u['password'] == password), None)

        if user:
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
    if request.method == 'POST':
        bus_type = request.form.get('bus_type')
        destination = request.form.get('destination')
        seats = request.form.get('seats')
        price = request.form.get('price')

        if not (bus_type and destination and seats and price):
            flash('All fields are required.', 'danger')
        else:
            try:
                seats = int(seats)
                price = float(price)
                bus_id = len(buses) + 1
                buses.append({
                    'id': bus_id,
                    'bus_type': bus_type,
                    'destination': destination,
                    'seats': seats,
                    'price': price,
                    'booked_seats': 0
                })
                flash('Bus added successfully!', 'success')
            except ValueError:
                flash('Seats must be an integer and price must be a number.', 'danger')

    return render_template('admin_dashboard.html', buses=buses, bookings=bookings)

# ------------------------------------------
# ADMIN LOGOUT
# ------------------------------------------
@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_logged_in', None)
    flash('Logged out successfully.', 'info')
    return redirect(url_for('landing'))

# ------------------------------------------
# BOOKING PAGE (CUSTOMER)
# ------------------------------------------
@app.route('/book')
def book():
    if 'customer_name' not in session:
        flash('Please log in to book a seat.', 'warning')
        return redirect(url_for('login'))

    available_buses = [bus for bus in buses if bus['booked_seats'] < bus['seats']]
    return render_template('booking.html', buses=available_buses)

@app.route('/book/confirm/<int:bus_id>', methods=['GET', 'POST'])
def confirm_booking(bus_id):
    if 'customer_name' not in session:
        flash('Please log in to continue booking.', 'warning')
        return redirect(url_for('login'))

    bus = next((b for b in buses if b['id'] == bus_id), None)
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
            booking = {
                'id': len(bookings) + 1,
                'bus_id': bus_id,
                'bus_type': bus['bus_type'],
                'destination': bus['destination'],
                'price': bus['price'],
                'passenger_name': passenger_name,
                'payment_method': payment_method,
                'date': datetime.now(),
                'confirmed': False
            }
            bookings.append(booking)
            flash('Booking placed! Awaiting admin confirmation.', 'success')
            return redirect(url_for('profile'))

    return render_template('confirm_booking.html', bus=bus)

# ------------------------------------------
# ADMIN CONFIRM BOOKING
# ------------------------------------------
@app.route('/admin/confirm_booking/<int:booking_id>')
def admin_confirm_booking(booking_id):
    if not session.get('admin_logged_in'):
        flash('You must be logged in as admin to confirm bookings.', 'danger')
        return redirect(url_for('admin_login'))

    for booking in bookings:
        if booking['id'] == booking_id:
            if not booking['confirmed']:
                booking['confirmed'] = True
                # update booked seats count
                for bus in buses:
                    if bus['id'] == booking['bus_id']:
                        bus['booked_seats'] += 1
                        break
                flash(f"Booking #{booking_id} confirmed successfully!", "success")
            break
    else:
        flash('Booking not found.', 'warning')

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
            feedbacks.append({
                'message': message,
                'name': customer_name,
                'date': datetime.now()
            })
            flash('Thank you for your feedback!', 'success')
            return redirect(url_for('profile'))

    user_bookings = [b for b in bookings if b['passenger_name'] == customer_name]
    user_feedbacks = [f for f in feedbacks if f['name'] == customer_name]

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
    app.run(debug=True)

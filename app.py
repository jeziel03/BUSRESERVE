from flask import Flask, render_template, request, redirect, url_for, session, flash

app = Flask(__name__)
app.secret_key = 'secret123'

# In-memory storage
buses = []
bookings = []

ADMIN_USERNAME = 'admin'
ADMIN_PASSWORD = 'password'

@app.route('/')
def landing():
    return render_template('landing.html')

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

@app.route('/admin/dashboard', methods=['GET', 'POST'])
def admin_dashboard():
    if not session.get('admin_logged_in'):
        return redirect(url_for('admin_login'))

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

@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_logged_in', None)
    flash('Logged out successfully.', 'info')
    return redirect(url_for('landing'))

@app.route('/book')
def book():
    available_buses = [bus for bus in buses if bus['booked_seats'] < bus['seats']]
    return render_template('booking.html', buses=available_buses)

@app.route('/book/confirm/<int:bus_id>', methods=['GET', 'POST'])
def confirm_booking(bus_id):
    bus = next((b for b in buses if b['id'] == bus_id), None)
    if not bus:
        flash('Bus not found.', 'danger')
        return redirect(url_for('book'))
    if bus['booked_seats'] >= bus['seats']:
        flash('This bus is fully booked.', 'warning')
        return redirect(url_for('book'))

    if request.method == 'POST':
        passenger_name = request.form.get('name')
        payment_method = request.form.get('payment')

        if not passenger_name or not payment_method:
            flash('Please fill all the fields.', 'danger')
        else:
            bookings.append({
                'bus_id': bus_id,
                'bus_type': bus['bus_type'],
                'destination': bus['destination'],
                'price': bus['price'],
                'passenger_name': passenger_name,
                'payment_method': payment_method
            })
            bus['booked_seats'] += 1
            flash('Booking confirmed! Thank you.', 'success')
            return redirect(url_for('landing'))

    return render_template('confirm_booking.html', bus=bus)

if __name__ == '__main__':
    app.run(debug=True)

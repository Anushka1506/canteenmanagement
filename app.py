from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql.connector

app = Flask(__name__)
app.secret_key = 'mitcanteen2024'

db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': 'mysqlroot',
    'database': 'canteen'
}

def get_db():
    return mysql.connector.connect(**db_config)


# ─── HOME ─────────────────────────────────────────────────
@app.route('/')
def index():
    return render_template('index.html')


# ─── REGISTER ─────────────────────────────────────────────
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name     = request.form.get('name')
        email    = request.form.get('email')
        phone    = request.form.get('phone')
        password = request.form.get('password')

        conn   = get_db()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT * FROM User WHERE email = %s", (email,))
        existing = cursor.fetchone()
        if existing:
            flash('Email already registered. Please login.', 'error')
            cursor.close()
            conn.close()
            return redirect(url_for('register'))

        cursor.execute(
            "INSERT INTO User (name, email, phone, role, password) VALUES (%s, %s, %s, %s, %s)",
            (name, email, phone, 'customer', password)
        )
        conn.commit()
        cursor.close()
        conn.close()
        flash('Account created! Please login.', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')


# ─── LOGIN ────────────────────────────────────────────────
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email    = request.form.get('email')
        password = request.form.get('password')

        conn   = get_db()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM User WHERE email = %s AND password = %s", (email, password))
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        if user:
            session['user_id']   = user['user_id']
            session['user_name'] = user['name']
            session['cart']      = {}
            return redirect(url_for('menu'))
        else:
            flash('Invalid email or password.', 'error')
            return redirect(url_for('login'))

    return render_template('login.html')


# ─── LOGOUT ───────────────────────────────────────────────
@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


# ─── MENU ─────────────────────────────────────────────────
@app.route('/menu')
def menu():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn   = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM Menu_Item WHERE is_available = TRUE")
    items = cursor.fetchall()
    cursor.close()
    conn.close()

    cart       = session.get('cart', {})
    cart_count = sum(cart.values())
    return render_template('menu.html', items=items, cart_count=cart_count)


# ─── ADD TO CART ──────────────────────────────────────────
@app.route('/add_to_cart', methods=['POST'])
def add_to_cart():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    item_id  = request.form.get('item_id')
    quantity = int(request.form.get('quantity', 1))

    cart = session.get('cart', {})
    cart[item_id] = cart.get(item_id, 0) + quantity
    session['cart'] = cart
    session.modified = True

    flash('Item added to cart!', 'success')
    return redirect(url_for('menu'))


# ─── VIEW CART ────────────────────────────────────────────
@app.route('/cart')
def cart():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    cart = session.get('cart', {})
    if not cart:
        return render_template('cart.html', items=[], total=0)

    conn   = get_db()
    cursor = conn.cursor(dictionary=True)

    cart_items = []
    total = 0
    for item_id, qty in cart.items():
        cursor.execute("SELECT * FROM Menu_Item WHERE item_id = %s", (item_id,))
        item = cursor.fetchone()
        if item:
            subtotal = float(item['price']) * qty
            total   += subtotal
            cart_items.append({
                'item_id':   item['item_id'],
                'item_name': item['item_name'],
                'price':     item['price'],
                'quantity':  qty,
                'subtotal':  subtotal
            })

    cursor.close()
    conn.close()
    return render_template('cart.html', items=cart_items, total=round(total, 2))


# ─── REMOVE FROM CART ─────────────────────────────────────
@app.route('/remove_from_cart/<item_id>')
def remove_from_cart(item_id):
    cart = session.get('cart', {})
    if item_id in cart:
        del cart[item_id]
        session['cart'] = cart
        session.modified = True
    return redirect(url_for('cart'))


# ─── PAYMENT PAGE ─────────────────────────────────────────
@app.route('/payment')
def payment():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    cart = session.get('cart', {})
    if not cart:
        return redirect(url_for('cart'))

    conn   = get_db()
    cursor = conn.cursor(dictionary=True)

    total = 0
    for item_id, qty in cart.items():
        cursor.execute("SELECT price FROM Menu_Item WHERE item_id = %s", (item_id,))
        item   = cursor.fetchone()
        total += float(item['price']) * qty

    cursor.close()
    conn.close()
    return render_template('payment.html', total=round(total, 2))


# ─── PLACE ORDER (after payment) ──────────────────────────
@app.route('/place_order', methods=['POST'])
def place_order():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    payment_mode = request.form.get('payment_mode', 'Cash')
    user_id      = session['user_id']
    cart         = session.get('cart', {})

    if not cart:
        return redirect(url_for('cart'))

    conn   = get_db()
    cursor = conn.cursor(dictionary=True)

    total = 0
    cart_items = []
    for item_id, qty in cart.items():
        cursor.execute("SELECT * FROM Menu_Item WHERE item_id = %s", (item_id,))
        item     = cursor.fetchone()
        subtotal = float(item['price']) * qty
        total   += subtotal
        cart_items.append((item_id, qty, float(item['price']), subtotal))

    cursor.execute(
        "INSERT INTO Orders (user_id, status, total_amount, payment_mode) VALUES (%s, %s, %s, %s)",
        (user_id, 'Pending', round(total, 2), payment_mode)
    )
    order_id = cursor.lastrowid

    for item_id, qty, unit_price, subtotal in cart_items:
        cursor.execute(
            "INSERT INTO Order_Item (order_id, item_id, quantity, unit_price, subtotal) VALUES (%s, %s, %s, %s, %s)",
            (order_id, item_id, qty, unit_price, subtotal)
        )

    cursor.execute(
        "INSERT INTO Payment (order_id, user_id, amount, payment_mode, payment_status) VALUES (%s, %s, %s, %s, %s)",
        (order_id, user_id, round(total, 2), payment_mode, 'Success')
    )

    conn.commit()
    cursor.close()
    conn.close()

    session['cart'] = {}
    session.modified = True

    return redirect(url_for('success', order_id=order_id, total=round(total, 2), payment_mode=payment_mode))


# ─── SUCCESS ──────────────────────────────────────────────
@app.route('/success/<int:order_id>')
def success(order_id):
    total        = request.args.get('total', 0)
    payment_mode = request.args.get('payment_mode', 'Cash')
    return render_template('success.html', order_id=order_id, total=total, payment_mode=payment_mode)


# ─── MY ORDERS ────────────────────────────────────────────
@app.route('/my_orders')
def my_orders():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn   = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT * FROM Orders WHERE user_id = %s ORDER BY order_date DESC",
        (session['user_id'],)
    )
    orders = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('my_orders.html', orders=orders)


# ─── CANCEL ORDER ─────────────────────────────────────────
@app.route('/cancel_order/<int:order_id>')
def cancel_order(order_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn   = get_db()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM Orders WHERE order_id = %s AND user_id = %s", (order_id, session['user_id']))
    order = cursor.fetchone()

    if order and order['status'] == 'Pending':
        cursor.execute("UPDATE Orders SET status = 'Cancelled' WHERE order_id = %s", (order_id,))
        conn.commit()
        flash('Order cancelled successfully. Refund will be processed.', 'success')
    else:
        flash('Order cannot be cancelled.', 'error')

    cursor.close()
    conn.close()
    return redirect(url_for('my_orders'))


if __name__ == '__main__':
    app.run(debug=True)
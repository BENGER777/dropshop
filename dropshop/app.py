# DROP SHOP - Гибрид магазина и соцсети
from flask import Flask, render_template, request, redirect, session, jsonify
import sqlite3
import hashlib
from datetime import datetime, timedelta
import threading
import time

app = Flask(__name__)
app.secret_key = 'dropshop_secret_key_2024'

def get_db():
    conn = sqlite3.connect('dropshop.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            points INTEGER DEFAULT 0,
            role TEXT DEFAULT 'user',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            price REAL NOT NULL,
            stock INTEGER DEFAULT 0,
            description TEXT,
            image_url TEXT
        );
        CREATE TABLE IF NOT EXISTS group_buys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            initiator_user_id INTEGER NOT NULL,
            current_discount REAL DEFAULT 0,
            participants_count INTEGER DEFAULT 1,
            max_participants INTEGER DEFAULT 6,
            status TEXT DEFAULT 'active',
            expires_at TIMESTAMP,
            FOREIGN KEY (product_id) REFERENCES products (id)
        );
        CREATE TABLE IF NOT EXISTS group_buy_participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_buy_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            FOREIGN KEY (group_buy_id) REFERENCES group_buys (id)
        );
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            group_buy_id INTEGER,
            final_price REAL NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            image_url TEXT,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS bonus_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    ''')
    # Добавляем товары по умолчанию
    c.execute("SELECT COUNT(*) FROM products")
    if c.fetchone()[0] == 0:
        products = [
            ('Nike Air Force 1 Original', 'original', 12990, 5, 'Культовые кроссовки Nike. 100% оригинал.'),
            ('Nike Air Force 1 Replica AAA', 'replica', 4990, 20, 'Точная копия премиум качества. Все материалы как в оригинале.'),
            ('Balenciaga Hoodie Original', 'original', 89990, 2, 'Худи Balenciaga из новой коллекции.'),
            ('Balenciaga Hoodie Replica 1:1', 'replica', 8990, 15, 'Реальное качество 1:1. Не отличить от оригинала.'),
            ('Jordan 4 Retro Original', 'original', 24990, 3, 'Air Jordan 4 Retro. Оригинал из США.'),
            ('Jordan 4 Retro Replica Box', 'replica', 7490, 25, 'Реа-а-ально крутое качество. Полная комплектация с коробкой.'),
            ('Essentials Hoodie Original', 'original', 15990, 4, 'Fear of God Essentials. Оригинал с тегами.'),
            ('Essentials Hoodie Replica Premium', 'replica', 3990, 30, 'Неотличим от оригинала. Все бирки, упаковка.')
        ]
        for p in products:
            c.execute("INSERT INTO products (name, type, price, stock, description) VALUES (?, ?, ?, ?, ?)", p)
    
    # Создаём админа
    admin_hash = hashlib.sha256("admin123".encode()).hexdigest()
    c.execute("INSERT OR IGNORE INTO users (username, password_hash, role, points) VALUES (?, ?, 'admin', 1000)", 
              ('admin', admin_hash))
    conn.commit()
    conn.close()

init_db()

def get_discount(participants):
    discounts = {1: 0, 2: 2, 3: 4, 4: 6, 5: 8, 6: 10}
    return discounts.get(participants, 10)

def check_expired_groups():
    while True:
        time.sleep(60)
        conn = get_db()
        c = conn.cursor()
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        expired = c.execute("SELECT * FROM group_buys WHERE status='active' AND expires_at <= ?", (now,)).fetchall()
        for gb in expired:
            discount = get_discount(gb['participants_count'])
            final_price = round(c.execute("SELECT price FROM products WHERE id=?", (gb['product_id'],)).fetchone()[0] * (1 - discount/100))
            participants = c.execute("SELECT user_id FROM group_buy_participants WHERE group_buy_id=?", (gb['id'],)).fetchall()
            c.execute("UPDATE group_buys SET status='completed', current_discount=? WHERE id=?", (discount, gb['id']))
            for p in participants:
                c.execute("INSERT INTO orders (user_id, product_id, group_buy_id, final_price, status) VALUES (?, ?, ?, ?, 'completed')",
                         (p['user_id'], gb['product_id'], gb['id'], final_price))
                c.execute("INSERT INTO bonus_transactions (user_id, amount, description) VALUES (?, ?, 'Бонус за групповую покупку')",
                         (p['user_id'], int(final_price * 0.01)))
                c.execute("UPDATE users SET points = points + ? WHERE id = ?", (int(final_price * 0.01), p['user_id']))
        conn.commit()
        conn.close()

threading.Thread(target=check_expired_groups, daemon=True).start()

@app.route('/')
def index():
    conn = get_db()
    posts = conn.execute("""
        SELECT posts.*, users.username 
        FROM posts JOIN users ON posts.user_id = users.id 
        ORDER BY posts.created_at DESC LIMIT 20
    """).fetchall()
    products = conn.execute("SELECT * FROM products ORDER BY RANDOM() LIMIT 4").fetchall()
    group_buys = conn.execute("""
        SELECT group_buys.*, products.name, products.image_url, products.price 
        FROM group_buys JOIN products ON group_buys.product_id = products.id 
        WHERE group_buys.status='active' ORDER BY group_buys.expires_at LIMIT 5
    """).fetchall()
    conn.close()
    return render_template('index.html', posts=posts, products=products, group_buys=group_buys)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        conn = get_db()
        try:
            conn.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (username, password_hash))
            conn.commit()
            conn.close()
            return redirect('/login')
        except:
            conn.close()
            return "Пользователь уже существует"
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE username=? AND password_hash=?", 
                           (username, password_hash)).fetchone()
        conn.close()
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect('/')
        return "Неверный логин или пароль"
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')

@app.route('/shop')
def shop():
    filter_type = request.args.get('type', 'all')
    conn = get_db()
    if filter_type != 'all':
        products = conn.execute("SELECT * FROM products WHERE type=?", (filter_type,)).fetchall()
    else:
        products = conn.execute("SELECT * FROM products").fetchall()
    conn.close()
    return render_template('shop.html', products=products, current_filter=filter_type)

@app.route('/product/<int:id>')
def product(id):
    conn = get_db()
    product = conn.execute("SELECT * FROM products WHERE id=?", (id,)).fetchone()
    active_gb = conn.execute("SELECT * FROM group_buys WHERE product_id=? AND status='active'", (id,)).fetchall()
    conn.close()
    return render_template('product.html', product=product, active_gb=active_gb)

@app.route('/start_group_buy/<int:product_id>')
def start_group_buy(product_id):
    if 'user_id' not in session:
        return redirect('/login')
    conn = get_db()
    expires_at = (datetime.now() + timedelta(hours=24)).strftime('%Y-%m-%d %H:%M:%S')
    c = conn.cursor()
    c.execute("INSERT INTO group_buys (product_id, initiator_user_id, expires_at) VALUES (?, ?, ?)",
             (product_id, session['user_id'], expires_at))
    gb_id = c.lastrowid
    c.execute("INSERT INTO group_buy_participants (group_buy_id, user_id) VALUES (?, ?)",
             (gb_id, session['user_id']))
    conn.commit()
    conn.close()
    return redirect(f'/group_buy/{gb_id}')

@app.route('/join_group_buy/<int:gb_id>')
def join_group_buy(gb_id):
    if 'user_id' not in session:
        return redirect('/login')
    conn = get_db()
    gb = conn.execute("SELECT * FROM group_buys WHERE id=? AND status='active'", (gb_id,)).fetchone()
    if gb and gb['participants_count'] < 6:
        already = conn.execute("SELECT * FROM group_buy_participants WHERE group_buy_id=? AND user_id=?",
                              (gb_id, session['user_id'])).fetchone()
        if not already:
            conn.execute("INSERT INTO group_buy_participants (group_buy_id, user_id) VALUES (?, ?)",
                        (gb_id, session['user_id']))
            conn.execute("UPDATE group_buys SET participants_count = participants_count + 1 WHERE id=?", (gb_id,))
            conn.commit()
    conn.close()
    return redirect(f'/group_buy/{gb_id}')

@app.route('/group_buy/<int:gb_id>')
def group_buy(gb_id):
    conn = get_db()
    gb = conn.execute("""
        SELECT group_buys.*, products.name, products.price, products.image_url 
        FROM group_buys JOIN products ON group_buys.product_id = products.id 
        WHERE group_buys.id=?
    """, (gb_id,)).fetchone()
    participants = conn.execute("""
        SELECT users.username FROM group_buy_participants 
        JOIN users ON group_buy_participants.user_id = users.id 
        WHERE group_buy_id=?
    """, (gb_id,)).fetchall()
    discount = get_discount(gb['participants_count'])
    final_price = round(gb['price'] * (1 - discount/100))
    conn.close()
    return render_template('group_buy.html', gb=gb, participants=participants, 
                         discount=discount, final_price=final_price)

@app.route('/create_post', methods=['GET', 'POST'])
def create_post():
    if 'user_id' not in session:
        return redirect('/login')
    if request.method == 'POST':
        image_url = request.form['image_url']
        description = request.form['description']
        conn = get_db()
        conn.execute("INSERT INTO posts (user_id, image_url, description) VALUES (?, ?, ?)",
                    (session['user_id'], image_url, description))
        conn.commit()
        conn.close()
        return redirect('/')
    return render_template('create_post.html')

@app.route('/profile/<int:user_id>')
def profile(user_id):
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    posts = conn.execute("SELECT * FROM posts WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    orders = conn.execute("SELECT orders.*, products.name FROM orders JOIN products ON orders.product_id = products.id WHERE orders.user_id=?", (user_id,)).fetchall()
    conn.close()
    return render_template('profile.html', user=user, posts=posts, orders=orders)

@app.route('/chat/<int:user_id>', methods=['GET', 'POST'])
def chat(user_id):
    if 'user_id' not in session:
        return redirect('/login')
    conn = get_db()
    if request.method == 'POST':
        content = request.form['content']
        conn.execute("INSERT INTO messages (sender_id, receiver_id, content) VALUES (?, ?, ?)",
                    (session['user_id'], user_id, content))
        conn.commit()
    messages = conn.execute("""
        SELECT messages.*, sender.username as sender_name, receiver.username as receiver_name 
        FROM messages 
        JOIN users as sender ON messages.sender_id = sender.id 
        JOIN users as receiver ON messages.receiver_id = receiver.id 
        WHERE (sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?) 
        ORDER BY messages.created_at
    """, (session['user_id'], user_id, user_id, session['user_id'])).fetchall()
    receiver = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    users = conn.execute("SELECT * FROM users WHERE id != ?", (session['user_id'],)).fetchall()
    conn.close()
    return render_template('chat.html', messages=messages, receiver=receiver, users=users)

@app.route('/admin')
def admin():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect('/login')
    conn = get_db()
    total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    total_orders = conn.execute("SELECT COUNT(*) FROM orders WHERE status='completed'").fetchone()[0]
    total_revenue = conn.execute("SELECT SUM(final_price) FROM orders WHERE status='completed'").fetchone()[0] or 0
    active_gb = conn.execute("SELECT COUNT(*) FROM group_buys WHERE status='active'").fetchone()[0]
    recent_orders = conn.execute("""
        SELECT orders.*, users.username, products.name 
        FROM orders JOIN users ON orders.user_id = users.id 
        JOIN products ON orders.product_id = products.id 
        ORDER BY orders.created_at DESC LIMIT 10
    """).fetchall()
    conn.close()
    return render_template('admin.html', total_users=total_users, total_products=total_products, 
                         total_orders=total_orders, total_revenue=total_revenue, 
                         active_gb=active_gb, recent_orders=recent_orders)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
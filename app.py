from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date  # <--- Crucial Import
import random # Add this line!
import os
import smtplib
import threading
import time
from email.mime.text import MIMEText
from sqlalchemy import inspect, text

app = Flask(__name__)

# --- CONFIGURATION ---
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SECRET_KEY'] = 'thisisasecretkey' 

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# --- DATABASE MODELS ---

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    email = db.Column(db.String(150), nullable=True)
    password = db.Column(db.String(150), nullable=False)
    tasks = db.relationship('Task', backref='author', lazy=True)

class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(200), nullable=False)
    done = db.Column(db.Boolean, default=False)
    reminder_time = db.Column(db.DateTime, nullable=True)
    reminder_sent = db.Column(db.Boolean, default=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def send_email(recipient, subject, body):
    smtp_username = os.environ.get('MAIL_USERNAME')
    smtp_password = os.environ.get('MAIL_PASSWORD')
    smtp_server = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    smtp_port = int(os.environ.get('MAIL_PORT', 587))
    sender = os.environ.get('MAIL_SENDER', smtp_username)

    if smtp_username and smtp_password and recipient and '@' in recipient:
        msg = MIMEText(body)
        msg['Subject'] = subject
        msg['From'] = sender
        msg['To'] = recipient

        try:
            with smtplib.SMTP(smtp_server, smtp_port) as smtp:
                smtp.starttls()
                smtp.login(smtp_username, smtp_password)
                smtp.sendmail(sender, [recipient], msg.as_string())
            print(f"Email reminder sent to {recipient}")
            return True
        except Exception as e:
            print(f"Email send failed: {e}")
            print(f"[Reminder] {recipient}: {subject}\n{body}")
            return False

    print(f"[Reminder] {recipient}: {subject}\n{body}")
    return True


def check_due_reminders():
    now = datetime.now()
    due_tasks = Task.query.filter(Task.reminder_time != None, Task.reminder_time <= now, Task.reminder_sent == False).all()
    for task in due_tasks:
        user = User.query.get(task.user_id)
        recipient = user.email if user and user.email else user.username if user and '@' in user.username else None
        if not recipient:
            print(f"Skipping reminder for task {task.id}: no valid email address")
            task.reminder_sent = True
            db.session.commit()
            continue

        subject = 'Task Reminder: ' + task.text[:50]
        body = f"Hi {user.username},\n\nThis is your reminder for the task:\n\n{task.text}\n\nScheduled for: {task.reminder_time.strftime('%b %d, %Y %I:%M %p')}\n\nVisit your dashboard to mark it done."
        success = send_email(recipient, subject, body)
        if success:
            task.reminder_sent = True
            db.session.commit()


def reminder_loop():
    with app.app_context():
        while True:
            check_due_reminders()
            time.sleep(30)


def ensure_schema():
    inspector = inspect(db.engine)
    if 'user' in inspector.get_table_names():
        user_columns = [column['name'] for column in inspector.get_columns('user')]
        if 'email' not in user_columns:
            db.session.execute(text('ALTER TABLE user ADD COLUMN email VARCHAR(150)'))
    if 'task' in inspector.get_table_names():
        task_columns = [column['name'] for column in inspector.get_columns('task')]
        if 'reminder_time' not in task_columns:
            db.session.execute(text('ALTER TABLE task ADD COLUMN reminder_time DATETIME'))
        if 'reminder_sent' not in task_columns:
            db.session.execute(text('ALTER TABLE task ADD COLUMN reminder_sent BOOLEAN DEFAULT 0'))
    db.session.commit()

# --- ROUTES ---

@app.route('/')
def home():
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        
        if User.query.filter_by(username=username).first():
            flash('Username already exists.')
            return redirect(url_for('register'))

        hashed_password = generate_password_hash(password)
        new_user = User(username=username, email=email, password=hashed_password)
        
        db.session.add(new_user)
        db.session.commit()
        
        flash('Account created! Please log in.')
        return redirect(url_for('login'))
        
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password')
            
    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    # 1. Fetch User's Tasks
    tasks = sorted(Task.query.filter_by(user_id=current_user.id).all(), key=lambda t: t.reminder_time or datetime.max)
    
    # 2. Define Holidays
    all_holidays = [
        {'date': date(2025, 12, 25), 'name': 'Christmas Day'},
        {'date': date(2026, 1, 1),   'name': "New Year's Day"},
        {'date': date(2026, 1, 19),  'name': 'Martin Luther King Jr. Day'},
        {'date': date(2026, 2, 16),  'name': "Washington's Birthday"},
        {'date': date(2026, 5, 25),  'name': 'Memorial Day'},
        {'date': date(2026, 6, 19),  'name': 'Juneteenth National Independence Day'},
        {'date': date(2026, 7, 3),   'name': 'Independence Day (Observed)'},
        {'date': date(2026, 9, 7),   'name': 'Labor Day'},
        {'date': date(2026, 10, 12), 'name': 'Columbus Day'},
        {'date': date(2026, 11, 11), 'name': 'Veterans Day'},
        {'date': date(2026, 11, 26), 'name': 'Thanksgiving Day'},
        {'date': date(2026, 12, 25), 'name': 'Christmas Day'},
    ]
    
    today = date.today()
    future_holidays = [h for h in all_holidays if h['date'] >= today]
    
    # 3. NEW: Quotes Logic
    quotes = [
        "The only way to do great work is to love what you do.",
        "Success is not final, failure is not fatal.",
        "Believe you can and you're halfway there.",
        "Don't watch the clock; do what it does. Keep going.",
        "Act as if what you do makes a difference. It does."
    ]
    daily_quote = random.choice(quotes)
    
    # 4. Pass 'quote' to the template
    return render_template('dashboard.html', 
                         pageTitle='Dashboard', 
                         tasks=tasks, 
                         name=current_user.username,
                         holidays=future_holidays,
                         quote=daily_quote) # <--- Pass the quote here

@app.route('/add', methods=['POST'])
@login_required
def add_task():
    task_text = request.form.get('task_text')
    reminder_date = request.form.get('reminder_date')
    reminder_time_value = request.form.get('reminder_time')
    reminder_time = None

    if reminder_date and reminder_time_value:
        try:
            reminder_time = datetime.strptime(f"{reminder_date} {reminder_time_value}", '%Y-%m-%d %H:%M')
        except ValueError:
            reminder_time = None

    if task_text:
        new_task = Task(text=task_text, done=False, user_id=current_user.id, reminder_time=reminder_time)
        db.session.add(new_task)
        db.session.commit()
    return redirect(url_for('dashboard'))

@app.route('/delete/<int:id>')
@login_required
def delete_task(id):
    task_to_delete = Task.query.get_or_404(id)
    if task_to_delete.user_id == current_user.id:
        db.session.delete(task_to_delete)
        db.session.commit()
    return redirect(url_for('dashboard'))

@app.route('/calendar')
@login_required
def calendar():
    return render_template('calendar.html', pageTitle='Calendar')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 3000))
    with app.app_context():
        db.create_all()
        ensure_schema()
        reminder_thread = threading.Thread(target=reminder_loop, daemon=True)
        reminder_thread.start()
    app.run(debug=False, host='0.0.0.0', port=port)
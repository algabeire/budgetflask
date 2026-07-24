import os
import datetime
from functools import wraps

try:
    from dotenv import load_dotenv
except ModuleNotFoundError:
    def load_dotenv(*_args, **_kwargs):
        return False

from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import create_engine, inspect, text
from werkzeug.security import generate_password_hash, check_password_hash


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, '.env'))

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-secret')

# --- Database Configuration ---
def resolve_database_uri():
    database_url = os.environ.get('DATABASE_URL', '').strip()

    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    if database_url.startswith("postgresql://"):
        engine = create_engine(
            database_url,
            connect_args={"sslmode": "require", "options": "-c client_encoding=UTF8"},
            pool_pre_ping=True,
        )
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            print('Database connected successfully using PostgreSQL/Supabase.')
            return database_url
        except Exception as exc:
            raise RuntimeError(
                'Unable to connect to configured database. Check DATABASE_URL and connection settings.'
            ) from exc

    if database_url:
        return database_url

    return 'sqlite:///budget.db'


def get_budget_cycle_key(reference_date=None):
    reference_date = reference_date or datetime.datetime.now()
    if reference_date.day >= 6:
        return reference_date.strftime('%Y-%m')

    previous_month = reference_date.replace(day=1) - datetime.timedelta(days=1)
    return previous_month.strftime('%Y-%m')


def get_budget_cycle_window(reference_date=None):
    reference_date = reference_date or datetime.datetime.now()

    if reference_date.day >= 6:
        cycle_start = reference_date.replace(day=6, hour=0, minute=0, second=0, microsecond=0)
        next_month = reference_date.month + 1 if reference_date.month < 12 else 1
        next_year = reference_date.year if reference_date.month < 12 else reference_date.year + 1
        cycle_end = datetime.datetime(next_year, next_month, 6, 0, 0, 0)
    else:
        previous_month = reference_date.month - 1 if reference_date.month > 1 else 12
        previous_year = reference_date.year if reference_date.month > 1 else reference_date.year - 1
        cycle_start = datetime.datetime(previous_year, previous_month, 6, 0, 0, 0)
        cycle_end = reference_date.replace(day=6, hour=0, minute=0, second=0, microsecond=0)

    return cycle_start, cycle_end


try:
    app.config['SQLALCHEMY_DATABASE_URI'] = resolve_database_uri()
except RuntimeError as exc:
    app.logger.warning('Database connection failed. Falling back to SQLite: %s', exc)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///budget.db'

app.config['SQLALCHEMY_ENGINE_OPTIONS'] = (
    {'connect_args': {'sslmode': 'require', 'options': '-c client_encoding=UTF8'}} if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql://') else {}
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# ----------------------------------------

# --------------------------------------------------

db = SQLAlchemy(app)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(10), nullable=False)  # 'income' or 'expense'
    category = db.Column(db.String(50), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    description = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

    user = db.relationship('User', backref=db.backref('transactions', lazy=True))


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return view(**kwargs)
    return wrapped_view


@app.route('/')
@login_required
def index():
    user_id = session['user_id']
    cycle_start, cycle_end = get_budget_cycle_window()
    transactions = (
        Transaction.query.filter_by(user_id=user_id)
        .filter(Transaction.created_at >= cycle_start, Transaction.created_at < cycle_end)
        .order_by(Transaction.created_at.desc())
        .all()
    )
    income = sum(t.amount for t in transactions if t.type == 'income')
    expenses = sum(t.amount for t in transactions if t.type == 'expense')
    balance = income - expenses

    from collections import defaultdict
    category_totals = defaultdict(float)
    for t in transactions:
        if t.type == 'expense':
            category_totals[t.category] += t.amount

    categories = list(category_totals.keys())
    amounts = list(category_totals.values())
    palette = [
        '#FF6384', '#36A2EB', '#FFCE56', '#4BC0C0', '#9966FF',
        '#FF9F40', '#C9CBCF', '#8BC34A', '#E91E63', '#00BCD4',
        '#9C27B0', '#FFEB3B', '#795548', '#607D8B', '#F44336'
    ]
    colors = [palette[i % len(palette)] for i in range(len(categories))]

    return render_template(
        'index.html',
        transactions=transactions,
        income=income,
        expenses=expenses,
        balance=balance,
        categories=categories,
        amounts=amounts,
        colors=colors,
        cycle_label=f'{cycle_start.strftime("%b %d")} - {cycle_end.strftime("%b %d")}',
        username=session.get('username')
    )


@app.route('/add', methods=['POST'])
@login_required
def add():
    t_type = request.form['type']
    category = request.form['category']
    amount = float(request.form['amount'])
    description = request.form['description']
    transaction = Transaction(
        type=t_type,
        category=category,
        amount=amount,
        description=description,
        created_at=datetime.datetime.utcnow(),
        user_id=session['user_id']
    )
    db.session.add(transaction)
    db.session.commit()
    return redirect(url_for('index'))


@app.route('/delete/<int:id>')
@login_required
def delete(id):
    transaction = Transaction.query.filter_by(id=id, user_id=session['user_id']).first_or_404()
    db.session.delete(transaction)
    db.session.commit()
    return redirect(url_for('index'))


@app.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    transaction = Transaction.query.filter_by(id=id, user_id=session['user_id']).first_or_404()
    if request.method == 'POST':
        transaction.type = request.form['type']
        transaction.category = request.form['category']
        transaction.amount = float(request.form['amount'])
        transaction.description = request.form['description']
        if transaction.created_at is None:
            transaction.created_at = datetime.datetime.utcnow()
        db.session.commit()
        return redirect(url_for('index'))
    return render_template('edit.html', transaction=transaction)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        confirm = request.form['confirm_password']

        if not username or not password:
            flash('Username and password are required.', 'error')
            return redirect(url_for('register'))

        if password != confirm:
            flash('Passwords do not match.', 'error')
            return redirect(url_for('register'))

        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash('Username already exists. Choose another one.', 'error')
            return redirect(url_for('register'))

        user = User(username=username, password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()

        flash('Registration successful. Please log in.', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        user = User.query.filter_by(username=username).first()

        if user is None or not check_password_hash(user.password_hash, password):
            flash('Invalid username or password.', 'error')
            return redirect(url_for('login'))

        session.clear()
        session['user_id'] = user.id
        session['username'] = user.username
        session.permanent = True

        return redirect(url_for('index'))

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# --- MOVE THIS OUTSIDE SO GUNICORN RUNS IT ---
def log_database_status():
    database_uri = app.config['SQLALCHEMY_DATABASE_URI']
    if database_uri.startswith('postgresql://'):
        message = 'Database connected successfully using PostgreSQL/Supabase.'
    else:
        message = 'Database connected successfully using SQLite.'
    print(message)
    app.logger.info(message)


def ensure_transaction_schema():
    if not app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql://'):
        return

    inspector = inspect(db.engine)
    if not inspector.has_table('transaction'):
        return

    columns = {column['name'] for column in inspector.get_columns('transaction')}
    if 'created_at' not in columns:
        with db.engine.begin() as connection:
            connection.execute(text(
                'ALTER TABLE "transaction" ADD COLUMN created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP'
            ))


with app.app_context():
    db.create_all()  # This safely creates tables only if they don't exist
    ensure_transaction_schema()
    log_database_status()

# ---------------------------------------------

if __name__ == '__main__':
    # Keep app.run here; it will only fire when you test locally
    app.run(debug=True)
 


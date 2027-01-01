from datetime import datetime, date, timedelta
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, Response, session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from flask_sqlalchemy import SQLAlchemy
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
import io
import csv
import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
import re
import secrets
import hashlib
import sqlite3

app = Flask(__name__)
# Session signing key. Use the SECRET_KEY env var in production; the fallback
# keeps local development working but changes on every restart.
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('SQLALCHEMY_DATABASE_URI', 'sqlite:///fintrack.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Mail configuration via environment variables.
app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', '587'))
app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'true').lower() in ('1','true','yes')
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER') or os.environ.get('MAIL_USERNAME')
app.config['BASE_URL'] = os.environ.get('BASE_URL', 'http://127.0.0.1:5000')

db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    # Existing databases may predate these columns; init_db() adds them and
    # backfills '' so legacy rows stay usable (login uses username/password).
    full_name = db.Column(db.String(100), nullable=True)
    email = db.Column(db.String(120), unique=True, nullable=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    admin_only = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def display_name(self):
        return self.full_name or self.username

    def __repr__(self):
        return f'<User {self.username}>'

class PasswordResetToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    token_hash = db.Column(db.String(128), nullable=False, unique=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False, nullable=False)
    user = db.relationship('User', backref=db.backref('reset_tokens', lazy=True))

    def __repr__(self):
        return f'<PasswordResetToken user={self.user_id}>'

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False, unique=True)
    type = db.Column(db.String(20), nullable=False, default='expense') # 'expense' or 'income'
    color = db.Column(db.String(20), default='#3b82f6') # hex color for charts

    def __repr__(self):
        return f'<Category {self.name}>'

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    type = db.Column(db.String(20), nullable=False, default='expense') # 'expense' or 'income'
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    category = db.relationship('Category', backref=db.backref('transactions', lazy=True))
    payment_method = db.Column(db.String(50), default='Cash')
    notes = db.Column(db.Text, nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    user = db.relationship('User', backref=db.backref('transactions', lazy=True))

    def __repr__(self):
        return f'<Transaction {self.title}: ${self.amount}>'

class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    category = db.relationship('Category', backref=db.backref('budgets', lazy=True))
    amount = db.Column(db.Float, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    user = db.relationship('User', backref=db.backref('budgets', lazy=True))

    __table_args__ = (
        db.UniqueConstraint('category_id', 'user_id', name='uq_budget_category_user'),
    )

    def __repr__(self):
        return f'<Budget {self.category.name}: ${self.amount}>'

@app.before_request
def setup_database():
    # Ensure tables and default categories exist
    pass

@app.after_request
def add_no_cache_headers(response):
    # Prevent browser from caching protected pages so back navigation after logout
    # requires re-validation and redirects to login when session is gone.
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


def init_db():
    """Create all tables, backfill schema and seed default categories/users."""
    with app.app_context():
        db.create_all()
        engine = db.engine
        inspector = db.inspect(engine)
        tables = inspector.get_table_names()

        # Backfill missing columns for pre-existing records.
        if 'user' in tables:
            user_cols = {col['name'] for col in inspector.get_columns('user')}
            if 'email' not in user_cols:
                with engine.begin() as conn:
                    conn.execute(text("ALTER TABLE user ADD COLUMN email VARCHAR(120)"))
            if 'full_name' not in user_cols:
                with engine.begin() as conn:
                    conn.execute(text("ALTER TABLE user ADD COLUMN full_name VARCHAR(100)"))
            if 'admin_only' not in user_cols:
                with engine.begin() as conn:
                    conn.execute(text("ALTER TABLE user ADD COLUMN admin_only BOOLEAN DEFAULT 0"))

        if 'budget' in tables:
            budget_cols = {col['name'] for col in inspector.get_columns('budget')}
            if 'user_id' not in budget_cols:
                with engine.begin() as conn:
                    conn.execute(text("ALTER TABLE budget ADD COLUMN user_id INTEGER"))

            # Replace any UNIQUE(category_id) constraint with UNIQUE(category_id, user_id).
            # SQLite cannot drop a constraint in place, so rebuild the table.
            needs_rebuild = False
            create_sql = ''
            with engine.connect() as conn:
                row = conn.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='budget'")).fetchone()
                if row:
                    create_sql = row[0] or ''
            if 'UNIQUE (category_id)' in create_sql or 'UNIQUE(category_id)' in create_sql:
                needs_rebuild = True
            # Also detect autoindex single-column unique
            for idx in inspector.get_indexes('budget'):
                if idx.get('unique') and idx.get('column_names') == ['category_id']:
                    needs_rebuild = True

            if needs_rebuild:
                with engine.begin() as conn:
                    conn.execute(text('''
                        CREATE TABLE budget_new (
                            id INTEGER NOT NULL,
                            category_id INTEGER NOT NULL,
                            amount FLOAT NOT NULL,
                            user_id INTEGER,
                            PRIMARY KEY (id),
                            UNIQUE (category_id, user_id),
                            FOREIGN KEY(category_id) REFERENCES category (id),
                            FOREIGN KEY(user_id) REFERENCES user (id)
                        )
                    '''))
                    conn.execute(text('''
                        INSERT INTO budget_new (id, category_id, amount, user_id)
                        SELECT id, category_id, amount, user_id FROM budget
                    '''))
                    conn.execute(text('DROP TABLE budget'))
                    conn.execute(text('ALTER TABLE budget_new RENAME TO budget'))

        if 'transaction' in tables:
            tx_cols = {col['name'] for col in inspector.get_columns('transaction')}
            if 'user_id' not in tx_cols:
                with engine.begin() as conn:
                    conn.execute(text('ALTER TABLE "transaction" ADD COLUMN user_id INTEGER'))

        # Create demo account if it doesn't exist
        demo_user = User.query.filter_by(username='demo').first()
        if not demo_user:
            demo_user = User(
                full_name='Demo User',
                email='demo@fintrack.local',
                username='demo',
                password_hash=generate_password_hash('demo123'),
                is_demo=True
            )
            db.session.add(demo_user)
            db.session.commit()
        else:
            if not demo_user.email:
                demo_user.email = 'demo@fintrack.local'
            if not demo_user.full_name:
                demo_user.full_name = 'Demo User'
            db.session.commit()

        # Create admin account if it doesn't exist (hardcoded administrator).
        admin_user = User.query.filter_by(username='admin').first()
        if not admin_user:
            admin_user = User(
                full_name='Administrator',
                email='admin@fintrack.local',
                username='admin',
                password_hash=generate_password_hash('admin123'),
                is_demo=False,
                admin_only=True
            )
            db.session.add(admin_user)
            db.session.commit()
        else:
            if not admin_user.email:
                admin_user.email = 'admin@fintrack.local'
            if not admin_user.full_name:
                admin_user.full_name = 'Administrator'
            if not getattr(admin_user, 'admin_only', False) and admin_user.username == 'admin':
                admin_user.admin_only = True
            db.session.commit()

        if not Category.query.first():
            default_categories = [
                Category(name='Food & Dining', type='expense', color='#ef4444'),
                Category(name='Housing & Rent', type='expense', color='#f97316'),
                Category(name='Transportation', type='expense', color='#eab308'),
                Category(name='Entertainment', type='expense', color='#84cc16'),
                Category(name='Shopping', type='expense', color='#06b6d4'),
                Category(name='Utilities', type='expense', color='#8b5cf6'),
                Category(name='Health & Fitness', type='expense', color='#ec4899'),
                Category(name='Salary / Income', type='income', color='#10b981'),
                Category(name='Freelance', type='income', color='#059669'),
                Category(name='Investments', type='income', color='#34d399'),
            ]
            db.session.add_all(default_categories)
            db.session.commit()

            # Add some sample budgets (owned by the demo account)
            demo = User.query.filter_by(username='demo').first()
            food_cat = Category.query.filter_by(name='Food & Dining').first()
            shopping_cat = Category.query.filter_by(name='Shopping').first()
            if demo and food_cat:
                db.session.add(Budget(category_id=food_cat.id, amount=500.0, user_id=demo.id))
            if demo and shopping_cat:
                db.session.add(Budget(category_id=shopping_cat.id, amount=300.0, user_id=demo.id))
            db.session.commit()

        # Backfill owner for any legacy rows (budgets/transactions created before
        # user ownership existed): assign them to the demo account so that data
        # from old single-user setups is not silently orphaned.
        try:
            demo_for_backfill = User.query.filter_by(username='demo').first()
            if demo_for_backfill:
                Budget.query.filter(Budget.user_id.is_(None)).update(
                    {Budget.user_id: demo_for_backfill.id}, synchronize_session=False
                )
                Transaction.query.filter(Transaction.user_id.is_(None)).update(
                    {Transaction.user_id: demo_for_backfill.id}, synchronize_session=False
                )
                db.session.commit()
        except Exception:
            db.session.rollback()

@app.route('/')
def home():
    # Public landing page
    return render_template('home.html')


# --- Authentication helpers -------------------------------------------------

# Constant-time placeholder so login response timing is similar whether or not
# the username exists. Generated once at startup.
_DUMMY_HASH = generate_password_hash('not-a-real-password')

EMAIL_REGEX = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$')

# Password requirements: 8+ characters, upper, lower, digit and symbol.
PASSWORD_MIN_LENGTH = 8
PASSWORD_ERROR = (
    'Password must be at least 8 characters and include an uppercase letter, '
    'a lowercase letter, a number and a symbol.'
)


def get_current_user():
    """Return the logged-in User from the session, validating that the user exists."""
    user_id = session.get('user_id')
    if not user_id:
        return None
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        session.clear()
        return None
    return db.session.get(User, user_id)


@app.context_processor
def inject_current_user():
    """Make get_current_user available to all Jinja2 templates."""
    return {'get_current_user': get_current_user}


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = get_current_user()
        if not user:
            # Session is missing or stale: clear it and force re-authentication.
            session.clear()
            flash('Please log in to access your dashboard.', 'error')
            return redirect(url_for('login', next=request.path))
        # Accounts created under User Management are admins with full access to
        # the whole site (same as the built-in admin), so no access restriction.
        return f(*args, **kwargs)
    return decorated


ADMIN_USERNAME = 'admin'


def is_admin(user):
    return bool(user) and (user.username == ADMIN_USERNAME or getattr(user, 'admin_only', False))


def can_view_admin(user):
    """The built-in admin and accounts created under User Management."""
    return bool(user) and (is_admin(user) or getattr(user, 'admin_only', False))


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = get_current_user()
        if not user:
            session.clear()
            flash('Please log in to access your dashboard.', 'error')
            return redirect(url_for('login', next=request.path))
        if not can_view_admin(user):
            flash('Administrator access required.', 'error')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated


def login_user(user):
    """Create a fresh session for the user to prevent session fixation."""
    session.clear()
    session['user_id'] = user.id
    session.permanent = True


def validate_registration(form):
    """Validate registration form data.

    Returns (errors, cleaned_data) where errors is a list of (field, message).
    """
    errors = []

    full_name = form.get('full_name', '').strip()
    email = form.get('email', '').strip()
    username = form.get('username', '').strip()
    password = form.get('password', '')
    confirm = form.get('confirm_password', '')

    if not full_name:
        errors.append(('full_name', 'Full name is required.'))
    elif len(full_name) < 2:
        errors.append(('full_name', 'Full name must be at least 2 characters.'))

    if not email:
        errors.append(('email', 'Email address is required.'))
    elif not EMAIL_REGEX.match(email):
        errors.append(('email', 'Please enter a valid email address.'))

    if not username:
        errors.append(('username', 'Username is required.'))
    elif not re.match(r'^[A-Za-z0-9_]{3,20}$', username):
        errors.append(('username', 'Username must be 3-20 characters (letters, numbers or underscores).'))

    if not password:
        errors.append(('password', 'Password is required.'))
    elif len(password) < PASSWORD_MIN_LENGTH:
        errors.append(('password', f'Password must be at least {PASSWORD_MIN_LENGTH} characters.'))
    elif not re.search(r'[A-Z]', password) or not re.search(r'[a-z]', password):
        errors.append(('password', 'Password must contain both uppercase and lowercase letters.'))
    elif not re.search(r'\d', password):
        errors.append(('password', 'Password must contain at least one number.'))
    elif not re.search(r'[^A-Za-z0-9]', password):
        errors.append(('password', 'Password must contain at least one symbol (e.g. !@#$%).'))

    if not confirm:
        errors.append(('confirm_password', 'Please confirm your password.'))
    elif confirm != password:
        errors.append(('confirm_password', 'Passwords do not match.'))

    # Uniqueness checks (also enforced by DB constraints)
    if not any(e[0] == 'username' for e in errors) and User.query.filter_by(username=username).first():
        errors.append(('username', 'That username is already taken.'))
    if not any(e[0] == 'email' for e in errors) and User.query.filter_by(email=email.lower()).first():
        errors.append(('email', 'An account with that email address already exists.'))

    cleaned = {
        'full_name': full_name,
        'email': email.lower(),
        'username': username,
        'password': password,
    }
    return errors, cleaned


@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('user_id') and get_current_user():
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter(db.or_(db.func.lower(User.username) == username.lower())).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            flash('Logged in successfully!', 'success')
            if getattr(user, 'admin_only', False):
                return redirect(url_for('admin_panel'))
            next_url = request.form.get('next') or request.args.get('next') or '/dashboard'
            # Only allow local paths to prevent open redirects.
            if not next_url.startswith('/') or next_url.startswith('//'):
                next_url = '/dashboard'
            return redirect(next_url)

        # Run a dummy check to keep login timing consistent for unknown users.
        if not user:
            check_password_hash(_DUMMY_HASH, password)

        flash('Invalid username or password.', 'error')
        return render_template('login.html', username=username)

    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if session.get('user_id') and get_current_user():
        return redirect(url_for('index'))

    if request.method == 'POST':
        errors, data = validate_registration(request.form)

        if not errors:
            try:
                user = User(
                    full_name=data['full_name'],
                    email=data['email'],
                    username=data['username'],
                    password_hash=generate_password_hash(data['password']),
                    is_demo=False
                )
                db.session.add(user)
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors = [('email', 'That username or email is already registered.')]

        if errors:
            return render_template('register.html', errors=errors, form=data), 400

        # New accounts are logged in automatically and go straight to the
        # dashboard for the user that was just created (their own id).
        login_user(user)
        db.session.refresh(user)
        flash(f'Welcome aboard, {user.full_name.split()[0]}! Your account has been created.', 'success')
        return redirect(url_for('index'))

    return render_template('register.html')


@app.route('/logout', methods=['GET', 'POST'])
def logout():
    session.clear()
    flash('Logged out. See you soon!', 'success')
    return redirect(url_for('home'))

@app.route('/dashboard')
@login_required
def index():
    # Dashboard summary
    current_month = datetime.now().month
    current_year = datetime.now().year

    current_user = get_current_user()
    all_transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.date.desc()).all()

    total_income = sum(t.amount for t in all_transactions if t.type == 'income')
    total_expense = sum(t.amount for t in all_transactions if t.type == 'expense')
    net_balance = total_income - total_expense

    # Monthly calculations
    monthly_transactions = [t for t in all_transactions if t.date.month == current_month and t.date.year == current_year]
    monthly_income = sum(t.amount for t in monthly_transactions if t.type == 'income')
    monthly_expense = sum(t.amount for t in monthly_transactions if t.type == 'expense')

    recent_transactions = all_transactions[:5]

    # Category breakdown for chart
    categories = Category.query.filter_by(type='expense').all()
    category_data = []
    for cat in categories:
        cat_total = sum(t.amount for t in monthly_transactions if t.category_id == cat.id)
        if cat_total > 0:
            category_data.append({
                'name': cat.name,
                'total': cat_total,
                'color': cat.color
            })

    # Budget status
    budgets = Budget.query.filter_by(user_id=current_user.id).all()
    budget_status = []
    for b in budgets:
        spent = sum(t.amount for t in monthly_transactions if t.category_id == b.category_id)
        percentage = min(int((spent / b.amount) * 100), 100) if b.amount > 0 else 0
        budget_status.append({
            'category': b.category.name,
            'limit': b.amount,
            'spent': spent,
            'percentage': percentage,
            'exceeded': spent > b.amount
        })

    return render_template('index.html',
                           total_income=total_income,
                           total_expense=total_expense,
                           net_balance=net_balance,
                           monthly_income=monthly_income,
                           monthly_expense=monthly_expense,
                           recent_transactions=recent_transactions,
                           category_data=category_data,
                           budget_status=budget_status)

@app.route('/transactions', methods=['GET', 'POST'])
@login_required
def transactions():
    if request.method == 'POST':
        try:
            title = request.form.get('title')
            amount = float(request.form.get('amount'))
            date_str = request.form.get('date')
            tx_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else date.today()

            # Transaction dates may not be in the future.
            if tx_date > date.today():
                flash('Transaction date cannot be in the future.', 'error')
                return redirect(url_for('transactions'))

            category_id = int(request.form.get('category_id'))
            payment_method = request.form.get('payment_method', 'Cash')
            notes = request.form.get('notes', '')

            category = Category.query.get(category_id)
            tx_type = category.type if category else 'expense'

            new_tx = Transaction(
                title=title,
                amount=amount,
                date=tx_date,
                type=tx_type,
                category_id=category_id,
                payment_method=payment_method,
                notes=notes,
                user_id=get_current_user().id
            )
            db.session.add(new_tx)
            db.session.commit()
            flash('Transaction added successfully!', 'success')
        except Exception as e:
            flash(f'Error adding transaction: {str(e)}', 'error')
        return redirect(url_for('transactions'))

    # Filtering
    category_filter = request.args.get('category_id', type=int)
    type_filter = request.args.get('type', type=str)
    search_query = request.args.get('q', type=str)
    date_range = request.args.get('date_range', type=str)
    start_date = request.args.get('start_date', type=str)
    end_date = request.args.get('end_date', type=str)

    query = Transaction.query.filter_by(user_id=get_current_user().id)
    if category_filter:
        query = query.filter_by(category_id=category_filter)
    if type_filter:
        query = query.filter_by(type=type_filter)
    if search_query:
        query = query.filter(Transaction.title.ilike(f'%{search_query}%'))

    # Date range filtering
    today = date.today()
    if date_range == 'month':
        query = query.filter(Transaction.date >= today.replace(day=1))
    elif date_range == '3months':
        query = query.filter(Transaction.date >= (today - timedelta(days=90)))
    elif date_range == '6months':
        query = query.filter(Transaction.date >= (today - timedelta(days=180)))
    elif date_range == 'year':
        query = query.filter(Transaction.date >= today.replace(month=1, day=1))
    elif date_range == 'custom':
        if start_date:
            try:
                sd = datetime.strptime(start_date, '%Y-%m-%d').date()
                query = query.filter(Transaction.date >= sd)
            except ValueError:
                pass
        if end_date:
            try:
                ed = datetime.strptime(end_date, '%Y-%m-%d').date()
                query = query.filter(Transaction.date <= ed)
            except ValueError:
                pass

    all_transactions = query.order_by(Transaction.date.desc()).all()
    categories = Category.query.all()

    return render_template('transactions.html',
                           transactions=all_transactions,
                           categories=categories,
                           selected_category=category_filter,
                           selected_type=type_filter,
                           search_query=search_query or '',
                           date_range=date_range or '',
                           start_date=start_date or '',
                           end_date=end_date or '')

@app.route('/transaction/edit/<int:id>', methods=['POST'])
@login_required
def edit_transaction(id):
    tx = Transaction.query.get_or_404(id)
    try:
        title = request.form.get('title', tx.title)
        amount = float(request.form.get('amount', tx.amount))
        date_str = request.form.get('date')
        tx_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else tx.date

        # Transaction dates may not be in the future.
        if tx_date > date.today():
            flash('Transaction date cannot be in the future.', 'error')
            return redirect(url_for('transactions'))

        category_id = int(request.form.get('category_id', tx.category_id))
        category = Category.query.get(category_id)
        tx_type = category.type if category else tx.type

        tx.title = title
        tx.amount = amount
        tx.date = tx_date
        tx.type = tx_type
        tx.category_id = category_id
        tx.payment_method = request.form.get('payment_method', tx.payment_method)
        tx.notes = request.form.get('notes', tx.notes)
        db.session.commit()
        flash('Transaction updated successfully!', 'success')
    except Exception as e:
        flash(f'Error updating transaction: {str(e)}', 'error')
    return redirect(url_for('transactions'))


@app.route('/transaction/delete/<int:id>', methods=['POST'])
@login_required
def delete_transaction(id):
    tx = Transaction.query.get_or_404(id)
    db.session.delete(tx)
    db.session.commit()
    flash('Transaction deleted successfully.', 'success')
    return redirect(url_for('transactions'))

@app.route('/budgets', methods=['GET', 'POST'])
@login_required
def budgets():
    if request.method == 'POST':
        try:
            category_id = int(request.form.get('category_id'))
            amount = float(request.form.get('amount'))

            existing = Budget.query.filter_by(category_id=category_id, user_id=get_current_user().id).first()
            if existing:
                existing.amount = amount
            else:
                new_budget = Budget(category_id=category_id, amount=amount, user_id=get_current_user().id)
                db.session.add(new_budget)
            db.session.commit()
            flash('Budget saved successfully!', 'success')
        except Exception as e:
            flash(f'Error saving budget: {str(e)}', 'error')
        return redirect(url_for('budgets'))

    expense_categories = Category.query.filter_by(type='expense').all()
    budgets = Budget.query.filter_by(user_id=get_current_user().id).all()

    current_month = datetime.now().month
    current_year = datetime.now().year
    monthly_transactions = Transaction.query.filter(
        Transaction.user_id == get_current_user().id,
        db.extract('month', Transaction.date) == current_month,
        db.extract('year', Transaction.date) == current_year
    ).all()

    budget_details = []
    for b in budgets:
        spent = sum(t.amount for t in monthly_transactions if t.category_id == b.category_id)
        remaining = b.amount - spent
        percentage = min(int((spent / b.amount) * 100), 100) if b.amount > 0 else 0
        budget_details.append({
            'id': b.id,
            'category': b.category.name,
            'category_id': b.category.id,
            'limit': b.amount,
            'spent': spent,
            'remaining': remaining,
            'percentage': percentage
        })

    return render_template('budgets.html', categories=expense_categories, budgets=budget_details)

@app.route('/categories', methods=['GET', 'POST'])
@login_required
def categories():
    if request.method == 'POST':
        try:
            name = request.form.get('name')
            type = request.form.get('type', 'expense')
            color = request.form.get('color', '#3b82f6')

            if Category.query.filter_by(name=name).first():
                flash('Category already exists!', 'error')
            else:
                new_cat = Category(name=name, type=type, color=color)
                db.session.add(new_cat)
                db.session.commit()
                flash('Category created successfully!', 'success')
        except Exception as e:
            flash(f'Error creating category: {str(e)}', 'error')
        return redirect(url_for('categories'))

    categories = Category.query.all()
    return render_template('categories.html', categories=categories)

@app.route('/export/csv')
@login_required
def export_csv():
    transactions = Transaction.query.filter_by(user_id=get_current_user().id).order_by(Transaction.date.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Title', 'Amount', 'Type', 'Category', 'Date', 'Payment Method', 'Notes'])

    for t in transactions:
        writer.writerow([t.id, t.title, t.amount, t.type, t.category.name, t.date, t.payment_method, t.notes])

    output.seek(0)
    return Response(
        output,
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=fintrack_transactions.csv'}
    )

@app.route('/admin', methods=['GET', 'POST'])
@login_required
@admin_required
def admin_panel():
    if request.method == 'POST':
        action = request.form.get('action', 'delete')

        if action == 'add':
            full_name = request.form.get('full_name', '').strip()
            username = request.form.get('username', '').strip()
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '')

            errors = []
            if not full_name or len(full_name) < 2:
                errors.append('Full name is required (min 2 characters).')
            if not username or not re.match(r'^[A-Za-z0-9_]{3,20}$', username):
                errors.append('Username must be 3-20 characters (letters, numbers or underscores).')
            if not email or not EMAIL_REGEX.match(email):
                errors.append('Please enter a valid email address.')
            if not password or len(password) < PASSWORD_MIN_LENGTH:
                errors.append('Password must be at least 8 characters.')
            if User.query.filter_by(username=username).first():
                errors.append('That username is already taken.')
            if User.query.filter_by(email=email).first():
                errors.append('An account with that email already exists.')

            if errors:
                for e in errors:
                    flash(e, 'error')
                return redirect(url_for('admin_panel'))

            new_user = User(
                full_name=full_name,
                email=email,
                username=username,
                password_hash=generate_password_hash(password),
                is_demo=False,
                admin_only=True
            )
            db.session.add(new_user)
            db.session.commit()
            flash(f'User {username} created successfully.', 'success')
            return redirect(url_for('admin_panel'))

        # Delete a user account
        user_id = request.form.get('user_id', type=int)
        target = db.session.get(User, user_id) if user_id else None
        current = get_current_user()
        # Allow deleting any account except the demo account and the currently
        # logged-in user (to avoid self-lockout).
        if target and target.username != 'demo' and (not current or target.id != current.id):
            # Never remove the last remaining admin account.
            admin_count = User.query.filter(
                db.or_(User.username == ADMIN_USERNAME, User.admin_only.is_(True))
            ).count()
            if is_admin(target) and admin_count <= 1:
                flash('Cannot delete the last remaining admin account.', 'error')
                return redirect(url_for('admin_panel'))
            Transaction.query.filter_by(user_id=target.id).delete()
            Budget.query.filter_by(user_id=target.id).delete()
            db.session.delete(target)
            db.session.commit()
            flash(f'User {target.username} deleted.', 'success')
        elif target:
            flash('Cannot delete this account.', 'error')
        return redirect(url_for('admin_panel'))

    users = User.query.order_by(User.created_at.desc()).all()
    user_stats = []
    for u in users:
        tx_count = Transaction.query.filter_by(user_id=u.id).count()
        budget_count = Budget.query.filter_by(user_id=u.id).count()
        income = db.session.query(db.func.coalesce(db.func.sum(Transaction.amount), 0)).filter_by(user_id=u.id, type='income').scalar() or 0
        expense = db.session.query(db.func.coalesce(db.func.sum(Transaction.amount), 0)).filter_by(user_id=u.id, type='expense').scalar() or 0
        user_stats.append({
            'user': u,
            'tx_count': tx_count,
            'budget_count': budget_count,
            'income': round(income, 2),
            'expense': round(expense, 2),
            'is_admin': is_admin(u),
        })

    total_users = User.query.count()
    total_transactions = Transaction.query.count()
    total_budgets = Budget.query.count()
    recent_users = User.query.order_by(User.created_at.desc()).limit(5).all()

    total_income = db.session.query(db.func.coalesce(db.func.sum(Transaction.amount), 0)).filter_by(type='income').scalar() or 0
    total_expense = db.session.query(db.func.coalesce(db.func.sum(Transaction.amount), 0)).filter_by(type='expense').scalar() or 0

    # Registration trend (last 6 months)
    from datetime import timedelta
    now = datetime.utcnow()
    reg_labels = []
    reg_counts = []
    for i in range(5, -1, -1):
        month_start = (now.replace(day=1) - timedelta(days=30*i)).replace(day=1)
        # compute next month
        if month_start.month == 12:
            month_end = month_start.replace(year=month_start.year+1, month=1)
        else:
            month_end = month_start.replace(month=month_start.month+1)
        cnt = User.query.filter(User.created_at >= month_start, User.created_at < month_end).count()
        reg_labels.append(month_start.strftime('%b %Y'))
        reg_counts.append(cnt)

    return render_template('admin.html', user_stats=user_stats,
                           total_users=total_users,
                           total_transactions=total_transactions,
                           total_budgets=total_budgets,
                           recent_users=recent_users,
                           total_income=round(total_income,2),
                           total_expense=round(total_expense,2),
                           reg_labels=reg_labels,
                           reg_counts=reg_counts)


# --- Password reset ------------------------------------------------------

import smtplib
from email.message import EmailMessage

_reset_rate = {}


def _rate_ok(ip):
    now = datetime.utcnow()
    window = timedelta(minutes=15)
    attempts = [t for t in _reset_rate.get(ip, []) if now - t < window]
    if len(attempts) >= 5:
        _reset_rate[ip] = attempts
        return False
    attempts.append(now)
    _reset_rate[ip] = attempts
    return True


def _send_reset_email(to_email, reset_url):
    username = app.config['MAIL_USERNAME']
    password = app.config['MAIL_PASSWORD']
    if not username or not password:
        # Dev fallback: print to console.
        print(f"[PASSWORD RESET] {to_email}: {reset_url}")
        return True
    try:
        msg = EmailMessage()
        msg['Subject'] = 'FinTrack Password Reset'
        msg['From'] = app.config['MAIL_DEFAULT_SENDER']
        msg['To'] = to_email
        msg.set_content(
            "You requested a password reset for your FinTrack account.\n\n"
            f"Reset link (expires in 15 minutes): {reset_url}\n\n"
            "If you did not request this, ignore this email."
        )
        with smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT']) as server:
            if app.config['MAIL_USE_TLS']:
                server.starttls()
            server.login(username, password)
            server.send_message(msg)
        return True
    except Exception as e:
        print('Mail send failed:', e)
        return False


def _validate_password_strength(pw):
    if len(pw) < PASSWORD_MIN_LENGTH:
        return False
    if not re.search(r'[A-Z]', pw) or not re.search(r'[a-z]', pw):
        return False
    if not re.search(r'\d', pw):
        return False
    if not re.search(r'[^A-Za-z0-9]', pw):
        return False
    return True


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        ip = request.remote_addr or 'unknown'
        if not _rate_ok(ip):
            flash('Too many requests. Please try again later.', 'error')
            return render_template('forgot_password.html'), 429
        email = request.form.get('email', '').strip().lower()
        # Generic response regardless of registration.
        user = None
        if email and EMAIL_REGEX.match(email):
            user = User.query.filter_by(email=email).first()
            # Protect admin credentials: do not allow reset for admin accounts.
            if user and (user.username == ADMIN_USERNAME or getattr(user, 'admin_only', False)):
                user = None
        if user:
            # Invalidate previous tokens
            PasswordResetToken.query.filter_by(user_id=user.id, used=False).update({'used': True})
            db.session.commit()
            raw = secrets.token_urlsafe(32)
            hashed = hashlib.sha256(raw.encode()).hexdigest()
            expires = datetime.utcnow() + timedelta(minutes=15)
            tok = PasswordResetToken(user_id=user.id, token_hash=hashed, expires_at=expires)
            db.session.add(tok)
            db.session.commit()
            reset_url = f"{app.config['BASE_URL']}/reset-password/{raw}"
            _send_reset_email(user.email, reset_url)
        flash('If an account with that email exists, a reset link has been sent.', 'success')
        return redirect(url_for('login'))
    return render_template('forgot_password.html')


@app.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    hashed = hashlib.sha256(token.encode()).hexdigest()
    rec = PasswordResetToken.query.filter_by(token_hash=hashed, used=False).first()
    if not rec or rec.expires_at < datetime.utcnow():
        flash('Invalid or expired reset link.', 'error')
        return redirect(url_for('forgot_password'))
    user = db.session.get(User, rec.user_id)
    if not user or user.username == ADMIN_USERNAME or getattr(user, 'admin_only', False):
        flash('Invalid or expired reset link.', 'error')
        return redirect(url_for('forgot_password'))
    if request.method == 'POST':
        pw = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')
        errors = []
        if not _validate_password_strength(pw):
            errors.append(PASSWORD_ERROR)
        if pw != confirm:
            errors.append('Passwords do not match.')
        if errors:
            for e in errors:
                flash(e, 'error')
            return render_template('reset_password.html', token=token)
        user.password_hash = generate_password_hash(pw)
        rec.used = True
        db.session.commit()
        flash('Password updated successfully. Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('reset_password.html', token=token)

if __name__ == '__main__':
    init_db()
    print("Starting FinTrack Web App on http://127.0.0.1:5000")
    app.run(debug=True, port=5000)

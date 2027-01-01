from datetime import datetime, date
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, Response, session
from flask_sqlalchemy import SQLAlchemy
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
import io
import csv

app = Flask(__name__)
app.config['SECRET_KEY'] = 'fintrack-secure-secret-key-2026'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///fintrack.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_demo = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<User {self.username}>'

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

    def __repr__(self):
        return f'<Transaction {self.title}: ${self.amount}>'

class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False, unique=True)
    category = db.relationship('Category', backref=db.backref('budget', uselist=False, lazy=True))
    amount = db.Column(db.Float, nullable=False)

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
    with app.app_context():
        db.create_all()
        # Create demo account if it doesn't exist
        if not User.query.filter_by(username='demo').first():
            demo_user = User(
                username='demo',
                password_hash=generate_password_hash('demo123'),
                is_demo=True
            )
            db.session.add(demo_user)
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

            # Add some sample budgets
            food_cat = Category.query.filter_by(name='Food & Dining').first()
            shopping_cat = Category.query.filter_by(name='Shopping').first()
            if food_cat:
                db.session.add(Budget(category_id=food_cat.id, amount=500.0))
            if shopping_cat:
                db.session.add(Budget(category_id=shopping_cat.id, amount=300.0))
            db.session.commit()

@app.route('/')
def home():
    # Public landing page
    return render_template('home.html')

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user_id'):
            flash('Please log in to access your dashboard.', 'error')
            return redirect(url_for('login', next=request.path))
        return f(*args, **kwargs)
    return decorated

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            session['user_id'] = user.username
            flash('Logged in successfully!', 'success')
            next_url = request.args.get('next', '/dashboard')
            return redirect(next_url if next_url.startswith('/') else '/dashboard')

        flash('Invalid username or password.', 'error')
        return render_template('login.html', username=username)

    return render_template('login.html')

@app.route('/logout')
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

    all_transactions = Transaction.query.order_by(Transaction.date.desc()).all()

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
    budgets = Budget.query.all()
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
                notes=notes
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

    query = Transaction.query
    if category_filter:
        query = query.filter_by(category_id=category_filter)
    if type_filter:
        query = query.filter_by(type=type_filter)
    if search_query:
        query = query.filter(Transaction.title.ilike(f'%{search_query}%'))

    all_transactions = query.order_by(Transaction.date.desc()).all()
    categories = Category.query.all()

    return render_template('transactions.html',
                           transactions=all_transactions,
                           categories=categories,
                           selected_category=category_filter,
                           selected_type=type_filter,
                           search_query=search_query or '')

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

            existing = Budget.query.filter_by(category_id=category_id).first()
            if existing:
                existing.amount = amount
            else:
                new_budget = Budget(category_id=category_id, amount=amount)
                db.session.add(new_budget)
            db.session.commit()
            flash('Budget saved successfully!', 'success')
        except Exception as e:
            flash(f'Error saving budget: {str(e)}', 'error')
        return redirect(url_for('budgets'))

    expense_categories = Category.query.filter_by(type='expense').all()
    budgets = Budget.query.all()

    current_month = datetime.now().month
    current_year = datetime.now().year
    monthly_transactions = Transaction.query.filter(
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
    transactions = Transaction.query.order_by(Transaction.date.desc()).all()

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

if __name__ == '__main__':
    init_db()
    print("Starting FinTrack Web App on http://127.0.0.1:5000")
    app.run(debug=True, port=5000)

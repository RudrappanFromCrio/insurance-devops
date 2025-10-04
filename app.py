from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
import os

app = Flask(__name__, instance_relative_config=True)
app.config.from_mapping(
    SECRET_KEY=os.environ.get("FLASK_SECRET", "dev-secret-key"),
    SQLALCHEMY_DATABASE_URI='sqlite:///' + os.path.join(app.instance_path, 'insurance.sqlite'),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
)
os.makedirs(app.instance_path, exist_ok=True)
db = SQLAlchemy(app)

# ----------------
# Models
# ----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)

class Policy(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    policy_type = db.Column(db.String(50), nullable=False)  # Bike, Car, Health
    policy_number = db.Column(db.String(50), unique=True, nullable=False)
    holder_name = db.Column(db.String(120), nullable=False)
    sum_insured = db.Column(db.Float, nullable=False)
    premium = db.Column(db.Float, nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Claim(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    claim_number = db.Column(db.String(50), unique=True, nullable=False)
    policy_id = db.Column(db.Integer, db.ForeignKey('policy.id'), nullable=False)
    description = db.Column(db.Text, nullable=False)
    amount = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(30), default='Submitted')  # Submitted, Approved, Rejected
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# ----------------
# Helpers
# ----------------
def current_user():
    uid = session.get('user_id')
    if uid:
        return User.query.get(uid)
    return None

def login_user(user):
    session['user_id'] = user.id
    session['username'] = user.username

def logout_user():
    session.pop('user_id', None)
    session.pop('username', None)

@app.cli.command('init-db')
def init_db():
    """Initialize the database: flask init-db"""
    db.create_all()
    print("DB initialized")

# ----------------
# Premium calculator (simple demo formulas)
# ----------------
def calculate_premium(policy_type: str, sum_insured: float, age: int = 30, vehicle_age: int = 0):
    """
    Very simple example formulas:
      - Bike: base_rate 3% of sum_insured, +0.5% if vehicle_age>5
      - Car: base_rate 4% of sum_insured, +1% if vehicle_age>5, +0.5% if driver age <25
      - Health: flat rate 2% of sum_insured, +1% if age>50
    """
    if sum_insured <= 0:
        return 0.0
    if policy_type == 'Bike':
        rate = 0.03
        if vehicle_age > 5:
            rate += 0.005
        return round(sum_insured * rate, 2)
    elif policy_type == 'Car':
        rate = 0.04
        if vehicle_age > 5:
            rate += 0.01
        if age < 25:
            rate += 0.005
        return round(sum_insured * rate, 2)
    elif policy_type == 'Health':
        rate = 0.02
        if age > 50:
            rate += 0.01
        return round(sum_insured * rate, 2)
    else:
        return round(sum_insured * 0.03, 2)

# ----------------
# Premium Calculator (validated)
# ----------------
def _to_float(val, default=None):
    """Convert val to float, return default on empty or invalid."""
    if val is None:
        return default
    s = str(val).strip()
    if s == "":
        return default
    try:
        return float(s)
    except ValueError:
        return default

def _to_int(val, default=None):
    if val is None:
        return default
    s = str(val).strip()
    if s == "":
        return default
    try:
        return int(float(s))
    except ValueError:
        return default

@app.route('/premium', methods=['GET','POST'])
def premium():
    user = current_user()
    premium_val = None

    if request.method == 'POST':
        # Read raw values
        policy_type = request.form.get('policy_type')
        sum_insured_raw = request.form.get('sum_insured')
        age_raw = request.form.get('age')
        vehicle_age_raw = request.form.get('vehicle_age')

        # Debugging: logs the incoming form (check your console)
        app.logger.debug("Premium form data: %s", dict(request.form))

        # Convert safely
        sum_insured = _to_float(sum_insured_raw, default=None)
        age = _to_int(age_raw, default=30)
        vehicle_age = _to_int(vehicle_age_raw, default=0)

        # Validate required fields
        errors = []
        if not policy_type:
            errors.append("Policy type is required.")
        if sum_insured is None:
            errors.append("Sum insured is required and must be a number.")

        if errors:
            for e in errors:
                flash(e, 'danger')
            # Re-render form with previously entered values
            return render_template('premium_calc.html',
                                   user=user,
                                   policy_type=policy_type,
                                   sum_insured=sum_insured_raw,
                                   age=age_raw,
                                   vehicle_age=vehicle_age_raw)

        # Now sum_insured, age, vehicle_age are numeric (sum_insured is float)
        try:
            premium_val = calculate_premium(policy_type, sum_insured, age=age, vehicle_age=vehicle_age)
        except Exception:
            app.logger.exception("Error in calculate_premium")
            flash("Could not calculate premium. Please check input values.", "danger")
            return render_template('premium_calc.html',
                                   user=user,
                                   policy_type=policy_type,
                                   sum_insured=sum_insured_raw,
                                   age=age_raw,
                                   vehicle_age=vehicle_age_raw)

    # GET or POST with result
    return render_template('premium_calc.html',
                           user=user,
                           premium=premium_val,
                           policy_type=request.form.get('policy_type') if request.method=='POST' else None,
                           sum_insured=request.form.get('sum_insured') if request.method=='POST' else None,
                           age=request.form.get('age') if request.method=='POST' else None,
                           vehicle_age=request.form.get('vehicle_age') if request.method=='POST' else None)

# ----------------
# Routes
# ----------------
@app.route('/')
def index():
    return render_template('index.html', user=current_user())

# ----- Auth -----
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        u = request.form.get('username','').strip()
        p = request.form.get('password','')
        if not u or not p:
            flash('Enter username and password', 'danger')
            return redirect(url_for('register'))
        if User.query.filter_by(username=u).first():
            flash('Username already exists', 'danger')
            return redirect(url_for('register'))
        user = User(username=u)
        user.set_password(p)
        db.session.add(user)
        db.session.commit()
        flash('Registered! Please login.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        u = request.form.get('username','').strip()
        p = request.form.get('password','')
        user = User.query.filter_by(username=u).first()
        if user and user.check_password(p):
            login_user(user)
            flash('Logged in', 'success')
            return redirect(url_for('index'))
        flash('Invalid credentials', 'danger')
        return redirect(url_for('login'))
    return render_template('login.html')

@app.route('/logout')
def logout():
    logout_user()
    flash('Logged out', 'info')
    return redirect(url_for('index'))

# ----- Policies -----
@app.route('/policies')
def policies():
    policies = Policy.query.order_by(Policy.created_at.desc()).all()
    return render_template('policies.html', policies=policies, user=current_user())

@app.route('/policies/new', methods=['GET','POST'])
def new_policy():
    user = current_user()
    if not user:
        flash('Please login to create a policy', 'warning')
        return redirect(url_for('login'))
    if request.method == 'POST':
        policy_type = request.form.get('policy_type')
        policy_number = request.form.get('policy_number','').strip()
        holder_name = request.form.get('holder_name','').strip()
        sum_insured = float(request.form.get('sum_insured') or 0)
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')
        age = int(request.form.get('age') or 30)
        vehicle_age = int(request.form.get('vehicle_age') or 0)
        if not (policy_type and policy_number and holder_name and start_date and end_date):
            flash('Missing fields', 'danger')
            return redirect(url_for('new_policy'))
        if Policy.query.filter_by(policy_number=policy_number).first():
            flash('Policy number exists', 'danger')
            return redirect(url_for('new_policy'))
        premium = calculate_premium(policy_type, sum_insured, age=age, vehicle_age=vehicle_age)
        p = Policy(policy_type=policy_type, policy_number=policy_number, holder_name=holder_name,
                   sum_insured=sum_insured, premium=premium,
                   start_date=datetime.fromisoformat(start_date).date(),
                   end_date=datetime.fromisoformat(end_date).date())
        db.session.add(p)
        db.session.commit()
        flash(f'Policy created (Premium: {premium})', 'success')
        return redirect(url_for('policies'))
    # default values for form
    return render_template('new_policy.html', user=user)

# ----- Claims -----
@app.route('/claims')
def claims():
    claims = Claim.query.order_by(Claim.created_at.desc()).all()
    policies = {p.id: p for p in Policy.query.all()}
    return render_template('claims.html', claims=claims, policies=policies, user=current_user())

@app.route('/claims/new', methods=['GET','POST'])
def new_claim():
    user = current_user()
    if not user:
        flash('Please login to submit claims', 'warning')
        return redirect(url_for('login'))
    policies = Policy.query.order_by(Policy.created_at.desc()).all()
    if request.method == 'POST':
        claim_number = request.form.get('claim_number','').strip()
        policy_id = int(request.form.get('policy_id') or 0)
        description = request.form.get('description','').strip()
        amount = float(request.form.get('amount') or 0)
        if not (claim_number and policy_id and description):
            flash('Missing fields', 'danger')
            return redirect(url_for('new_claim'))
        if Claim.query.filter_by(claim_number=claim_number).first():
            flash('Claim number exists', 'danger')
            return redirect(url_for('new_claim'))
        c = Claim(claim_number=claim_number, policy_id=policy_id, description=description, amount=amount)
        db.session.add(c)
        db.session.commit()
        flash('Claim submitted', 'success')
        return redirect(url_for('claims'))
    return render_template('new_claim.html', policies=policies, user=user)

@app.route('/claim-status', methods=['GET','POST'])
def claim_status():
    result = None
    if request.method == 'POST':
        q = request.form.get('claim_number','').strip()
        if q:
            result = Claim.query.filter_by(claim_number=q).first()
            if not result:
                flash('No claim found with that number', 'warning')
    return render_template('claim_status.html', claim=result, user=current_user())

# ----- Simple API endpoints (optional) -----
@app.route('/api/policies')
def api_policies():
    policies = Policy.query.all()
    return jsonify([{
        'id': p.id,
        'type': p.policy_type,
        'policy_number': p.policy_number,
        'holder': p.holder_name,
        'sum_insured': p.sum_insured,
        'premium': p.premium
    } for p in policies])

# Error
@app.errorhandler(404)
def not_found(e):
    return render_template('index.html', message='Page not found', user=current_user()), 404

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)

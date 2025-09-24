import sys
import random
import datetime
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "supersecretkey"
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///guessword.db'
db = SQLAlchemy(app)

# ----------------- Models -----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    last_play_date = db.Column(db.String(20))
    words_played_today = db.Column(db.Integer, default=0)

class Word(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    word = db.Column(db.String(5), nullable=False)

class GameHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    target_word = db.Column(db.String(5))
    guessed_word = db.Column(db.String(5))
    date = db.Column(db.String(20))
    correct = db.Column(db.Boolean)

# ----------------- Helpers -----------------
def seed_words():
    words = ["APPLE","GRAPE","MANGO","PEACH","LEMON","BERRY","OLIVE","CHILI",
             "ONION","GUAVA","DATES","PLUMS","MELON","LYCHE","COCON","BEANS",
             "FIGGS","RAISE","PEARS","WHEAT"]
    for w in words:
        if not Word.query.filter_by(word=w).first():
            db.session.add(Word(word=w))
    db.session.commit()

def evaluate_guess(target, guess):
    result = ["grey"] * 5
    target_counts = {}

    # First pass: mark greens
    for i in range(5):
        if target[i] == guess[i]:
            result[i] = "green"
        else:
            target_counts[target[i]] = target_counts.get(target[i], 0) + 1

    # Second pass: mark oranges
    for i in range(5):
        if result[i] == "grey" and guess[i] in target_counts and target_counts[guess[i]] > 0:
            result[i] = "orange"
            target_counts[guess[i]] -= 1

    return result


# ----------------- Routes -----------------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        if len(username) < 5:
            flash("Username must be at least 5 characters.")
            return redirect(url_for("register"))

        if len(password) < 5 or not any(c.isdigit() for c in password) or \
           not any(c.isalpha() for c in password) or not any(c in "$%*@" for c in password):
            flash("Password must be at least 5 chars, with letters, numbers, and one of $%*@.")
            return redirect(url_for("register"))

        if User.query.filter_by(username=username).first():
            flash("Username already exists.")
            return redirect(url_for("register"))

        new_user = User(username=username, password=generate_password_hash(password))
        db.session.add(new_user)
        db.session.commit()
        flash("Registration successful. Please login.")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password, password):
            session["user_id"] = user.id
            session["username"] = user.username
            session["is_admin"] = user.is_admin
            return redirect(url_for("play"))
        else:
            flash("Invalid credentials.")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/play", methods=["GET","POST"])
def play():
    if "user_id" not in session:
        return redirect(url_for("login"))

    user = User.query.get(session["user_id"])
    today = str(datetime.date.today())

    if user.last_play_date != today:
        user.last_play_date = today
        user.words_played_today = 0
        db.session.commit()

    if user.words_played_today >= 3:
        flash("You can only play 3 games per day.")
        return redirect(url_for("index"))

    if request.method == "POST":
        guess = request.form["guess"].upper()
        target = session.get("target_word")

        if not target:
            target = random.choice([w.word for w in Word.query.all()])
            session["target_word"] = target
            session["guesses"] = []

        if len(guess) != 5 or not guess.isalpha():
            flash("Please enter a valid 5-letter word (uppercase).")
            return redirect(url_for("play"))

        result = evaluate_guess(target, guess)
        session["guesses"].append((guess, result))

        game_record = GameHistory(user_id=user.id, target_word=target,
                                  guessed_word=guess, date=today,
                                  correct=(guess == target))
        db.session.add(game_record)
        db.session.commit()

        if guess == target:
            user.words_played_today += 1
            db.session.commit()
            flash("🎉 Congratulations! You guessed it right.")
            session.pop("target_word", None)
            session.pop("guesses", None)
            return redirect(url_for("play"))

        if len(session["guesses"]) >= 5:
            flash(f"❌ Better luck next time! Word was {target}.")
            user.words_played_today += 1
            db.session.commit()
            session.pop("target_word", None)
            session.pop("guesses", None)
            return redirect(url_for("play"))

    guesses = session.get("guesses", [])
    return render_template("play.html", guesses=guesses, zip=zip)


@app.route("/admin", methods=["GET","POST"])
def admin():
    if not session.get("is_admin"):
        return redirect(url_for("index"))

    daily_report = []
    user_report = []

    if request.method == "POST":
        if "report_date" in request.form:
            date = request.form["report_date"]
            total_users = len(set([g.user_id for g in GameHistory.query.filter_by(date=date).all()]))
            correct_guesses = len([g for g in GameHistory.query.filter_by(date=date, correct=True).all()])
            daily_report = [("Date", date), ("Total Users", total_users), ("Correct Guesses", correct_guesses)]

        if "report_user" in request.form:
            username = request.form["report_user"]
            user = User.query.filter_by(username=username).first()
            if user:
                games = GameHistory.query.filter_by(user_id=user.id).all()
                user_report = [(g.date, g.target_word, g.guessed_word, g.correct) for g in games]

    return render_template("admin.html", daily_report=daily_report, user_report=user_report)

# ----------------- Init DB -----------------
if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'initdb':
        with app.app_context():
            db.create_all()  # creates all tables

            # Add initial words
            words = ["APPLE","GRAPE","MANGO","PEACH","LEMON","BERRY","OLIVE","CHILI",
             "ONION","GUAVA","DATES","PLUMS","MELON","LYCHE","COCON","BEANS",
             "FIGGS","RAISE","PEARS","WHEAT"]
            for w in words:
                if not Word.query.filter_by(word=w).first():
                    db.session.add(Word(word=w))
            db.session.commit()
            print("Database initialized with sample words.")
    else:
        app.run(debug=True)



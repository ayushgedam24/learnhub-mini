"""Mini cloud-style learning platform: Flask JSON API + SQLite + static front end."""
import os
import sqlite3
from functools import wraps

from flask import Flask, g, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL,
    level TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enrollments (
    user_id INTEGER NOT NULL REFERENCES users(id),
    course_id INTEGER NOT NULL REFERENCES courses(id),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    PRIMARY KEY (user_id, course_id)
);
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses(id),
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    youtube_id TEXT NOT NULL,
    UNIQUE (course_id, position)
);
CREATE TABLE IF NOT EXISTS video_progress (
    user_id INTEGER NOT NULL REFERENCES users(id),
    video_id INTEGER NOT NULL REFERENCES videos(id),
    watched_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, video_id)
);
"""

SEED_COURSES = [
    ("Python for Beginners", "Variables, loops, functions and small scripts.", "Programming", "Beginner"),
    ("Intro to SQL", "Query and join relational tables with SQL.", "Data", "Beginner"),
    ("REST APIs with Flask", "Build JSON endpoints and test them.", "Back End", "Intermediate"),
    ("React Fundamentals", "Components, state and calling an API from the UI.", "Front End", "Intermediate"),
    ("Docker & Deployment", "Package an app in a container and ship it.", "Cloud & DevOps", "Intermediate"),
]

# Three YouTube videos per course. Each one is worth about a third of the course,
# so watching all three completes it (33% -> 67% -> 100%).
SEED_VIDEOS = {
    "Python for Beginners": [
        ("Python for Beginners", "eWRfhZUzrAc"),
        ("Python for Beginners: The Complete Course", "4M87qBgpafk"),
        ("Python for Beginners (Full Course 2026)", "Oz6nU0FQKzQ"),
    ],
    "Intro to SQL": [
        ("SQL Tutorial for Beginners [Ultimate Full Course]", "NTgejLheGeU"),
        ("SQL Tutorial - Full Database Course for Beginners", "b-84RCtduFA"),
        ("SQL Full Course for Beginners (2026)", "dTHO6sM3d6g"),
    ],
    "REST APIs with Flask": [
        ("Python REST API Tutorial - Building a Flask REST API", "GMppyAPbLYk"),
        ("Flask REST API - Build a Flask REST API with Python from scratch", "G3lPb6mlqTA"),
        ("Create RESTful APIs Using Python with Flask", "8H8BnxKXY6Q"),
    ],
    "React Fundamentals": [
        ("React JS - React Tutorial for Beginners", "Ke90Tje7VS0"),
        ("Learn React JS - Full Beginner's Tutorial", "x4rFhThSX04"),
        ("ReactJS Tutorial for Beginners 2025", "uHX3yh1ydxM"),
    ],
    "Docker & Deployment": [
        ("Docker Tutorial for Beginners", "pTFZFxd4hOI"),
        ("Docker Tutorial for Beginners: Full Course in 1 Hour (2026)", "fy9whHwIgVQ"),
        ("Docker Tutorial for Beginners - A Full DevOps Course", "fqMOX6JJhGo"),
    ],
}


def list_videos(db, course_id, user_id=None):
    rows = db.execute(
        """
        SELECT v.id, v.position, v.title, v.youtube_id,
               EXISTS (SELECT 1 FROM video_progress vp
                       WHERE vp.video_id = v.id AND vp.user_id = ?) AS watched
        FROM videos v
        WHERE v.course_id = ?
        ORDER BY v.position
        """,
        (user_id, course_id),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "position": r["position"],
            "title": r["title"],
            "youtube_id": r["youtube_id"],
            "watched": bool(r["watched"]),
        }
        for r in rows
    ]


def recompute_progress(db, user_id, course_id):
    """Course progress = share of its videos the learner has marked as watched."""
    total = db.execute("SELECT COUNT(*) FROM videos WHERE course_id = ?", (course_id,)).fetchone()[0]
    watched = db.execute(
        """
        SELECT COUNT(*) FROM video_progress vp
        JOIN videos v ON v.id = vp.video_id
        WHERE vp.user_id = ? AND v.course_id = ?
        """,
        (user_id, course_id),
    ).fetchone()[0]
    progress = round(100 * watched / total) if total else 0
    db.execute(
        "UPDATE enrollments SET progress = ? WHERE user_id = ? AND course_id = ?",
        (progress, user_id, course_id),
    )
    return progress


def create_app(db_path=None, secret_key=None):
    app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="")
    app.config["DATABASE"] = db_path or os.environ.get("DATABASE", os.path.join(BASE_DIR, "learning.db"))
    app.config["SECRET_KEY"] = secret_key or os.environ.get("SECRET_KEY", "dev-only-change-me")
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    # Create tables and seed data on start-up (idempotent).
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA)
        if db.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 0:
            db.executemany(
                "INSERT INTO courses (title, description, category, level) VALUES (?, ?, ?, ?)",
                SEED_COURSES,
            )
        if db.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0:
            for course_title, videos in SEED_VIDEOS.items():
                course = db.execute("SELECT id FROM courses WHERE title = ?", (course_title,)).fetchone()
                if course is None:
                    continue
                db.executemany(
                    "INSERT INTO videos (course_id, position, title, youtube_id) VALUES (?, ?, ?, ?)",
                    [(course["id"], i, title, yt) for i, (title, yt) in enumerate(videos, start=1)],
                )
        db.commit()

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return jsonify(error="Please log in first."), 401
            return view(*args, **kwargs)
        return wrapped

    def error(message, status):
        return jsonify(error=message), status

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    # ---- Accounts -------------------------------------------------------
    @app.post("/api/register")
    def register():
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        if not name or "@" not in email:
            return error("Name and a valid email are required.", 400)
        if len(password) < 8:
            return error("Password must be at least 8 characters.", 400)
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password)),
            )
            db.commit()
        except sqlite3.IntegrityError:
            return error("An account with that email already exists.", 409)
        session["user_id"] = cur.lastrowid
        return jsonify(id=cur.lastrowid, name=name, email=email), 201

    @app.post("/api/login")
    def login():
        data = request.get_json(silent=True) or {}
        email = (data.get("email") or "").strip().lower()
        row = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None or not check_password_hash(row["password_hash"], data.get("password") or ""):
            return error("Invalid email or password.", 401)
        session["user_id"] = row["id"]
        return jsonify(id=row["id"], name=row["name"], email=row["email"])

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/me")
    @login_required
    def me():
        row = get_db().execute(
            "SELECT id, name, email FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if row is None:
            session.clear()
            return error("Please log in first.", 401)
        return jsonify(dict(row))

    # ---- Catalogue ------------------------------------------------------
    @app.get("/api/courses")
    def list_courses():
        q = (request.args.get("q") or "").strip()
        sql = """
            SELECT c.id, c.title, c.description, c.category, c.level,
                   (SELECT COUNT(*) FROM videos v WHERE v.course_id = c.id) AS video_count
            FROM courses c
        """
        params = ()
        if q:
            sql += " WHERE c.title LIKE ? OR c.category LIKE ? OR c.description LIKE ?"
            params = (f"%{q}%",) * 3
        sql += " ORDER BY c.title"
        rows = get_db().execute(sql, params).fetchall()
        return jsonify([dict(r) for r in rows])

    @app.get("/api/courses/<int:course_id>/videos")
    def course_videos(course_id):
        db = get_db()
        if db.execute("SELECT 1 FROM courses WHERE id = ?", (course_id,)).fetchone() is None:
            return error("Course not found.", 404)
        return jsonify(list_videos(db, course_id, session.get("user_id")))

    # ---- Enrollment & progress -----------------------------------------
    @app.post("/api/courses/<int:course_id>/enroll")
    @login_required
    def enroll(course_id):
        db = get_db()
        if db.execute("SELECT 1 FROM courses WHERE id = ?", (course_id,)).fetchone() is None:
            return error("Course not found.", 404)
        try:
            db.execute(
                "INSERT INTO enrollments (user_id, course_id) VALUES (?, ?)",
                (session["user_id"], course_id),
            )
            db.commit()
        except sqlite3.IntegrityError:
            return error("You are already enrolled in this course.", 409)
        return jsonify(course_id=course_id, progress=0), 201

    @app.post("/api/courses/<int:course_id>/videos/<int:video_id>/watched")
    @login_required
    def set_watched(course_id, video_id):
        data = request.get_json(silent=True) or {}
        watched = data.get("watched")
        if not isinstance(watched, bool):
            return error("watched must be true or false.", 400)
        db = get_db()
        user_id = session["user_id"]
        if db.execute(
            "SELECT 1 FROM enrollments WHERE user_id = ? AND course_id = ?", (user_id, course_id)
        ).fetchone() is None:
            return error("Enroll in this course first.", 404)
        if db.execute(
            "SELECT 1 FROM videos WHERE id = ? AND course_id = ?", (video_id, course_id)
        ).fetchone() is None:
            return error("Video not found in this course.", 404)
        if watched:
            db.execute(
                "INSERT OR IGNORE INTO video_progress (user_id, video_id) VALUES (?, ?)",
                (user_id, video_id),
            )
        else:
            db.execute(
                "DELETE FROM video_progress WHERE user_id = ? AND video_id = ?",
                (user_id, video_id),
            )
        progress = recompute_progress(db, user_id, course_id)
        db.commit()
        return jsonify(course_id=course_id, video_id=video_id, watched=watched, progress=progress)

    @app.get("/api/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        user_id = session["user_id"]
        rows = db.execute(
            """
            SELECT c.id, c.title, c.category, c.level, e.progress
            FROM enrollments e JOIN courses c ON c.id = e.course_id
            WHERE e.user_id = ?
            ORDER BY c.title
            """,
            (user_id,),
        ).fetchall()
        courses = []
        for row in rows:
            course = dict(row)
            course["videos"] = list_videos(db, course["id"], user_id)
            courses.append(course)
        average = round(sum(c["progress"] for c in courses) / len(courses)) if courses else 0
        return jsonify(courses=courses, average_progress=average)

    return app


if __name__ == "__main__":
    create_app().run(debug=True, port=int(os.environ.get("PORT", 5000)))

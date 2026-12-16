"""Slovo — Russian practice with Flask and Jinja."""
import json
import os
import random
import re
import secrets
import sqlite3
import unicodedata
from collections import Counter
import click
from functools import lru_cache
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from flask import Flask, Response, abort, flash, g, redirect, render_template, request, send_file, session, url_for

from speech import AudioBusy, generate_audio, generate_offline_audio
from data.book_lessons import book_answers, load_book_lessons, normalize_book_answer
from data.catalog import read_book_lessons, read_courses, read_vocabulary, seed_catalog
from data.courses import COURSES
from data.fiches import build_sheets, sheet_lines
from data.alphabet import LETTERS, BY_LETTER
from data.learning import XP_PER_LEVEL, learning_state, sheet_level
from data.appearance import COLORS
from data.calendar_numbers import DAYS_CATEGORY, MONTHS_CATEGORY
from storage import initialize, backup_database
from postgres import Postgres, initialize_postgres
from accounts import install_accounts
from werkzeug.middleware.proxy_fix import ProxyFix
from security import private_directory, create_private_file, rate_limit

ROOT = Path(__file__).parent
CATALOG = json.loads((ROOT / "data/vocabulary.json").read_text(encoding="utf-8"))
WORDS = CATALOG["words"]
ILLUSTRATIONS = json.loads((ROOT / "data/illustrations.json").read_text(encoding="utf-8"))
BY_ID = {w["id"]: w for w in WORDS}
CATEGORIES = sorted({w["category"] for w in WORDS})
MODES = {"mixed": "Parcours mixte", "quiz": "Le bon mot", "dictation": "Dictée sonore", "listen_quiz": "Écoute et choisis", "type": "À toi d’écrire", "copy": "Copie active", "review": "Révision ciblée"}
THEMES = {"light": "Clair", "semi-light": "Semi-clair", "normal": "Normal", "semi-dark": "Semi-sombre", "full-dark": "Sombre intégral"}
VOICES = {"svetlana": "Svetlana · voix naturelle féminine", "dmitry": "Dmitry · voix naturelle masculine", "browser": "Voix du navigateur"}
SPEECH_RATES = {"slow": "Lent · pour décomposer", "normal": "Posé · recommandé", "fast": "Naturel · conversation"}
BOOK_LESSON_XP = 25


def normalize(value, strict=False):
    value = unicodedata.normalize("NFC", value.lower()).replace("\u0301", "")
    if not strict:
        value = value.replace("ё", "е")
    return " ".join(re.sub(r"[^\w\s]", "", value).split())


def index_vocabulary(vocabulary):
    words = vocabulary["words"]
    groups = {}
    for word in words:
        groups.setdefault(word["category"], []).append(word)
    return SimpleNamespace(words=words, sources=vocabulary["sources"], groups=groups,
                           categories=sorted(groups), by_id={word["id"]: word for word in words},
                           normalized={normalize(word["ru"]): word for word in words},
                           search={word["id"]: normalize(word["ru"]+" "+word["fr"]) for word in words})


LOCAL_VOCABULARY = index_vocabulary(CATALOG)


@lru_cache(maxsize=512)
def asset_version(filename):
    path = ROOT / "static" / filename
    try:
        stat = path.stat()
        return f"{stat.st_mtime_ns:x}-{stat.st_size:x}"
    except OSError:
        return None


def create_app(test_config=None):
    app = Flask(__name__)
    production = os.environ.get("SLOVO_ENV") == "production"
    data_dir = Path(os.environ.get("SLOVO_DATA_DIR", ROOT / "instance"))
    app.config.update(DATABASE=str(data_dir / "slovo.sqlite3"), SESSION_COOKIE_HTTPONLY=True,
                      POSTGRES_DSN=os.environ.get("SLOVO_POSTGRES_DSN", ""),
                      POSTGRES_HOST=os.environ.get("SLOVO_POSTGRES_HOST"),
                      SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=production,
                      PERMANENT_SESSION_LIFETIME=timedelta(days=7), SESSION_REFRESH_EACH_REQUEST=False,
                      MAX_CONTENT_LENGTH=16384, MAX_FORM_MEMORY_SIZE=16384, MAX_FORM_PARTS=30,
                      SECRET_KEY=os.environ.get("SECRET_KEY"), PRODUCTION=production,
                      ALLOW_REGISTRATION=os.environ.get("ALLOW_REGISTRATION", "1") == "1", PROGRESSION_ENABLED=True,
                      TRUSTED_HOSTS=[host.strip() for host in os.environ.get("SLOVO_HOSTS", "").split(",") if host.strip()] or None)
    if test_config:
        app.config.update(test_config)
    postgres_host = app.config["POSTGRES_HOST"]
    postgres_dsn = app.config["POSTGRES_DSN"]
    use_postgres = bool(postgres_host or postgres_dsn)
    postgres_options = dict(host=postgres_host, dbname=os.environ.get("SLOVO_POSTGRES_DB", "slovo"),
                            user=os.environ.get("SLOVO_POSTGRES_USER", "slovo"),
                            password=os.environ["SLOVO_POSTGRES_PASSWORD"]) if postgres_host else {}
    lesson_dir = ROOT / "data" / "book_lessons"
    local_lessons = [] if use_postgres else load_book_lessons(lesson_dir)
    app.jinja_env.auto_reload = app.debug

    @app.url_defaults
    def version_assets(endpoint, values):
        if endpoint == "static" and "filename" in values:
            values.setdefault("v", asset_version(values["filename"]))
    if app.config["PRODUCTION"]:
        app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_NAME="__Host-slovo",
                          SESSION_COOKIE_DOMAIN=None, SESSION_COOKIE_PATH="/", DEBUG=False)
        if not app.config["SECRET_KEY"] or len(app.config["SECRET_KEY"]) < 32:
            raise RuntimeError("Production : définis SECRET_KEY avec au moins 32 caractères aléatoires.")
        if not app.config["TRUSTED_HOSTS"]:
            raise RuntimeError("Production : définis SLOVO_HOSTS avec le nom de domaine autorisé.")
        if any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?", host)
               for host in app.config["TRUSTED_HOSTS"]):
            raise RuntimeError("Production : seuls des noms d’hôtes exacts sont autorisés.")
    if os.environ.get("SLOVO_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    instance = Path(app.config["DATABASE"]).parent
    private_directory(instance)
    key_path = instance / "secret.key"
    if not app.config["SECRET_KEY"] and not key_path.exists():
        try:
            with os.fdopen(create_private_file(key_path), "wb") as key_file:
                key_file.write(secrets.token_bytes(32))
        except FileExistsError:
            pass  # Another local process created the private key first.
    app.secret_key = app.config["SECRET_KEY"] or key_path.read_bytes()
    if os.name == "posix" and key_path.exists():
        key_path.chmod(0o600)

    def db():
        if "db" not in g:
            if use_postgres:
                g.db = Postgres(postgres_dsn, postgres_options)
            else:
                g.db = sqlite3.connect(app.config["DATABASE"], timeout=15)
                g.db.row_factory = sqlite3.Row
                g.db.execute("PRAGMA foreign_keys=ON")
        return g.db

    def vocabulary_index():
        if not use_postgres:
            return LOCAL_VOCABULARY
        if "vocabulary_index" not in g:
            g.vocabulary_index = index_vocabulary(read_vocabulary(db()))
        return g.vocabulary_index

    def content_courses():
        if "content_courses" not in g:
            source = read_courses(db()) if use_postgres else COURSES
            g.content_courses = build_sheets(source, vocabulary_index())
            xp = totals()["xp"]
            for sheet in g.content_courses:
                level = sheet_level(sheet)
                threshold = (level - 1) * XP_PER_LEVEL
                unlocked = not app.config["PROGRESSION_ENABLED"] or xp >= threshold
                read = sheet["slug"] in completed_courses()
                sheet["access"] = dict(level=level, xp=threshold, remaining=max(0, threshold-xp),
                                       unlocked=unlocked or read, read=read, trainable=unlocked and read)
        return g.content_courses

    def find_sheet(slug):
        return next((item for item in content_courses() if item["slug"] == slug), None)

    def content_book_lessons():
        if "content_book_lessons" not in g:
            g.content_book_lessons = read_book_lessons(db()) if use_postgres else local_lessons
        return g.content_book_lessons

    def content_book_index():
        if "content_book_index" not in g:
            g.content_book_index = {lesson["slug"]: index for index, lesson in enumerate(content_book_lessons())}
        return g.content_book_index

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop("db", None)
        if connection:
            connection.close()

    with app.app_context():
        sqlite_path = Path(app.config["DATABASE"])
        if use_postgres:
            initialize_postgres(db(), sqlite_path,
                                lambda connection: seed_catalog(connection, CATALOG, COURSES, load_book_lessons(lesson_dir)))
        else:
            initialize(db(), sqlite_path)
            if os.name == "posix":
                sqlite_path.chmod(0o600)

    @app.before_request
    def require_secure_transport():
        if app.config["PRODUCTION"] and not request.is_secure and request.endpoint != "health":
            abort(400, "Une connexion HTTPS est requise.")

    install_accounts(app, db, use_postgres)

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
            response.vary.add("Cookie")
        elif response.status_code in (200, 304) and request.args.get("v") == asset_version(request.view_args["filename"]):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        if app.config["PRODUCTION"] and request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if response.status_code == 429 and "Retry-After" not in response.headers:
            response.headers["Retry-After"] = "900"
        return response

    @app.get("/health")
    def health():
        db().execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.cli.command("backup")
    @click.argument("destination", type=click.Path(path_type=Path))
    def backup(destination):
        """Create a consistent, verified database backup (all accounts)."""
        if use_postgres:
            raise click.ClickException("Pour PostgreSQL, utilise pg_dump (voir DEPLOYMENT.md).")
        try:
            backup_database(db(), destination)
        except (OSError, RuntimeError) as error:
            raise click.ClickException(str(error))
        click.echo("Sauvegarde vérifiée : " + str(destination))

    def user_id():
        return g.user["id"]

    def settings():
        if not g.get("user"):
            return dict(name="Visiteur", theme="normal", accent_color="blue", sound=0, voice="svetlana", speech_rate="normal", browser_voice="", volume=100, keyboard_open=0)
        if "profile" not in g:
            g.profile = dict(db().execute("SELECT * FROM settings WHERE id=?", (user_id(),)).fetchone())
        return g.profile

    def totals():
        if "totals" not in g:
            today = date.today().isoformat()
            g.totals = dict(db().execute("""SELECT COALESCE(SUM(xp),0) xp,COUNT(*) n,
                COALESCE(SUM(correct),0) good, COALESCE(SUM(CASE WHEN day=? THEN xp ELSE 0 END),0) today
                FROM answers WHERE user_id=?""", (today, user_id())).fetchone())
            lesson_days = book_completion_days()
            g.totals["xp"] += sum(lesson_days.values()) * BOOK_LESSON_XP
            g.totals["today"] += lesson_days[today] * BOOK_LESSON_XP
        return g.totals

    def stats():
        if not g.get("user"):
            return dict(xp=0, streak=0, level=1)
        if "stats" in g:
            return g.stats
        today = date.today().isoformat()
        total = totals()
        days = {r[0] for r in db().execute("SELECT DISTINCT day FROM answers WHERE user_id=?", (user_id(),))}
        days.update(book_completion_days())
        streak, d = 0, date.today()
        if d.isoformat() not in days:
            d -= timedelta(days=1)
        while d.isoformat() in days:
            streak += 1
            d -= timedelta(days=1)
        mastery = db().execute("""SELECT COALESCE(SUM(CASE WHEN chain>=3 THEN 1 ELSE 0 END),0) learned,
            COALESCE(SUM(CASE WHEN attempts>0 AND due<=? THEN 1 ELSE 0 END),0) due
            FROM mastery WHERE user_id=?""",(today,user_id())).fetchone()
        g.stats = dict(xp=total["xp"], count=total["n"], accuracy=round(total["good"] / total["n"] * 100) if total["n"] else 0,
                    level=1+total["xp"]//XP_PER_LEVEL, level_progress=total["xp"]%XP_PER_LEVEL, streak=streak,
                    today=total["today"], mastered=mastery["learned"], due=mastery["due"],
                    sessions=db().execute("SELECT COUNT(*) FROM runs WHERE user_id=? AND finished IS NOT NULL", (user_id(),)).fetchone()[0])
        return g.stats

    @app.before_request
    def csrf():
        if request.endpoint in ("static", "health"):
            return
        session.setdefault("csrf", secrets.token_hex(24))
        if request.method == "POST" and not secrets.compare_digest(session["csrf"].encode(), request.form.get("csrf", "").encode()):
            abort(400, "Formulaire expiré. Rechargez la page puis réessayez.")

    @app.before_request
    def limit_account_work():
        if not g.get("user") or request.endpoint in (None, "static", "health"):
            return
        audio_endpoints = ("audio", "letter_audio", "course_audio", "book_lesson_audio", "sheet_audio", "passage_audio")
        policies = {**dict.fromkeys(audio_endpoints, (240, 60)), "start": (30, 600),
                    "export": (10, 60), "check_answer": (600, 60),
                    "answer": (180, 60), "next_question": (180, 60)}
        if request.method == "POST" or request.endpoint in policies:
            limit, seconds = policies.get(request.endpoint, (120, 60))
            scope = "audio" if request.endpoint in audio_endpoints else request.endpoint
            rate_limit(db(), app.secret_key, "account-" + scope, user_id(), limit, seconds)

    @app.context_processor
    def common():
        learning = progression()
        return dict(profile=settings(), stats=stats(), categories=vocabulary_index().categories, modes=MODES,
                    account=g.get("user"), allow_registration=app.config["ALLOW_REGISTRATION"],
                    csrf_token=session.get("csrf"), total_words=len(vocabulary_index().words), sources=vocabulary_index().sources,
                    themes=THEMES, colors=COLORS, voices=VOICES, speech_rates=SPEECH_RATES, illustrations=ILLUSTRATIONS,
                    learning=learning, practice_mode="mixed" if learning["modes"]["mixed"]["unlocked"] else "quiz")

    def progression():
        if "learning" not in g:
            xp = totals()["xp"] if g.get("user") else 0
            g.learning = learning_state(xp, app.config["PROGRESSION_ENABLED"])
            for category in vocabulary_index().categories:
                g.learning["topics"].setdefault(category, dict(xp=0, unlocked=True, remaining=0))
        return g.learning

    @app.get("/")
    def home():
        if request.args.get("access") in ("available", "locked"):
            return redirect(url_for("training", access=request.args["access"], _anchor="entrainements"))
        next_index = next_book_lesson_index()
        next_lesson = content_book_lessons()[next_index] if next_index < len(content_book_lessons()) else None
        return render_template("home.html", next_lesson=next_lesson, lesson_count=len(content_book_lessons()),
                               completed_lessons=next_index, active_run=active_training(), review_count=review_count())

    def training_scope():
        """Resolve the current account's eligible words once per request, including distractors."""
        if "training_scope" not in g:
            sheets = [s for s in content_courses() if s["words"] and s["access"]["trainable"]]
            words = {w["id"]: w for sheet in sheets for w in sheet["words"]}
            g.training_scope = SimpleNamespace(sheets=sheets, words=words,
                                               ru={w["ru"] for w in words.values()},
                                               fr={w["fr"] for w in words.values()})
        return g.training_scope

    def run_available(run):
        # Older sessions may have been created before the reading prerequisite.
        if run["finished"]:
            return True
        scope = training_scope()
        questions = json.loads(run["questions"])
        if not questions:
            return False
        slug = questions[0].get("sheet")
        if slug and not any(s["slug"] == slug for s in scope.sheets):
            return False
        for question in questions:
            if question["word_id"] not in scope.words:
                return False
            labels = scope.fr if question["kind"] == "quiz" and not question.get("choose_russian") else scope.ru
            if not labels.issuperset(question.get("options", [])):
                return False
        return True

    def review_count():
        eligible = training_scope().words
        return sum(row[0] in eligible for row in db().execute(
            "SELECT word_id FROM mastery WHERE user_id=? AND due<=?", (user_id(), date.today().isoformat())))

    def active_training():
        run = db().execute("SELECT id,questions,finished FROM runs WHERE user_id=? AND finished IS NULL ORDER BY started DESC LIMIT 1",
                           (user_id(),)).fetchone()
        return run if run and run_available(run) else None

    def require_reading(sheet=None):
        if sheet and sheet["access"]["remaining"] and app.config["PROGRESSION_ENABLED"]:
            flash(f"Cet entraînement se débloque au niveau {sheet['access']['level']}.")
            return redirect(url_for("courses"))
        if sheet and course_available(sheet):
            flash("Confirme la lecture de cette fiche avant de t’entraîner.")
            return redirect(url_for("course", slug=sheet["slug"]))
        flash("Lis une fiche déverrouillée et confirme sa lecture avant de t’entraîner.")
        return redirect(url_for("courses"))

    @app.get("/entrainements")
    def training():
        foundation = request.args.get("foundation")
        if foundation:
            sheet = find_sheet(foundation)
            if not sheet or sheet["category"] or not course_available(sheet):
                abort(404)
            if not sheet["access"]["trainable"]:
                return require_reading(sheet)
            return render_template("foundation_test.html", sheet=sheet)
        category_stats = []
        scope = training_scope()
        mastery = {r["word_id"]: r["chain"] for r in db().execute("SELECT * FROM mastery WHERE user_id=?", (user_id(),))}
        for category, group in vocabulary_index().groups.items():
            eligible = [w for w in group if w["id"] in scope.words]
            first = min((s for s in content_courses() if s["category"] == category and s["words"]),
                        key=lambda s: s["access"]["level"], default=None)
            access = dict(first["access"] if first else progression()["topics"][category],
                          unlocked=bool(eligible))
            category_stats.append(dict(name=category, count=len(eligible), access=access, first=first,
                                       mastered=sum(mastery.get(w["id"], 0)>=3 for w in eligible)))
        category_stats.sort(key=lambda group: (group["access"]["xp"], group["name"]))
        return render_template("training.html", groups=category_stats, sheets=scope.sheets, active_run=active_training(), review_count=review_count())

    @app.get("/courses")
    def courses():
        course_groups = {"available": [], "locked": []}
        for item in content_courses():
            status = "available" if course_available(item) else "locked"
            course_groups[status].append(item)
        for group in course_groups.values():
            group.sort(key=lambda s: s["access"]["level"])
        locked = course_groups["locked"]
        next_access = locked[0]["access"] if locked else None
        next_sheets = [s for s in locked if s["access"]["level"] == next_access["level"]]
        last = session.get("last_sheet")
        available = course_groups["available"]
        resume = next((s for s in available if s["slug"] == last), None)
        suggested = next((s for s in available if s["slug"] not in completed_courses()), None)
        return render_template("courses.html", courses=content_courses(), course_groups=course_groups,
                               resume=resume, suggested=suggested, xp_per_level=XP_PER_LEVEL,
                               next_access=next_access, next_sheets=next_sheets,
                               completed={item["slug"] for item in content_courses()} & completed_courses().keys())

    @app.get("/courses/reperes")
    def course_reference():
        return render_template("course_reference.html")

    def completed_courses():
        if "completed_courses" not in g:
            g.completed_courses = dict(db().execute("SELECT slug, completed FROM course_progress WHERE user_id=?", (user_id(),)))
        return g.completed_courses

    def book_completion_days():
        if "book_completion_days" not in g:
            g.book_completion_days = Counter(completed[:10] for slug, completed in completed_courses().items()
                                             if slug.startswith("livre:"))
        return g.book_completion_days

    def next_book_lesson_index():
        completed = completed_courses()
        return next((index for index, lesson in enumerate(content_book_lessons())
                     if lesson["progress_key"] not in completed), len(content_book_lessons()))

    @app.get("/courses/livre")
    def book_path():
        lessons = content_book_lessons()
        if not lessons:
            return render_template("book_path.html", lessons=[], next_index=0)
        index = min(next_book_lesson_index(), len(lessons)-1)
        return book_lesson(lessons[index]["slug"])

    @app.route("/courses/livre/<slug>", methods=["GET", "POST"])
    def book_lesson(slug):
        index = content_book_index().get(slug)
        if index is None:
            abort(404)
        next_index = next_book_lesson_index()
        if index > next_index:
            flash(f"Valide d’abord la leçon {next_index + 1} pour poursuivre le parcours.")
            return redirect(url_for("book_path"))

        lesson = content_book_lessons()[index]
        completed = index < next_index
        groups = {f"exercices-{group['first']}": group for group in lesson.get("exercises", [])}
        tabs = {"texte": "Texte et traduction", "cours": "Leçon"}
        for number, (key, group) in enumerate(groups.items(), 1):
            instruction = group["title"].partition(" · ")[2] or group["title"]
            tabs[key] = f"Exercice {number} · {instruction}"
        tabs["validation"] = "Quiz de validation"
        if completed:
            tabs["resultats"] = "Résultats"
        section = request.args.get("section", "texte")
        if section == "resultats" and not completed:
            return redirect(url_for("book_lesson", slug=slug, section="validation"))
        if section not in tabs:
            abort(404)
        group = groups.get(section)
        quiz_state = session.get("book_quiz", {})
        quiz_answers = {}
        if quiz_state.get("slug") == slug:
            quiz_answers = {str(number): question["correct"]
                            for number, question in enumerate(lesson["quiz"], 1)
                            if number in quiz_state.get("passed", [])}
            quiz_answers.update(quiz_state.get("answers", {}))
        if request.method == "POST":
            anchor = None
            if group:
                rows = []
                for number, question in enumerate(group["items"], group["first"]):
                    field = f"answer_{number}"
                    if "choices" in question:
                        selection = request.form.get(field, type=int)
                        if selection is None or not 0 <= selection < len(question["choices"]):
                            continue
                        reply = question["choices"][selection]
                        correct = selection in question["correct"]
                    else:
                        reply = request.form.get(field, "")[:500].strip()
                        if not reply:
                            continue
                        normalized = normalize_book_answer(reply, group["language"])
                        correct = bool(normalized) and normalized in {
                            normalize_book_answer(answer, group["language"]) for answer in question["answers"]
                        }
                    rows.append((user_id(), slug, number, reply, int(correct)))
                if rows:
                    db().executemany("""INSERT INTO book_exercise_results (user_id, slug, exercise_number, reply, correct)
                                        VALUES (?, ?, ?, ?, ?) ON CONFLICT(user_id, slug, exercise_number)
                                        DO UPDATE SET reply=excluded.reply, correct=excluded.correct""", rows)
                    db().commit()
                    anchor = "bilan-correction"
                else:
                    flash("Saisis au moins une réponse pour corriger cet exercice.")
            elif section == "validation" and not completed:
                for number, question in enumerate(lesson["quiz"], 1):
                    selection = request.form.get(f"answer_{number}", type=int)
                    if selection is not None and 0 <= selection < len(question["choices"]):
                        quiz_answers[str(number)] = selection
                if all(quiz_answers.get(str(number)) == question["correct"]
                       for number, question in enumerate(lesson["quiz"], 1)):
                    before = totals()["xp"]
                    session.pop("book_quiz", None)
                    db().execute("INSERT INTO course_progress(user_id,slug,completed) VALUES(?,?,?) ON CONFLICT DO NOTHING",
                                 (user_id(), lesson["progress_key"], datetime.now().isoformat()))
                    db().commit()
                    unlocked = sheet_unlocks(before, before + BOOK_LESSON_XP)
                    if unlocked:
                        flash(" · ".join(unlocked))
                    return redirect(url_for("book_lesson", slug=slug, section="resultats"), code=303)
                session["book_quiz"] = dict(slug=slug, answers=quiz_answers)
                if quiz_answers:
                    anchor = "bilan-correction"
                else:
                    flash("Choisis au moins une réponse avant de valider le quiz.")
            else:
                abort(405)
            return redirect(url_for("book_lesson", slug=slug, section=section, _anchor=anchor), code=303)

        following = content_book_lessons()[index + 1] if completed and index + 1 < len(content_book_lessons()) else None
        results = {row["exercise_number"]: row for row in db().execute(
            "SELECT exercise_number, reply, correct FROM book_exercise_results WHERE user_id=? AND slug=?",
            (user_id(), slug),
        )}
        exercise_numbers = lesson["exercise_numbers"]
        results = {number: result for number, result in results.items() if number in exercise_numbers}
        group_results = [results[number] for number in range(group["first"], group["first"] + len(group["items"]))
                         if number in results] if group else []
        quiz_correct = sum(quiz_answers.get(str(number)) == question["correct"]
                           for number, question in enumerate(lesson["quiz"], 1))
        return render_template("book_lesson.html", lesson=lesson, tabs=tabs, section=section, completed=completed,
                               lessons=content_book_lessons(), next_index=next_index, groups=groups,
                               number=index + 1, count=len(content_book_lessons()), following=following,
                               total=len(exercise_numbers), results=results, quiz_answers=quiz_answers,
                               correct_count=sum(row["correct"] for row in results.values()), lesson_xp=BOOK_LESSON_XP,
                               group_answered=len(group_results), group_correct=sum(row["correct"] for row in group_results),
                               quiz_correct=quiz_correct,
                               group=group, answers_for=book_answers)

    @app.get("/courses/livre/<slug>/revision")
    def book_review(slug):
        return redirect(url_for("book_lesson", slug=slug, section=request.args.get("section", "resultats")))

    def course_available(item):
        return item["access"]["unlocked"]

    def sheet_unlocks(before, after):
        if not app.config["PROGRESSION_ENABLED"] or before // XP_PER_LEVEL == after // XP_PER_LEVEL:
            return []
        unlocked = [s["title"] for s in content_courses() if before < s["access"]["xp"] <= after
                    and s["slug"] not in completed_courses()]
        return [f"Niveau {1 + after // XP_PER_LEVEL}", *unlocked]

    @app.get("/courses/<slug>")
    def course(slug):
        curriculum = sorted(content_courses(), key=lambda s: s["access"]["level"])
        index = next((i for i, item in enumerate(curriculum) if item["slug"] == slug), None)
        if index is None:
            abort(404)
        item = curriculum[index]
        if not course_available(item):
            access = item["access"]
            flash(f"Fiche disponible au niveau {access['level']}. Encore {access['remaining']} XP à gagner.")
            return redirect(url_for("courses"))
        session["last_sheet"] = slug
        examples = [vocabulary_index().normalized[normalize(value)] for value in item["examples"]
                    if normalize(value) in vocabulary_index().normalized]
        reference = item["words"] if item["category"] in (DAYS_CATEGORY, MONTHS_CATEGORY) else []
        modes = [name for name, mode in progression()["modes"].items() if mode["unlocked"] and name != "review"]
        lines = sheet_lines(item)
        following = curriculum[index + 1] if index + 1 < len(curriculum) else None
        return render_template("course.html", course=item, examples=examples,
                               reference_words=reference, calendar_modes=modes,
                               audio_indexes={text: i for i, text in enumerate(lines)},
                               completed=item["access"]["read"],
                               number=index + 1, count=len(curriculum),
                               previous=next((x for x in reversed(curriculum[:index]) if course_available(x)), None),
                               following=following, following_unlocked=not following or course_available(following))

    @app.post("/courses/<slug>/complete")
    def complete_course(slug):
        item = find_sheet(slug)
        if item is None:
            abort(404)
        if not course_available(item):
            flash("Cette fiche est encore verrouillée. Gagne des XP pour la débloquer.")
            return redirect(url_for("courses"))
        db().execute("INSERT INTO course_progress(user_id,slug,completed) VALUES(?,?,?) ON CONFLICT DO NOTHING",
                     (user_id(), slug, datetime.now().isoformat()))
        db().commit()
        if not item["access"]["read"]:
            flash("Fiche lue. Tu peux maintenant t’entraîner sur son contenu.")
        return redirect(url_for("course", slug=slug))

    @app.post("/settings/interface")
    def save_interface():
        changes = {}
        for field, minimum, maximum in (("volume", 0, 100), ("keyboard_open", 0, 1), ("strict", 0, 1), ("sound", 0, 1), ("goal", 30, 150), ("length", 5, 20)):
            if field in request.form:
                try:
                    value = int(request.form[field])
                except ValueError:
                    abort(400)
                if not minimum <= value <= maximum:
                    abort(400)
                if field == "goal" and value not in (30, 50, 100, 150) or field == "length" and value not in (5, 10, 15, 20):
                    abort(400)
                changes[field] = value
        for field, choices in (("theme", THEMES), ("accent_color", COLORS), ("voice", VOICES), ("speech_rate", SPEECH_RATES)):
            if field in request.form:
                if request.form[field] not in choices:
                    abort(400)
                changes[field] = request.form[field]
        if "name" in request.form:
            changes["name"] = request.form["name"].strip()[:40] or "Explorateur"
        if "browser_voice" in request.form:
            changes["browser_voice"] = request.form["browser_voice"][:300]
        if not changes:
            abort(400)
        db().execute("""UPDATE settings SET volume=COALESCE(?,volume),keyboard_open=COALESCE(?,keyboard_open),
                     name=COALESCE(?,name),goal=COALESCE(?,goal),length=COALESCE(?,length),strict=COALESCE(?,strict),
                     sound=COALESCE(?,sound),theme=COALESCE(?,theme),voice=COALESCE(?,voice),
                     speech_rate=COALESCE(?,speech_rate),browser_voice=COALESCE(?,browser_voice),accent_color=COALESCE(?,accent_color) WHERE id=?""",
                     tuple(changes.get(field) for field in ("volume", "keyboard_open", "name", "goal", "length", "strict", "sound", "theme", "voice", "speech_rate", "browser_voice", "accent_color")) + (user_id(),))
        db().commit()
        return {"saved": True}

    @app.post("/start")
    def start():
        mode = request.form.get("mode", "mixed")
        category = request.form.get("category", "")
        slug = request.form.get("sheet", "")
        sheet = find_sheet(slug) if slug else None
        if slug:
            if not sheet or not sheet["words"] or (category and category != sheet["category"]):
                abort(400)
            if not course_available(sheet):
                flash(f"Ce quiz se débloque au niveau {sheet['access']['level']}. Encore {sheet['access']['remaining']} XP.")
                return redirect(url_for("courses"))
            if not sheet["access"]["trainable"]:
                return require_reading(sheet)
            category = sheet["category"]
        if mode not in MODES or category and category not in vocabulary_index().categories:
            abort(400)
        learning = progression()
        locks = [learning["modes"][mode]] + ([learning["topics"][category]] if category else [])
        if any(not item["unlocked"] for item in locks):
            required = max(item["xp"] for item in locks)
            flash(f"Ce quiz se débloque à {required} XP. Encore {required-learning['xp']} XP à gagner sur les exercices disponibles !")
            return redirect(url_for("training"))
        unlocked_words = list(training_scope().words.values())
        pool = list(sheet["words"]) if sheet else [w for w in unlocked_words if not category or w["category"] == category]
        if not pool:
            first = min((s for s in content_courses() if s["category"] == category and s["words"]),
                        key=lambda s: s["access"]["level"], default=None)
            return require_reading(first)
        choices_pool = pool if category and len(pool) >= 4 else unlocked_words
        records = {r["word_id"]: dict(r) for r in db().execute("SELECT * FROM mastery WHERE user_id=?", (user_id(),))}
        if mode == "review":
            pool = [w for w in pool if w["id"] in records and records[w["id"]]["due"] and records[w["id"]]["due"] <= date.today().isoformat()]
            if not pool:
                flash("Aucun mot à réviser pour le moment. Lance un parcours pour commencer !")
                return redirect(url_for("training"))
        random.shuffle(pool)
        # Prioritize due words, then unseen words, then already learned words.
        pool.sort(key=lambda w: 0 if (records.get(w["id"], {}).get("due") or "9999") <= date.today().isoformat() else (1 if not records.get(w["id"], {}).get("attempts") else 2))
        questions = []
        sheet_test = bool(sheet and mode == "quiz")
        limit = len(pool) if sheet_test else settings()["length"]
        if sheet_test and sheet.get("verbs"):
            # Two conjugated forms per verb, including the possession construction.
            forms = {w["ru"]: w for w in pool}
            pool = []
            for v in sheet["verbs"]:
                rows = [forms[ru] for ru, _ in v["rows"] if ru in forms]
                random.shuffle(rows)
                pool.extend(rows[:2])
            random.shuffle(pool)
        for word in pool[:limit]:
            # Exercise variety is not a security decision; run IDs use secrets.
            kind = random.choice(["quiz", "type"]) if mode in ("mixed", "review") else mode  # nosec B311
            options = []
            if sheet_test:
                distractors = [w["ru"] for w in choices_pool if w["fr"] != word["fr"] and w["ru"] != word["ru"]]
                random.shuffle(distractors)
                options = [word["ru"], *distractors[:3]]
                random.shuffle(options)
            elif kind == "quiz":
                distractors = [w for w in choices_pool if w["fr"] != word["fr"]]
                near = [w for w in distractors if w["category"] == word["category"]]
                random.shuffle(near)
                random.shuffle(distractors)
                labels = [word["fr"]]
                for w in near + distractors:
                    if w["fr"] not in labels:
                        labels.append(w["fr"])
                    if len(labels) == 4:
                        break
                random.shuffle(labels)
                options = labels
            elif kind == "listen_quiz":
                near = [w for w in choices_pool if w["id"] != word["id"] and w["category"] == word["category"]]
                rest = [w for w in choices_pool if w["id"] != word["id"]]
                random.shuffle(near)
                random.shuffle(rest)
                options = [word["ru"]]
                for candidate in near + rest:
                    if normalize(candidate["ru"]) not in {normalize(label) for label in options}:
                        options.append(candidate["ru"])
                    if len(options) == 4:
                        break
                random.shuffle(options)
            question = dict(word_id=word["id"], kind=kind, options=options)
            if sheet_test:
                question["choose_russian"] = True
                if sheet["slug"] in ("questions", "mots-interrogatifs"):
                    row = sheet["dialogues"][sheet["words"].index(word)]
                    question["prompt"] = row[3].replace(row[0], "___", 1)
                    question["translation"] = row[4]
            questions.append(question)
        if not questions:
            abort(400)
        if sheet:
            questions[0]["sheet"] = slug
        run_id = secrets.token_hex(16)
        db().execute("INSERT INTO runs(id,user_id,mode,category,questions,started) VALUES(?,?,?,?,?,?)",
                     (run_id, user_id(), mode, category, json.dumps(questions), datetime.now().isoformat()))
        db().commit()
        session["run_id"] = run_id
        return redirect(url_for("practice"))

    def get_run():
        run = db().execute("SELECT * FROM runs WHERE id=? AND user_id=?", (session.get("run_id", ""), user_id())).fetchone()
        if not run:
            run = db().execute("SELECT * FROM runs WHERE user_id=? AND finished IS NULL ORDER BY started DESC LIMIT 1", (user_id(),)).fetchone()
            if run:
                session["run_id"] = run["id"]
        if not run:
            return None
        if not run_available(run):
            if request.endpoint == "practice":
                flash("Cette session contient des mots de fiches à débloquer ou à lire. Tes résultats restent enregistrés.")
            return None
        return dict(run)

    @app.get("/practice")
    def practice():
        run = get_run()
        if not run:
            return redirect(url_for("training"))
        questions = json.loads(run["questions"])
        if run["finished"]:
            return render_template("result.html", run=run, length=len(questions), sheet_slug=questions[0].get("sheet"))
        question = questions[run["position"]]
        word = vocabulary_index().by_id[question["word_id"]]
        feedback = json.loads(run["feedback"]) if run["feedback"] else None
        # Do not expose the answer for translation exercises before submission.
        public_word = dict(word) if question["kind"] != "type" or feedback else {"fr": word["fr"], "category": word["category"]}
        if question.get("choose_russian") and not feedback:
            public_word = {"fr": word["fr"], "category": word["category"]}
        if question["kind"] in ("dictation", "listen_quiz") and not feedback:
            public_word = {"id": word["id"]}
        return render_template("practice.html", run=run, question=question, word=public_word, feedback=feedback, length=len(questions))

    @app.get("/listening/<run_id>/<int:position>/text")
    def listening_text(run_id, position):
        """Supply text only on demand for the explicitly selected browser voice."""
        run = get_run()
        if not run or run["id"] != run_id or run["position"] != position or run["finished"]:
            abort(404)
        question = json.loads(run["questions"])[position]
        if question["kind"] not in ("dictation", "listen_quiz"):
            abort(404)
        return {"text": vocabulary_index().by_id[question["word_id"]]["ru"]}

    @app.post("/check-answer")
    def check_answer():
        """Check a draft without scoring it or revealing the expected answer."""
        run = get_run()
        if not run or run["finished"] or run["feedback"] or request.form.get("run_id") != run["id"] or request.form.get("position") != str(run["position"]):
            return {"matches": False, "stale": True}
        question = json.loads(run["questions"])[run["position"]]
        if question["kind"] not in ("type", "copy", "dictation"):
            return {"matches": False}
        value = request.form.get("answer", "").strip()[:500]
        expected = vocabulary_index().by_id[question["word_id"]]["ru"]
        strict = settings()["strict"]
        response = app.json.response({"matches": bool(value) and normalize(value, strict) == normalize(expected, strict)})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/answer")
    def answer():
        # A transaction serializes duplicate tabs / repeated submissions.
        lock_training()
        run = get_run()
        if not run or run["finished"] or run["feedback"]:
            return redirect(url_for("practice"))
        if request.form.get("position") != str(run["position"]) or request.form.get("run_id") != run["id"]:
            return redirect(url_for("practice"))
        question = json.loads(run["questions"])[run["position"]]
        word = vocabulary_index().by_id[question["word_id"]]
        value = request.form.get("answer", "").strip()[:500]
        if not value and question["kind"] in ("quiz", "listen_quiz"):
            flash("Choisis une réponse ou saisis le mot en russe.")
            return redirect(url_for("practice"))
        correct = value == word["fr"] if question["kind"] == "quiz" else normalize(value, settings()["strict"]) == normalize(word["ru"], settings()["strict"])
        if question["kind"] == "listen_quiz" or question.get("choose_russian"):
            correct = value in question["options"] and value == word["ru"]
        combo = run["combo"]+1 if correct else 0
        xp = (10 if question["kind"] in ("quiz", "listen_quiz") else 15) + min(combo-1, 5)*2 if correct else 0
        old = db().execute("SELECT * FROM mastery WHERE user_id=? AND word_id=?", (user_id(), word["id"])).fetchone()
        chain = (old["chain"] if old else 0)+1 if correct else 0
        due = (date.today()+timedelta(days=[0,1,3,7,14,30][min(chain,5)])).isoformat()
        db().execute("""INSERT INTO mastery(user_id,word_id,attempts,correct,chain,due) VALUES(?,?,1,?,?,?)
            ON CONFLICT(user_id,word_id) DO UPDATE SET attempts=mastery.attempts+1, correct=mastery.correct+excluded.correct,chain=excluded.chain,due=excluded.due""",
            (user_id(), word["id"], int(correct), chain, due))
        auto_advance = bool(question["kind"] in ("type", "copy", "dictation") and request.form.get("auto_advance") == "1")
        learning = progression()
        unlocks = [stage["title"] for stage in learning["stages"] if learning["xp"] < stage["xp"] <= learning["xp"]+xp]
        unlocks += [MODES[mode] for mode, access in learning["modes"].items() if learning["xp"] < access["xp"] <= learning["xp"]+xp]
        unlocks += sheet_unlocks(learning["xp"], learning["xp"] + xp)
        feedback = json.dumps(dict(correct=correct, answer=word["ru"], french=word["fr"], input=value, xp=xp, auto_advance=auto_advance, lost_combo=run["combo"] if not correct else 0, unlocks=unlocks))
        db().execute("INSERT INTO answers(user_id,run_id,position,word_id,correct,xp,day) VALUES(?,?,?,?,?,?,?)",
                     (user_id(),run["id"],run["position"],word["id"],int(correct),xp,date.today().isoformat()))
        db().execute("UPDATE runs SET xp=xp+?,correct=correct+?,combo=?,feedback=? WHERE id=? AND user_id=?", (xp,int(correct),combo,feedback,run["id"],user_id()))
        db().commit()
        g.pop("learning", None)
        g.pop("totals", None)
        g.pop("stats", None)
        return practice() if request.headers.get("X-Slovo-Transition") == "1" else redirect(url_for("practice"))

    @app.post("/next")
    def next_question():
        lock_training()
        run = get_run()
        if run and run["feedback"] and request.form.get("position") == str(run["position"]) and request.form.get("run_id") == run["id"]:
            position = run["position"]+1
            finished = datetime.now().isoformat() if position >= len(json.loads(run["questions"])) else None
            db().execute("UPDATE runs SET position=?,feedback=NULL,finished=? WHERE id=? AND user_id=?", (position,finished,run["id"],user_id()))
            db().commit()
        return practice() if request.headers.get("X-Slovo-Transition") == "1" else redirect(url_for("practice"))

    def lock_training():
        if use_postgres:
            # A separate operator account or learner can keep writing in parallel.
            db().execute("SELECT id FROM users WHERE id=? FOR NO KEY UPDATE", (user_id(),))
        else:
            db().execute("BEGIN IMMEDIATE")

    @app.get("/vocabulary")
    def vocabulary():
        query = request.args.get("q", "").strip()[:100]
        category = request.args.get("category", "")
        status = request.args.get("status", "")
        search = normalize(query)
        progress = {r["word_id"]: dict(r) for r in db().execute("SELECT * FROM mastery WHERE user_id=?", (user_id(),))}
        words = []
        for w in vocabulary_index().words:
            p = progress.get(w["id"], {})
            if category and w["category"] != category:
                continue
            if search and search not in vocabulary_index().search[w["id"]]:
                continue
            if status == "favorites" and not p.get("favorite"):
                continue
            if status == "mastered" and p.get("chain", 0)<3:
                continue
            if status == "review" and not (p.get("due") and p["due"] <= date.today().isoformat()):
                continue
            words.append(dict(**w, progress=p))
        count = len(words)
        pages = max(1, (count+35)//36)
        page = max(1, min(pages, request.args.get("page", 1, type=int) or 1))
        offset = (page-1)*36
        return render_template("vocabulary.html", words=words[offset:offset+36], query=query, category=category,
                               status=status, result_count=count, page=page, pages=pages, offset=offset)

    @app.post("/favorite/<int:word_id>")
    def favorite(word_id):
        if word_id not in vocabulary_index().by_id:
            abort(404)
        db().execute("INSERT INTO mastery(user_id,word_id,favorite) VALUES(?,?,1) ON CONFLICT(user_id,word_id) DO UPDATE SET favorite=1-mastery.favorite", (user_id(),word_id))
        db().commit()
        return redirect(url_for("vocabulary", q=request.form.get("q", ""), category=request.form.get("category", ""), status=request.form.get("status", ""), page=request.form.get("page", 1, type=int)))

    @app.get("/progress")
    def progress():
        activity = []
        first = (date.today()-timedelta(days=6)).isoformat()
        daily = dict(db().execute("SELECT day,SUM(xp) FROM answers WHERE user_id=? AND day>=? GROUP BY day", (user_id(),first)))
        lesson_days = book_completion_days()
        for offset in reversed(range(7)):
            day = date.today()-timedelta(days=offset)
            day_key = day.isoformat()
            xp = daily.get(day_key, 0) + lesson_days[day_key] * BOOK_LESSON_XP
            activity.append(dict(label=["Lun","Mar","Mer","Jeu","Ven","Sam","Dim"][day.weekday()], xp=xp, date=day.strftime("%d/%m")))
        maximum = max(50, max(a["xp"] for a in activity))
        history = [dict(r) for r in db().execute("SELECT * FROM runs WHERE user_id=? AND finished IS NOT NULL ORDER BY finished DESC LIMIT 10", (user_id(),))]
        sheets = {s["slug"]: s for s in content_courses()}
        for run in history:
            questions = json.loads(run["questions"])
            run["length"] = len(questions)
            if questions and questions[0].get("sheet") in sheets:
                run["category"] = sheets[questions[0]["sheet"]]["title"]
        completed = completed_courses()
        next_index = next_book_lesson_index()
        exercises = {item["slug"]: [] for item in content_book_lessons()}
        for slug, number, correct in db().execute(
            "SELECT slug, exercise_number, correct FROM book_exercise_results WHERE user_id=?", (user_id(),)
        ):
            index = content_book_index().get(slug)
            if index is not None and number in content_book_lessons()[index]["exercise_numbers"]:
                exercises[slug].append(correct)
        lessons = []
        for index, item in enumerate(content_book_lessons()):
            results = exercises[item["slug"]]
            lessons.append(dict(title=item["title"], slug=item["slug"], completed=item["progress_key"] in completed,
                                available=index <= next_index, answered=len(results), correct=sum(results),
                                total=len(item["exercise_numbers"])))
        return render_template("progress.html", activity=activity, maximum=maximum, history=history,
                               lessons=lessons, completed_lessons=sum(item["completed"] for item in lessons),
                               lesson_xp=BOOK_LESSON_XP, sheet_count=len(sheets),
                               finished_sheets=len(sheets.keys() & completed.keys()))

    @app.route("/settings", methods=["GET", "POST"])
    def preferences():
        if request.method == "POST":
            try:
                goal, length = int(request.form.get("goal", 50)), int(request.form.get("length", 10))
            except ValueError:
                abort(400)
            if goal not in (30,50,100,150) or length not in (5,10,15,20):
                abort(400)
            current = settings()
            theme = request.form.get("theme", current["theme"])
            accent_color = request.form.get("accent_color", current["accent_color"])
            voice = request.form.get("voice", current["voice"])
            speech_rate = request.form.get("speech_rate", current["speech_rate"])
            if theme not in THEMES or accent_color not in COLORS or voice not in VOICES or speech_rate not in SPEECH_RATES:
                abort(400)
            browser_voice = request.form.get("browser_voice", current["browser_voice"])[:300]
            name = request.form.get("name", "").strip()[:40] or "Explorateur"
            db().execute("UPDATE settings SET name=?,goal=?,length=?,strict=?,sound=?,theme=?,voice=?,speech_rate=?,browser_voice=?,accent_color=? WHERE id=?",
                         (name,goal,length,int("strict" in request.form),int("sound" in request.form),theme,voice,speech_rate,browser_voice,accent_color,user_id()))
            db().commit()
            flash("Tes préférences sont enregistrées.")
            return redirect(url_for("preferences"))
        return render_template("settings.html")

    @app.get("/audio/<int:word_id>")
    @app.get("/audio/sample", defaults={"word_id": None})
    def audio(word_id):
        if word_id is not None and word_id not in vocabulary_index().by_id:
            abort(404)
        text = vocabulary_index().by_id[word_id]["ru"] if word_id is not None else "Привет! Как дела? Я люблю русский язык."
        return serve_audio(text)

    def serve_audio(text):
        profile = settings()
        voice = request.args.get("voice", profile["voice"])
        rate = request.args.get("rate", profile["speech_rate"])
        if voice not in ("svetlana", "dmitry") or rate not in SPEECH_RATES:
            abort(400)
        try:
            path = generate_audio(text, voice, rate, Path(app.config.get("AUDIO_CACHE", instance / "audio")))
        except AudioBusy:
            return {"error": "La voix prépare déjà un enregistrement."}, 503, {"Retry-After": "1"}
        except Exception as error:
            app.logger.warning("Russian online speech unavailable (%s).", type(error).__name__)
            if request.args.get("fallback") == "offline":
                try:
                    return Response(generate_offline_audio(text), mimetype="audio/wav",
                                    headers={"X-Slovo-Audio-Voice": "offline"})
                except Exception as fallback_error:
                    app.logger.warning("Russian offline speech unavailable (%s).", type(fallback_error).__name__)
            return {"error": "La voix naturelle est momentanément indisponible. Essaie la voix du navigateur."}, 503
        return send_file(path, mimetype="audio/mpeg", conditional=True, max_age=86400)

    @app.get("/audio/letter/<letter>/<kind>")
    def letter_audio(letter, kind):
        entry = BY_LETTER.get(letter.upper())
        if entry is None or kind not in ("name", "example"):
            abort(404)
        return serve_audio(entry[kind])

    @app.get("/audio/fiche/<slug>/<int:line>")
    def sheet_audio(slug, line):
        sheet = find_sheet(slug)
        if not sheet or not course_available(sheet):
            abort(404)
        lines = sheet_lines(sheet)
        if line >= len(lines):
            abort(404)
        return serve_audio(lines[line])

    @app.get("/audio/passage/<slug>/<int:part>")
    def passage_audio(slug, part):
        passages = readable_book_lesson(slug)["passages"]
        if part >= len(passages):
            abort(404)
        return serve_audio(" ".join(row[1] for row in passages[part]))

    @app.get("/audio/course/<slug>/<int:pair>/<int:side>")
    def course_audio(slug, pair, side):
        item = find_sheet(slug)
        if item is None or pair >= len(item["listening_pairs"]) or side not in (0, 1) or not course_available(item):
            abort(404)
        _, words = item["listening_pairs"][pair]
        return serve_audio(words[side][0])

    @app.get("/audio/book/<slug>/<int:example>")
    def book_lesson_audio(slug, example):
        examples = readable_book_lesson(slug)["examples"]
        if example >= len(examples):
            abort(404)
        return serve_audio(examples[example][0])

    def readable_book_lesson(slug):
        index = content_book_index().get(slug)
        if index is None or index > next_book_lesson_index():
            abort(404)
        return content_book_lessons()[index]

    @app.get("/alphabet")
    def alphabet():
        catalog_words = vocabulary_index().normalized
        letters = []
        for entry in LETTERS:
            word = catalog_words.get(normalize(entry["example"]))
            text = entry["example"]
            # Keep the accent attached to the highlighted letter.
            parts = []
            for char in text:
                if char == "\u0301" and parts:
                    parts[-1]["text"] += char
                else:
                    parts.append(dict(text=char, highlight=char.upper() == entry["letter"]))
            letters.append(dict(entry, parts=parts, word=word))
        return render_template("alphabet.html", letters=letters)

    @app.get("/export")
    def export():
        payload = dict(version=2, exported=datetime.now().isoformat(), username=g.user["username"], settings=settings(), stats=stats(),
                       words=[dict(r) for r in db().execute("SELECT * FROM mastery WHERE user_id=?", (user_id(),))],
                       answers=[dict(r) for r in db().execute("SELECT * FROM answers WHERE user_id=?", (user_id(),))],
                       runs=[dict(r) for r in db().execute("SELECT * FROM runs WHERE user_id=?", (user_id(),))],
                       courses=[dict(r) for r in db().execute("SELECT * FROM course_progress WHERE user_id=?", (user_id(),))],
                       book_exercises=[dict(r) for r in db().execute(
                           "SELECT slug, exercise_number, reply, correct FROM book_exercise_results WHERE user_id=?",
                           (user_id(),))])
        return app.response_class(json.dumps(payload,ensure_ascii=False,indent=2),mimetype="application/json",
                                  headers={"Content-Disposition": "attachment; filename=slovo-progression.json"})

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)

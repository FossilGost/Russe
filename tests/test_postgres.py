"""Integration checks enabled by SLOVO_TEST_POSTGRES_DSN (disposable schema)."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from app import BY_ID, COURSES, ROOT, create_app
from data.book_lessons import load_book_lessons
from data.courses import CONSONANTS_COURSE_V1

PASSWORD = "Une longue phrase secrete 123"
DSN = os.environ.get("SLOVO_TEST_POSTGRES_DSN")


@unittest.skipUnless(DSN, "SLOVO_TEST_POSTGRES_DSN absent")
class PostgresTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo

        admin = psycopg.connect(DSN, autocommit=True)
        self.addCleanup(admin.close)
        schema = f"slovo_test_{uuid4().hex}"
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        self.addCleanup(admin.execute, sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        self.dsn = make_conninfo(DSN, options=f"-csearch_path={schema}")
        self.db = psycopg.connect(self.dsn, autocommit=True)
        self.addCleanup(self.db.close)
        folder = self.enter_temp()
        self.sqlite_path = folder / "slovo.sqlite3"
        self.config = dict(TESTING=True, DATABASE=str(self.sqlite_path), SECRET_KEY="test-key",
                           POSTGRES_DSN="", POSTGRES_HOST=None)

    def enter_temp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def post(self, client, route, **data):
        with client.session_transaction() as state:
            csrf = state["csrf"]
        return client.post(route, data=dict(csrf=csrf, **data))

    def register(self, client, username):
        client.get("/register")
        return self.post(client, "/register", username=username, password=PASSWORD, confirmation=PASSWORD)

    def answer(self, client):
        self.post(client, "/courses/nombres/complete")
        self.post(client, "/start", mode="copy")
        with client.session_transaction() as state:
            run_id = state["run_id"]
        run = next(run for run in client.get("/export").json["runs"] if run["id"] == run_id)
        word = BY_ID[json.loads(run["questions"])[0]["word_id"]]
        data = dict(run_id=run["id"], position=0)
        self.assertEqual(self.post(client, "/answer", answer=word["ru"], **data).status_code, 302)
        self.assertEqual(self.post(client, "/answer", answer=word["ru"], **data).status_code, 302)
        self.assertEqual(self.post(client, "/next", **data).status_code, 302)

    def test_sqlite_transfer_runtime_writes_and_live_catalog(self):
        old = create_app(self.config).test_client()
        self.assertEqual(self.register(old, "ancien").status_code, 302)
        self.post(old, "/settings/interface", volume=37, keyboard_open=1)
        self.post(old, "/favorite/1")
        self.post(old, "/courses/alphabet/complete")
        self.answer(old)
        exercise = "/courses/livre/la-maison?section=exercices-11"
        self.post(old, exercise, answer_11="Voici la maison.")
        before = old.get("/export").json
        self.assertTrue(before["book_exercises"])
        self.assertEqual(len(before["answers"]), 1)
        sqlite_bytes = self.sqlite_path.read_bytes()

        self.config["POSTGRES_DSN"] = self.dsn
        app = create_app(self.config)
        client = app.test_client()
        client.get("/login")
        self.assertEqual(self.post(client, "/login", username="ancien", password=PASSWORD).status_code, 302)
        after = client.get("/export").json
        self.assertEqual({key: value for key, value in before.items() if key != "exported"},
                         {key: value for key, value in after.items() if key != "exported"})
        self.assertEqual(self.sqlite_path.read_bytes(), sqlite_bytes)

        self.answer(client)
        self.post(client, exercise, answer_11="C’est une maison.")
        self.assertEqual(len(client.get("/export").json["answers"]), 2)
        self.assertEqual(self.register(app.test_client(), "nouveau").status_code, 302)
        self.assertEqual(self.register(app.test_client(), "nouveau").status_code, 200)

        from psycopg.types.json import Jsonb

        self.db.execute("INSERT INTO vocabulary_sources VALUES ('ajout-test', 'Complément pédagogique de test')")
        self.db.execute("INSERT INTO vocabulary VALUES (10000, %s, %s, %s, 'ajout-test')",
                        ("фоне́тик", "phonéticien", "Catégorie ajoutée"))
        self.db.execute("INSERT INTO courses VALUES ('cours-ajoute', 100, %s)",
                        (Jsonb(dict(COURSES[0], title="Cours ajouté par SQL")),))
        first = load_book_lessons(ROOT / "data" / "book_lessons")[0]
        fields = ("title", "goal", "source", "sections", "examples", "quiz")
        content = {key: first[key] for key in fields}
        self.db.execute("INSERT INTO book_lessons VALUES ('lecon-ajoutee', 100, %s)",
                        (Jsonb(dict(content, title="Leçon ajoutée par SQL")),))
        for route, label in (("/vocabulary?q=phonéticien", "phonéticien"),
                             ("/vocabulary?q=phonéticien", "Complément pédagogique de test"),
                             ("/entrainements", "Catégorie ajoutée"),
                             ("/courses/cours-ajoute", "Cours ajouté par SQL"),
                             ("/courses/livre", "Leçon ajoutée par SQL")):
            self.assertIn(label, client.get(route).get_data(as_text=True))

        app = create_app(self.config)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM answers").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT ru FROM vocabulary WHERE id=10000").fetchone()[0], "фоне́тик")
        self.assertEqual(app.test_client().get("/health").status_code, 200)

    def test_question_words_course_is_added_to_existing_catalog_once(self):
        self.config["POSTGRES_DSN"] = self.dsn
        create_app(self.config)
        self.db.execute("DELETE FROM courses WHERE slug='mots-interrogatifs'")
        self.db.execute("DELETE FROM slovo_migrations WHERE name='course-mots-interrogatifs-v1'")
        self.db.execute("UPDATE courses SET position=100 WHERE slug='questions'")

        create_app(self.config)
        create_app(self.config)
        courses = self.db.execute("""SELECT slug, position FROM courses
            WHERE slug IN ('questions', 'mots-interrogatifs') ORDER BY position""").fetchall()
        self.assertEqual(courses, [("questions", 100), ("mots-interrogatifs", 101)])

    def test_consonants_course_upgrade_keeps_custom_content(self):
        from psycopg.types.json import Jsonb

        slug = CONSONANTS_COURSE_V1["slug"]
        migration = "course-consonnes-dures-et-molles-v2"
        self.config["POSTGRES_DSN"] = self.dsn
        create_app(self.config)

        for customized in (False, True):
            previous = CONSONANTS_COURSE_V1.copy()
            if customized:
                previous["title"] = "Mon cours personnalisé"
            self.db.execute("UPDATE courses SET content=%s WHERE slug=%s", (Jsonb(previous), slug))
            self.db.execute("DELETE FROM slovo_migrations WHERE name=%s", (migration,))
            create_app(self.config)
            current = self.db.execute("SELECT content FROM courses WHERE slug=%s", (slug,)).fetchone()[0]
            if customized:
                self.assertEqual(current, json.loads(json.dumps(previous)))
            else:
                self.assertEqual(len(current["listening_pairs"]), 8)

    def test_legacy_database_is_upgraded_in_a_snapshot(self):
        with closing(sqlite3.connect(self.sqlite_path)) as db:
            db.executescript("""CREATE TABLE settings (id INTEGER PRIMARY KEY, name TEXT);
                INSERT INTO settings VALUES (1, 'Profil historique');""")
        before = self.sqlite_path.read_bytes()
        self.config["POSTGRES_DSN"] = self.dsn
        app = create_app(self.config)
        self.assertEqual(self.db.execute("SELECT name FROM settings WHERE id=1").fetchone()[0], "Profil historique")
        self.assertEqual(self.sqlite_path.read_bytes(), before)
        result = app.test_cli_runner().invoke(args=["claim-local", "ancien"], input=f"{PASSWORD}\n{PASSWORD}\n")
        self.assertEqual(result.exit_code, 0, result.output)

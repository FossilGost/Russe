"""Seed PostgreSQL from the bundled content and read the editable catalog."""

from data.book_lessons import prepare_book_lesson


def seed_catalog(db, vocabulary, courses, lessons):
    from psycopg.types.json import Jsonb

    db.executemany("INSERT INTO vocabulary_sources (code, label) VALUES (?, ?)",
                   vocabulary["sources"].items())
    db.executemany("INSERT INTO vocabulary (id, ru, fr, category, source) VALUES (?, ?, ?, ?, ?)",
                   ((word["id"], word["ru"], word["fr"], word["category"], word["source"])
                    for word in vocabulary["words"]))
    db.executemany("INSERT INTO courses (slug, position, content) VALUES (?, ?, ?)",
                   ((course["slug"], position, Jsonb(course)) for position, course in enumerate(courses, 1)))
    derived = {"slug", "position", "progress_key", "passages", "exercise_numbers"}
    db.executemany("INSERT INTO book_lessons (slug, position, content) VALUES (?, ?, ?)",
                   ((lesson["slug"], lesson["position"], Jsonb({key: value for key, value in lesson.items()
                                                               if key not in derived})) for lesson in lessons))


def read_vocabulary(db):
    return dict(words=[dict(row) for row in db.execute("SELECT * FROM vocabulary ORDER BY id")],
                sources=dict(db.execute("SELECT code, label FROM vocabulary_sources ORDER BY code")))


def read_courses(db):
    return [dict(content, slug=slug) for slug, content in
            db.execute("SELECT slug, content FROM courses ORDER BY position")]


def read_book_lessons(db):
    return [prepare_book_lesson(slug, position, content) for slug, position, content in
            db.execute("SELECT slug, position, content FROM book_lessons ORDER BY position")]

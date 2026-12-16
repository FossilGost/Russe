import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from app import BY_ID, CATALOG, LOCAL_VOCABULARY, THEMES, WORDS, create_app, normalize
from speech import generate_audio
from data.book_lessons import load_book_lessons
from data.courses import COURSES
from data.fiches import build_sheets
from data.alphabet import LETTERS

SHEETS = build_sheets(COURSES, LOCAL_VOCABULARY)


class SlovoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(self.tmp.name)/"test.sqlite3"), "PROGRESSION_ENABLED": False})
        self.client = self.app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as session:
            self.csrf = session["csrf"]
        self.post("/register", username="testeur", password="Une phrase de test 123", confirmation="Une phrase de test 123")
        with self.client.session_transaction() as session:
            self.csrf = session["csrf"]

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, path, **data):
        return self.client.post(path, data={"csrf": self.csrf, **data}, follow_redirects=True)

    def read_sheet(self, slug="nombres"):
        path = "/courses/" + slug
        self.assertEqual(self.client.get(path).status_code, 200)
        return self.post(path + "/complete").get_data(as_text=True)

    def run_record(self):
        import sqlite3
        with self.client.session_transaction() as session:
            run_id = session["run_id"]
        with sqlite3.connect(self.app.config["DATABASE"]) as db:
            db.row_factory = sqlite3.Row
            return dict(db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())

    def test_question_feedback_keeps_the_complete_bilingual_prompt(self):
        for slug in ("questions", "mots-interrogatifs"):
            self.read_sheet(slug)
            self.post("/start", sheet=slug, mode="quiz")
            run = self.run_record()
            for position, question in enumerate(json.loads(run["questions"])):
                data = dict(run_id=run["id"], position=position)
                prompt = self.client.get("/practice").get_data(as_text=True)
                self.assertIn(question["prompt"], prompt)
                self.assertIn(question["translation"], prompt)
                self.assertNotIn("<mark>", prompt)
                word = BY_ID[question["word_id"]]["ru"]
                answer = word if position % 2 else next(o for o in question["options"] if o != word)
                response = self.post("/answer", answer=answer, **data).get_data(as_text=True)
                self.assertIn(question["prompt"].replace("___", f"<mark>{word.capitalize()}</mark>"), response)
                self.assertIn(question["translation"], response)
                self.assertIn(f'data-auto-speak="{run["id"]}:{position}"', response)
                self.assertIn('data-correct="yes"' if answer == word else 'data-correct="no"', response)
                self.post("/next", **data)

    def test_copy_pronounces_each_prompt_and_then_the_correction(self):
        self.read_sheet()
        self.post("/start", mode="copy", sheet="nombres")
        run = self.run_record()
        for position, question in enumerate(json.loads(run["questions"])[:2]):
            word = BY_ID[question["word_id"]]["ru"]
            prompt = self.client.get("/practice").get_data(as_text=True)
            self.assertEqual(prompt.count('data-auto-listen="1"'), 1)
            self.assertRegex(prompt, f'data-speak="{word}"[^>]+data-auto-listen="1"')
            self.assertNotIn("data-auto-speak=", prompt)
            data = dict(run_id=run["id"], position=position)
            correction = self.post("/answer", answer=word, **data).get_data(as_text=True)
            self.assertNotIn("data-auto-listen=", correction)
            self.assertEqual(correction.count("data-auto-speak="), 1)
            self.post("/next", **data)

    def test_pages_and_search(self):
        for route in ["/", "/vocabulary", "/alphabet", "/progress", "/settings", "/export", "/courses/reperes", "/entrainements"]:
            self.assertEqual(self.client.get(route).status_code, 200, route)
        response = self.client.get("/vocabulary?q=pluie")
        self.assertIn("дождь", response.get_data(as_text=True))
        self.assertNotIn("футбо́л", response.get_data(as_text=True))

    def test_navigation_keeps_lessons_courses_vocabulary_and_training_separate(self):
        home = self.client.get("/").get_data(as_text=True)
        for link in ("/courses/livre", "/courses", "/vocabulary", "/entrainements", "/progress"):
            self.assertIn(f'href="{link}"', home)
        self.assertNotIn('id="training-available"', home)
        lesson = self.client.get("/courses/livre/la-maison").get_data(as_text=True)
        self.assertIn('/static/speech.js', lesson)
        self.assertRegex(lesson, r'href="/courses/livre" class="nav-link active"\s+aria-current="location"')
        alphabet = self.client.get("/alphabet").get_data(as_text=True)
        self.assertIn('href="/courses/reperes"', alphabet)
        self.assertRegex(alphabet, r'href="/courses" class="nav-link active"\s+aria-current="location"')
        vocabulary = self.client.get("/vocabulary?q=pluie&status=favorites").get_data(as_text=True)
        self.assertIn('<input type="hidden" name="status" value="favorites">', vocabulary)
        self.assertNotIn('id="course-notes"', vocabulary)

    def test_book_lessons_require_correct_answers_in_order_per_account(self):
        path = "/courses/livre"
        lessons = load_book_lessons(Path(__file__).resolve().parents[1] / "data" / "book_lessons")
        first = f"{path}/{lessons[0]['slug']}"
        second = f"{path}/{lessons[1]['slug']}"
        self.assertIn(f'href="{path}"', self.client.get("/courses").get_data(as_text=True))
        self.assertIn(f'href="{first}"', self.client.get(path).get_data(as_text=True))
        self.assertEqual(self.client.get(second).location, path)
        audio_url = f"/audio/book/{lessons[1]['slug']}/0"
        self.assertEqual(self.client.get(audio_url).status_code, 404)
        self.assertIn("Valide d’abord", self.post(second, answer=0).get_data(as_text=True))
        response = self.post(f"{first}?section=validation", answer_1=0).get_data(as_text=True)
        self.assertIn("✕ Réponse incorrecte", response)
        self.assertEqual(self.client.get(second).status_code, 302)
        self.assertEqual(self.client.get(f"{first}?section=resultats").location, f"{first}?section=validation")
        self.assertEqual(self.client.get("/export").get_json()["courses"], [])

        for lesson in lessons:
            lesson_url = f"{path}/{lesson['slug']}"
            page = self.client.get(lesson_url)
            self.assertEqual(page.status_code, 200)
            body = page.get_data(as_text=True)
            last_example = len(lesson["examples"]) - 1
            self.assertEqual(body.count('lang="ru-Latn"'), len(lesson["examples"]))
            self.assertIn(lesson["examples"][0][1], body)
            self.assertNotIn("Pages photographiées", body)
            self.assertNotIn("du livre", body)
            self.assertIn(f'data-audio-url="/audio/book/{lesson["slug"]}/{last_example}"', body)
            notes = self.client.get(f"{lesson_url}?section=cours").get_data(as_text=True)
            self.assertIn("Prononciation", notes)
            self.assertIn("Grammaire", notes)
            self.assertEqual(notes.count('<summary lang="ru">'), len(lesson["sections"]))
            validation = {f"answer_{i}": question["correct"] for i, question in enumerate(lesson["quiz"], 1)}
            response = self.post(f"{lesson_url}?section=validation", **validation).get_data(as_text=True)
            self.assertIn("Résultats de la leçon", response)
            self.assertIn("✓ Leçon validée.", response)
            self.assertEqual(self.client.get(f"{lesson_url}/revision").location, f"{lesson_url}?section=resultats")
            for group in lesson["exercises"]:
                body = self.client.get(f"{lesson_url}?section=exercices-{group['first']}").get_data(as_text=True)
                self.assertEqual(body.count("<summary>Corrigé</summary>"), len(group["items"]))
        self.assertEqual(self.client.get(f"{second}/page/0").status_code, 404)
        audio_file = Path(self.tmp.name) / "example.mp3"
        audio_file.write_bytes(b"audio")
        with patch("app.generate_audio", return_value=audio_file) as generate:
            with self.client.get(f"{audio_url}?voice=svetlana&rate=slow") as response:
                self.assertEqual(response.status_code, 200)
            self.assertEqual(generate.call_args.args[:3], (lessons[1]["examples"][0][0], "svetlana", "slow"))
        self.assertIn(f"{len(lessons)} / {len(lessons)} leçons validées", self.client.get(path).get_data(as_text=True))
        self.assertIn(f"0 / {len(SHEETS)} FICHES TERMINÉES", self.client.get("/courses").get_data(as_text=True))
        self.assertEqual(len(self.client.get("/export").get_json()["courses"]), len(lessons))

        self.post("/logout")
        with self.client.session_transaction() as session:
            self.csrf = session["csrf"]
        self.post("/register", username="autre-compte", password="Encore une phrase 456",
                  confirmation="Encore une phrase 456")
        self.assertIn(f"0 / {len(lessons)} leçons validées", self.client.get(path).get_data(as_text=True))
        self.assertEqual(self.client.get(second).location, path)
        self.assertEqual(self.client.get(f"{first}?section=resultats").location, f"{first}?section=validation")

    def test_book_exercises_use_the_target_language_and_hide_answers_until_submission(self):
        lesson = load_book_lessons(Path(__file__).resolve().parents[1] / "data" / "book_lessons")[0]
        path = f"/courses/livre/{lesson['slug']}"
        for language in ("fr", "ru"):
            group = next(group for group in lesson["exercises"]
                         if group["language"] == language and "answers" in group["items"][0])
            exercise = f"{path}?section=exercices-{group['first']}"
            body = self.client.get(exercise).get_data(as_text=True)
            self.assertEqual(body.count(f'type="text" lang="{language}"'), len(group["items"]))
            self.assertNotIn(group["items"][0]["answers"][0], body)
            replies = {f"answer_{i}": item["answers"][0] for i, item in enumerate(group["items"], group["first"])}
            response = self.post(exercise, **replies).get_data(as_text=True)
            self.assertEqual(response.count("✓ Bonne réponse"), len(group["items"]))
        group = next(group for group in lesson["exercises"] if "choices" in group["items"][0])
        choice = group["items"][0]
        exercise = f"{path}?section=exercices-{group['first']}"
        self.assertEqual(self.client.get(exercise).get_data(as_text=True).count('class="book-choice-set"'), len(group["items"]))
        field = f"answer_{group['first']}"
        self.assertIn("✓ Bonne réponse", self.post(exercise, **{field: choice["correct"][0]}).get_data(as_text=True))
        correction = self.post(exercise, **{field: (choice["correct"][0] + 1) % len(choice["choices"])}).get_data(as_text=True)
        for marker in ("Résultat · 0 / 5", "✕ Réponse incorrecte", "Ta réponse", "Réponse attendue", "○ Sans réponse"):
            self.assertIn(marker, correction)
        quiz_url = f"{path}?section=validation"
        quiz = {f"answer_{i}": item["correct"] for i, item in enumerate(lesson["quiz"], 1)}
        self.post(quiz_url, **quiz)
        results = self.client.get(f"{path}?section=resultats").get_data(as_text=True)
        self.assertIn("11 / 15", results)
        self.assertIn("10 / 11", results)
        self.assertIn("+25 XP pour cette leçon", results)
        progress = self.client.get("/progress").get_data(as_text=True)
        for marker in ("Leçons progressives", "1 / 4 validées", "11 / 15", "10 / 11", "+25 XP"):
            self.assertIn(marker, progress)
        self.assertEqual(self.post(quiz_url, **quiz).status_code, 405)
        exported = self.client.get("/export").get_json()
        self.assertEqual(len(exported["book_exercises"]), 11)
        self.assertEqual(exported["stats"]["xp"], 25)
        self.assertEqual(exported["stats"]["today"], 25)
        self.assertEqual(exported["stats"]["streak"], 1)

    def test_courses_cover_existing_themes_and_link_to_practice(self):
        from app import CATEGORIES
        self.assertEqual({c["category"] for c in COURSES if c["category"]}, set(CATEGORIES))
        self.assertEqual(len(COURSES), len({c["slug"] for c in COURSES}))
        index = self.client.get("/courses")
        self.assertEqual(index.status_code, 200)
        index_body = index.get_data(as_text=True)
        self.check_sheet_batch(SHEETS[:25], index_body)

    def test_remaining_sheets_link_to_practice(self):
        self.check_sheet_batch(SHEETS[25:], self.client.get("/courses").get_data(as_text=True))

    def check_sheet_batch(self, batch, index_body):
        for course in batch:
            path = "/courses/" + course["slug"]
            self.assertIn(path, index_body)
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            body = response.get_data(as_text=True)
            self.assertIn(course["title"], body)
            self.assertNotIn("lesson-check", body)
            self.assertNotIn("Accéder au test", body)
            self.assertIn("J’ai lu cette fiche", body)
            body = self.read_sheet(course["slug"])
            if course["words"]:
                self.assertIn('name="sheet" value="'+course["slug"]+'"', body)
                self.assertIn('Accéder au test', body)
            self.assertIn('data-speech-rate="slow"', body)
            if not course["category"]:
                test = self.client.get("/entrainements",query_string={"foundation":course["slug"]})
                self.assertIn(course["question"],test.get_data(as_text=True))
                self.assertIn(course["answer"],test.get_data(as_text=True))
            if course["category"]:
                self.assertIn('value="' + course["category"] + '"', body)
                response = self.post("/start", mode="mixed", category=course["category"], sheet=course["slug"])
                self.assertEqual(response.status_code, 200, path)
                questions = json.loads(self.run_record()["questions"])
                self.assertTrue(questions)
                self.assertTrue({q["word_id"] for q in questions} <= {w["id"] for w in course["words"]})
        self.assertEqual(self.client.get("/courses/inconnu").status_code, 404)

    def test_sheet_quiz_scope_grading_and_restart(self):
        self.assertEqual(self.post("/start", sheet="unknown", mode="quiz").status_code, 400)
        self.assertEqual(self.post("/start", sheet="questions", category="Les verbes", mode="quiz").status_code, 400)
        for slug,count in [("questions",8),("mots-interrogatifs",8),("verbes",8),("nombres",11),("nombres-10",10)]:
            self.read_sheet(slug)
            sheet = next(s for s in SHEETS if s["slug"] == slug)
            response = self.post("/start", sheet=slug, mode="quiz")
            self.assertEqual(response.status_code, 200)
            run = self.run_record()
            questions = json.loads(run["questions"])
            self.assertEqual(questions[0]["sheet"], slug)
            self.assertEqual(len(questions), count)
            scope = {w["ru"] for w in sheet["words"]}
            for q in questions:
                self.assertEqual(len(set(q["options"])), 4)
                self.assertLessEqual(set(q["options"]), scope)
                self.assertIn(BY_ID[q["word_id"]]["ru"], q["options"])
                if sheet["category"] == "Questions":
                    self.assertIn("___", q["prompt"])
            first = questions[0]
            self.post("/answer",run_id=run["id"],position=0,answer=BY_ID[first["word_id"]]["ru"])
            self.assertEqual(self.run_record()["correct"],1)
        for i, question in enumerate(questions):
            if i:
                self.post("/answer", run_id=run["id"], position=i, answer=BY_ID[question["word_id"]]["ru"])
            response = self.post("/next", run_id=run["id"], position=i)
        self.assertIn('name="sheet" value="nombres-10"',response.get_data(as_text=True))

    def test_book_workspace_and_passage_access(self):
        page = self.client.get("/courses/livre").get_data(as_text=True)
        for text in ("Mon parcours", "Lire et écouter", "Comprendre", "S’exercer", "Valider", "Tout écouter"):
            self.assertIn(text, page)
        self.assertEqual(page.count("<article data-passage>"), 3)
        self.assertEqual(self.client.get("/audio/passage/qui-est-ce/0").status_code,404)
        self.assertEqual(self.client.get("/audio/passage/la-maison/3").status_code,404)
        fixture = Path(self.tmp.name)/"study.mp3"
        fixture.write_bytes(b"ID3-test")
        with patch("app.generate_audio", return_value=fixture) as audio:
            with self.client.get("/audio/passage/la-maison/0") as response:
                self.assertEqual(response.status_code,200)
                self.assertIn("Ива́н",audio.call_args.args[0])
            with self.client.get("/audio/fiche/questions/0") as response:
                self.assertEqual(response.status_code,200)
                self.assertEqual(audio.call_args.args[0],"Кто")

    def test_hard_and_soft_consonants_lesson_audio_and_completion(self):
        slug = "consonnes-dures-et-molles"
        lesson_url = "/courses/" + slug
        self.app.config["PROGRESSION_ENABLED"] = True
        index = self.client.get("/courses?access=available").get_data(as_text=True)
        self.assertIn(lesson_url, index)
        body = self.client.get(lesson_url).get_data(as_text=True)
        self.assertIn("Fiche pédagogique – Leçon 3", body)
        fixture = Path(self.tmp.name) / "consonants.mp3"
        fixture.write_bytes(b"ID3-consonants-fixture")
        with patch("app.generate_audio", return_value=fixture) as generate:
            for pair, words in enumerate([("бра́т", "бра́ть"), ("отве́т", "отве́ть"),
                                         ("ве́с", "ве́сь"), ("гото́в", "гото́вь"),
                                         ("лук", "люк"), ("у́гол", "у́голь"),
                                         ("рука́", "ру́ки"), ("Де́ти до́ма.", "Пя́ть пи́сем.")]):
                for side, word in enumerate(words):
                    url = f"/audio/course/{slug}/{pair}/{side}"
                    self.assertEqual(body.count(f'data-audio-url="{url}"'), 2)
                    with self.client.get(url, query_string={"voice": "dmitry", "rate": "normal"}) as response:
                        self.assertEqual(response.mimetype, "audio/mpeg")
                        self.assertEqual(generate.call_args.args[:3], (word, "dmitry", "normal"))
            self.assertEqual(self.client.get(f"/audio/course/{slug}/8/0").status_code, 404)
            self.assertEqual(self.client.get(f"/audio/course/{slug}/0/2").status_code, 404)
            self.assertEqual(self.client.get(f"/audio/course/{slug}/0/0?voice=inconnue").status_code, 400)
            self.assertEqual(generate.call_count, 16)
        completed = self.post(lesson_url + "/complete").get_data(as_text=True)
        self.assertIn("Tu as terminé cette fiche", completed)

    def test_catalog_is_curated_and_unique(self):
        self.assertGreater(len(WORDS), 100)
        self.assertEqual(len(WORDS), len({normalize(w["ru"]) for w in WORDS}))
        for w in WORDS:
            self.assertIn(w["source"], CATALOG["sources"])
            self.assertFalse(any("a"<=char.lower()<= "z" for char in w["ru"]), w["ru"])
        self.assertFalse(any("Tome" in s or "Cours .pdf" in s for s in CATALOG["sources"].values()))

    def test_calendar_and_numbers_are_complete_and_preserve_existing_words(self):
        from data.calendar_numbers import DAYS_CATEGORY, MONTHS_CATEGORY, NUMBERS_CATEGORY
        from data.build_vocabulary import build_catalog
        numbers = {int(word['fr']):normalize(word['ru']) for word in WORDS if word['category']==NUMBERS_CATEGORY}
        self.assertEqual(set(numbers),set(range(101)))
        expected={0:'ноль',11:'одиннадцать',14:'четырнадцать',18:'восемнадцать',20:'двадцать',21:'двадцать один',40:'сорок',57:'пятьдесят семь',60:'шестьдесят',70:'семьдесят',80:'восемьдесят',90:'девяносто',99:'девяносто девять',100:'сто'}
        for number,word in expected.items(): self.assertEqual(numbers[number],word)
        self.assertEqual(sum(w['category']==DAYS_CATEGORY for w in WORDS),7)
        self.assertEqual(sum(w['category']==MONTHS_CATEGORY for w in WORDS),12)
        self.assertEqual((BY_ID[61]['ru'],BY_ID[61]['category']),('март',MONTHS_CATEGORY))
        self.assertEqual((BY_ID[121]['ru'],BY_ID[121]['category']),('пя́тница',DAYS_CATEGORY))
        self.assertEqual(build_catalog(),CATALOG)

    def test_calendar_number_courses_and_all_exercises(self):
        from data.calendar_numbers import DAYS_CATEGORY, MONTHS_CATEGORY, NUMBERS_CATEGORY
        sample_forms = {DAYS_CATEGORY: "во вто́рник", MONTHS_CATEGORY: "в январе́"}
        fixture = Path(self.tmp.name) / "calendar-phrase.mp3"
        fixture.write_bytes(b"ID3-calendar-phrase")
        for slug,category,count in [('nombres',NUMBERS_CATEGORY,101),('jours-semaine',DAYS_CATEGORY,7),('mois-annee',MONTHS_CATEGORY,12)]:
            body=self.read_sheet(slug)
            if category in sample_forms:
                self.assertIn('Toute la liste, dans l’ordre',body)
                self.assertEqual(body.count('class="reference-russian"'),count)
                self.assertIn('<th scope="col">Pour dire quand</th>', body)
                self.assertIn(f'<td lang="ru">{sample_forms[category]}</td>', body)
                phrase_url = f"/audio/course/{slug}/1/0"
                self.assertEqual(body.count(f'data-audio-url="{phrase_url}"'), 2)
                with patch("app.generate_audio", return_value=fixture):
                    with self.client.get(phrase_url) as response:
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.mimetype, "audio/mpeg")
            else:
                self.assertNotIn("Pour dire quand", body)
                parts = [s for s in SHEETS if s['category']==category]
                self.assertEqual([len(s['words']) for s in parts], [11]+[10]*9)
                self.assertEqual([int(w['fr']) for s in parts for w in s['words']], list(range(count)))
                self.assertEqual(body.count('data-pick="'),11)
            for mode in ('quiz','type','copy','listen_quiz','dictation','mixed'):
                self.post('/start',mode=mode,category=category)
                run=self.run_record()
                q=json.loads(run['questions'])[0]
                word=BY_ID[q['word_id']]
                self.assertEqual(word['category'],category)
                answer=word['fr'] if q['kind']=='quiz' else word['ru']
                self.post('/answer',run_id=run['id'],position=0,answer=answer)
                self.assertEqual(self.run_record()['correct'],1)

    def test_catalog_extension_preserves_existing_ids_and_excludes_personal_work(self):
        import hashlib
        identities = json.dumps([(w["id"], w["ru"]) for w in WORDS[:164]], ensure_ascii=False)
        self.assertEqual(hashlib.sha256(identities.encode()).hexdigest(),
                         "03abf0b20d4e0039f0c761fbbbc5b1857f9d052d7507adc613c6f097754a253f")
        self.assertEqual([w["id"] for w in WORDS], list(range(1, len(WORDS)+1)))
        self.assertFalse(any("Texte_russe" in source or "Упражниние" in source
                             for source in CATALOG["sources"].values()))
        self.assertTrue({"devoirs3", "etre_avoir", "possessifs_genre", "lecon2_revision"}
                        <= {w["source"] for w in WORDS[164:]})

    def test_new_course_content_can_be_studied_in_every_mode(self):
        self.assertNotIn('id="course-notes"', self.client.get("/vocabulary").get_data(as_text=True))
        body = self.client.get("/courses/reperes").get_data(as_text=True)
        self.assertIn('id="course-notes"', body)
        self.assertIn("Ты готов?", body)
        self.assertNotIn("Ты готовит?", body)
        for category in ("Être au présent", "Avoir au présent", "Phrases et intonation", "Les possessifs", "Les prépositions"):
            self.read_sheet(next(s["slug"] for s in SHEETS if s["category"]==category))
            for mode in ("quiz", "type", "copy", "mixed"):
                self.assertEqual(self.post("/start", mode=mode, category=category).status_code, 200)
                run = self.run_record()
                questions = json.loads(run["questions"])
                self.assertTrue(all(BY_ID[q["word_id"]]["category"] == category for q in questions))
                question = questions[0]
                word = BY_ID[question["word_id"]]
                answer = word["fr"] if question["kind"] == "quiz" else word["ru"]
                response = self.post("/answer", answer=answer, run_id=run["id"], position=0)
                self.assertEqual(self.run_record()["correct"], 1)
                self.assertIn('data-speech-rate="slow"', response.get_data(as_text=True))

    def test_normalization_preserves_russian_letters(self):
        self.assertEqual(normalize("  КО́ФЕ! "), normalize("кофе"))
        self.assertEqual(normalize("моё"), normalize("мое"))
        self.assertNotEqual(normalize("моё", True), normalize("мое", True))
        self.assertNotEqual(normalize("мой"), normalize("мои"))

    def test_listening_hides_hints_and_reveals_illustrated_correction(self):
        self.read_sheet()
        for mode in ("dictation", "listen_quiz"):
            body = self.post("/start", mode=mode).get_data(as_text=True)
            run = self.run_record()
            word = BY_ID[json.loads(run["questions"])[0]["word_id"]]
            self.assertNotIn('class="question-word"', body)
            self.assertNotIn('class="word-illustration"', body)
            self.assertNotIn('data-speak="'+word["ru"]+'"', body)
            self.assertIn('data-auto-listen="1"', body)
            self.assertEqual(body.count('data-speech-fallback="practice"'), 2)
            self.assertIn('data-speech-rate="slow"', body)
            path = f'/listening/{run["id"]}/0/text'
            self.assertEqual(self.client.get(path).get_json(), {"text":word["ru"]})
            self.assertEqual(self.client.get('/listening/other/0/text').status_code, 404)
            self.assertEqual(self.client.get(f'/listening/{run["id"]}/1/text').status_code, 404)
            data = dict(run_id=run["id"], position=0, answer=normalize(word["ru"]))
            match = self.post('/check-answer', **data).get_json()
            self.assertEqual(match['matches'], mode == 'dictation')
            # Empty dictation is an unknown answer; wrong QCM is scored once.
            answer = '' if mode=='dictation' else next(v for v in json.loads(run['questions'])[0]['options'] if v != word['ru'])
            body = self.post('/answer', run_id=run['id'], position=0, answer=answer).get_data(as_text=True)
            self.assertEqual(self.run_record()['correct'], 0)
            self.assertIn('class="word-illustration"', body)
            self.assertIn('data-auto-speak=', body)
            self.assertEqual(body.count('data-speech-fallback="practice"'), 2)
            self.assertIn(word['fr'], body)
            self.post('/next', run_id=run['id'], position=0)
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_all_illustrations_exist_and_are_local_valid_svg(self):
        import xml.etree.ElementTree as ET
        from app import ILLUSTRATIONS, ROOT
        self.assertEqual(set(ILLUSTRATIONS), {str(w['id']) for w in WORDS})
        for word in WORDS:
            path = ROOT / 'static' / 'illustrations' / f'{word["id"]}.svg'
            tree = ET.fromstring(path.read_text(encoding='utf-8'))
            self.assertEqual(tree.attrib['viewBox'], '0 0 320 160')
            self.assertFalse(any(el.tag.endswith('script') or el.tag.endswith('image') for el in tree.iter()))
        body = self.client.get('/vocabulary').get_data(as_text=True)
        self.assertEqual(body.count('class="word-illustration"'), 36)

    def test_vocabulary_pagination_covers_every_word_and_preserves_filters(self):
        import re
        ids = []
        for page in range(1,(len(WORDS)+35)//36+1):
            body = self.client.get(f'/vocabulary?page={page}').get_data(as_text=True)
            current = [int(value) for value in re.findall(r'illustrations/(\d+)\.svg',body)]
            self.assertLessEqual(len(current),36)
            ids.extend(current)
        self.assertEqual(ids,[word['id'] for word in WORDS])
        filtered = self.client.get('/vocabulary?category=Les+possessifs&page=2').get_data(as_text=True)
        self.assertIn('category=Les+possessifs',filtered)
        self.assertNotIn('illustrations/1.svg',filtered)
        self.assertIn('Page 1',self.client.get('/vocabulary?page=invalid').get_data(as_text=True))

    def test_practice_fragments_and_static_cache_remain_private_and_fresh(self):
        self.read_sheet()
        import re
        self.post('/start',mode='copy')
        full = self.client.get('/practice').get_data(as_text=True)
        response = self.client.get('/practice',headers={'X-Slovo-Transition':'1'})
        fragment = response.get_data(as_text=True)
        self.assertNotIn('<header',fragment)
        self.assertNotIn('<script',fragment)
        for content in ('class="practice-card"','class="top-stats"','id="main"','name="csrf"'):
            self.assertIn(content,fragment)
        self.assertLess(len(fragment),len(full)*.75)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        asset = re.search(r'href="([^"]*style.css\?v=[^"]+)"',full).group(1)
        with self.client.get(asset) as response:
            self.assertIn('immutable',response.headers['Cache-Control'])
            self.assertNotIn('Set-Cookie',response.headers)
        with self.client.get('/static/style.css?v=outdated') as response:
            self.assertNotIn('immutable',response.headers['Cache-Control'])

    def test_every_mode_scores_and_finishes_without_duplicates(self):
        self.read_sheet()
        self.post("/settings", name="Test", goal=50, length=5)
        for mode in ["quiz", "type", "copy", "mixed", "dictation", "listen_quiz"]:
            self.assertEqual(self.post("/start", mode=mode).status_code, 200)
            for index in range(5):
                run = self.run_record()
                q = json.loads(run["questions"])[index]
                word = BY_ID[q["word_id"]]
                if q["kind"] == "quiz":
                    self.assertEqual(len(set(q["options"])), 4)
                    self.assertEqual(q["options"].count(word["fr"]), 1)
                if q["kind"] == "listen_quiz":
                    self.assertEqual(len({normalize(option) for option in q["options"]}), 4)
                    self.assertEqual(q["options"].count(word["ru"]), 1)
                answer = word["fr"] if q["kind"] == "quiz" else (word["ru"] if q["kind"] == "listen_quiz" else normalize(word["ru"], True))
                data = dict(answer=answer, run_id=run["id"], position=index)
                self.assertEqual(self.post("/answer", **data).status_code, 200)
                scored = self.run_record()
                self.assertEqual(scored["correct"], index+1)
                self.post("/answer", **data)
                self.assertEqual(self.run_record()["xp"], scored["xp"])
                correction = self.client.get("/practice").get_data(as_text=True)
                self.assertIn("Bien joué", correction)
                self.assertIn('data-auto-speak=', correction)
                self.assertIn('data-speak="'+word["ru"]+'"', correction)
                self.post("/next", run_id=run["id"], position=index)
                self.post("/next", run_id=run["id"], position=index)
                self.assertEqual(self.run_record()["position"], index+1)
            self.assertIsNotNone(self.run_record()["finished"])
            self.assertIn("Sans faute", self.client.get("/practice").get_data(as_text=True))
        self.assertEqual(self.client.get("/progress").status_code, 200)

    def test_combo_reward_and_interruption_keep_earned_xp(self):
        self.read_sheet()
        self.post("/start", mode="quiz")
        for index in range(2):
            run = self.run_record()
            word = BY_ID[json.loads(run["questions"])[index]["word_id"]]
            response = self.post("/answer", answer=word["fr"], run_id=run["id"], position=index)
            self.assertIn(f'data-feedback-id="{run["id"]}:{index}"', response.get_data(as_text=True))
            self.post("/next", run_id=run["id"], position=index)
        self.assertIn("Bonus +2 XP", response.get_data(as_text=True))
        earned = self.run_record()["xp"]
        response = self.post("/answer", answer="wrong", run_id=run["id"], position=2)
        self.assertIn("Série de 2 interrompue", response.get_data(as_text=True))
        run = self.run_record()
        self.assertEqual(run["combo"], 0)
        self.assertEqual(run["xp"], earned)
        self.assertEqual(json.loads(run["feedback"])["lost_combo"], 2)

    def test_review_and_answer_not_exposed(self):
        self.read_sheet()
        self.assertIn("Aucun mot", self.post("/start", mode="review").get_data(as_text=True))
        self.post("/start", mode="type")
        run = self.run_record()
        word = BY_ID[json.loads(run["questions"])[0]["word_id"]]
        body = self.client.get("/practice").get_data(as_text=True)
        self.assertNotIn('data-speak="'+word["ru"]+'"', body)
        self.post("/answer", answer="неправильно", run_id=run["id"], position=0)
        correction = self.client.get("/practice").get_data(as_text=True)
        self.assertIn('data-auto-speak=', correction)
        self.assertIn('data-speak="'+word["ru"]+'"', correction)
        review = self.post("/start", mode="review")
        self.assertEqual(review.status_code, 200)
        questions = json.loads(self.run_record()["questions"])
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["word_id"], word["id"])

    def test_csrf_settings_favorites_and_stale_form(self):
        self.read_sheet()
        self.assertEqual(self.client.post("/start", data={"mode":"quiz"}).status_code, 400)
        self.assertEqual(self.post("/settings", goal=9999, length=10).status_code, 400)
        self.post("/settings", name="<script>alert(1)</script>", goal=100, length=5, strict="on")
        self.assertIn("&lt;script&gt;", self.client.get("/").get_data(as_text=True))
        self.post("/favorite/1")
        self.assertIn("дом", self.client.get("/vocabulary?status=favorites").get_data(as_text=True))
        self.post("/favorite/1")
        self.assertIn("Aucun mot", self.client.get("/vocabulary?status=favorites").get_data(as_text=True))
        self.post("/start", mode="quiz")
        run = self.run_record()
        self.post("/answer", run_id="old", position=0, answer="oops")
        self.assertEqual(self.run_record()["correct"], 0)
        exported = self.client.get("/export").get_json()
        self.assertEqual(exported["settings"]["goal"], 100)
        self.assertEqual(exported["settings"]["strict"], 1)

    def test_themes_and_voice_preferences_survive_reload(self):
        for theme in THEMES:
            response = self.post("/settings", name="Test", goal=50, length=10,
                                 theme=theme, voice="dmitry", speech_rate="slow", browser_voice="Russian voice")
            self.assertEqual(response.status_code, 200)
            self.assertIn(f'data-theme="{theme}"', response.get_data(as_text=True))
            for route in ("/", "/vocabulary", "/alphabet", "/progress"):
                self.assertIn(f'data-theme="{theme}"', self.client.get(route).get_data(as_text=True))
        self.assertEqual(self.post("/settings", goal=50, length=10, theme="invalid").status_code, 400)
        self.assertEqual(self.post("/settings", goal=50, length=10, voice="invalid").status_code, 400)
        exported = self.client.get("/export").get_json()["settings"]
        self.assertEqual(exported["voice"], "dmitry")
        self.assertEqual(exported["speech_rate"], "slow")
        self.assertEqual(exported["browser_voice"], "Russian voice")

    def test_partial_preferences_save_immediately_and_preserve_other_values(self):
        import sqlite3
        from contextlib import closing
        initial = self.client.get('/export').get_json()['settings']
        values = dict(name='Camille', goal=100, length=15, strict=1, sound=0,
                      theme='full-dark', voice='dmitry', speech_rate='slow', browser_voice='Russian A')
        expected = dict(initial)
        for field,value in values.items():
            response = self.post('/settings/interface', **{field:value})
            self.assertEqual(response.get_json(), {'saved':True})
            expected[field] = value
            with closing(sqlite3.connect(self.app.config['DATABASE'])) as connection:
                connection.row_factory = sqlite3.Row
                stored = dict(connection.execute('SELECT * FROM settings WHERE id=?', (initial['id'],)).fetchone())
            self.assertEqual(stored, expected)
        self.assertIn('data-theme="full-dark"', self.client.get('/settings').get_data(as_text=True))
        self.post('/settings/interface', strict=0, sound=1, browser_voice='')
        saved = self.client.get('/export').get_json()['settings']
        self.assertEqual((saved['strict'],saved['sound'],saved['browser_voice']), (0,1,''))
        for values in [dict(goal=31),dict(length=6),dict(strict=2),dict(sound='on'),dict(theme='bad'),dict(voice='bad'),dict(speech_rate='bad'),dict(name='Changed',goal=999)]:
            response = self.post('/settings/interface', **values)
            self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.get('/export').get_json()['settings']['name'], 'Camille')

    def test_logout_is_in_header_and_settings_are_automatic(self):
        from html.parser import HTMLParser
        class HeaderForms(HTMLParser):
            def __init__(self):
                super().__init__(); self.header=False; self.logout=False; self.csrf=False
            def handle_starttag(self,tag,attributes):
                attrs=dict(attributes)
                if tag=='header': self.header=True
                if self.header and tag=='form' and attrs.get('action')=='/logout':
                    self.logout=attrs.get('method')=='post'
                if self.header and tag=='input' and attrs.get('name')=='csrf': self.csrf=True
            def handle_endtag(self,tag):
                if tag=='header': self.header=False
        body = self.client.get('/settings').get_data(as_text=True)
        parser = HeaderForms(); parser.feed(body)
        self.assertTrue(parser.logout and parser.csrf)
        self.assertIn('id="settings-save-status"',body)
        self.assertIn('data-autosave="1"',body)
        self.assertNotIn('Enregistrer mes préférences',body)
        self.assertNotIn('puis enregistre',body)

    def test_ten_primary_colors_are_saved_independently_from_brightness(self):
        from app import COLORS
        self.assertEqual(len(COLORS),10)
        self.post('/settings/interface',theme='full-dark')
        for color in COLORS:
            self.assertEqual(self.post('/settings/interface',accent_color=color).get_json(),{'saved':True})
            body=self.client.get('/settings').get_data(as_text=True)
            self.assertIn(f'data-color="{color}"',body)
            self.assertIn('data-theme="full-dark"',body)
            self.assertEqual(body.count('name="accent_color"'),10)
        self.assertEqual(self.post('/settings/interface',accent_color='invalid').status_code,400)
        self.assertEqual(self.post('/settings',goal=50,length=10,accent_color='invalid').status_code,400)
        self.post('/settings',name='Test',goal=50,length=10,theme='light')
        saved=self.client.get('/export').get_json()['settings']
        self.assertEqual(saved['theme'],'light')
        self.assertEqual(saved['accent_color'],'slate')

    def test_live_writing_check_does_not_score_or_reveal_answer(self):
        self.read_sheet()
        self.post("/start", mode="type")
        run = self.run_record()
        word = BY_ID[json.loads(run["questions"])[0]["word_id"]]
        data = dict(run_id=run["id"], position=0)
        for answer, matches in [("", False), ("неправильно", False), (normalize(word["ru"], True), True)]:
            response = self.post("/check-answer", answer=answer, **data)
            self.assertEqual(response.get_json(), {"matches": matches})
        self.assertEqual(self.run_record()["xp"], 0)
        self.assertIsNone(self.run_record()["feedback"])
        self.post("/answer", answer=word["ru"], auto_advance=1, **data)
        self.assertIn('data-auto-next="1"', self.client.get("/practice").get_data(as_text=True))
        self.assertTrue(self.post("/check-answer", answer=word["ru"], **data).get_json()["stale"])

    def test_empty_enter_answer_is_corrected_spoken_and_can_advance(self):
        self.read_sheet()
        self.post("/start", mode="copy")
        run = self.run_record()
        word = BY_ID[json.loads(run["questions"])[0]["word_id"]]
        response = self.post("/answer", answer="", run_id=run["id"], position=0, auto_advance=1)
        body = response.get_data(as_text=True)
        self.assertIn("Je ne sais pas", body)
        self.assertIn('data-speak="'+word["ru"]+'"', body)
        self.assertIn('data-auto-next="1"', body)
        self.assertEqual(self.run_record()["correct"], 0)
        self.assertEqual(self.run_record()["xp"], 0)
        self.post("/next", run_id=run["id"], position=0)
        self.assertEqual(self.run_record()["position"], 1)
        self.assertIn('id="russian-input"', self.client.get("/practice").get_data(as_text=True))

    def test_seamless_session_returns_each_view_without_redirects(self):
        self.read_sheet()
        self.post("/settings", name="Test", goal=50, length=5)
        self.post("/start", mode="copy")
        for position in range(5):
            run = self.run_record()
            word = BY_ID[json.loads(run["questions"])[position]["word_id"]]
            data = dict(csrf=self.csrf, run_id=run["id"], position=position, answer=word["ru"], auto_advance="1")
            response = self.client.post("/answer", data=data, headers={"X-Slovo-Transition": "1"})
            self.assertEqual(response.status_code, 200)
            self.assertIn('data-auto-next="1"', response.get_data(as_text=True))
            response = self.client.post("/next", data=data, headers={"X-Slovo-Transition": "1"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.run_record()["position"], position+1)
            self.assertIn('class="result-card"' if position == 4 else 'id="russian-input"',
                          response.get_data(as_text=True))
        self.assertEqual(self.run_record()["correct"], 5)

    def test_existing_database_is_migrated_without_data_loss(self):
        import sqlite3
        old_path = Path(self.tmp.name) / "old.sqlite3"
        with sqlite3.connect(old_path) as db:
            db.executescript("""CREATE TABLE settings(id INTEGER PRIMARY KEY,name TEXT,goal INTEGER,
                length INTEGER,strict INTEGER,sound INTEGER);
                INSERT INTO settings VALUES(1,'Ancien profil',100,5,1,0);
                CREATE TABLE mastery(word_id INTEGER PRIMARY KEY,attempts INTEGER DEFAULT 0,
                correct INTEGER DEFAULT 0,chain INTEGER DEFAULT 0,due TEXT,favorite INTEGER DEFAULT 0);
                INSERT INTO mastery(word_id,attempts,correct,chain,favorite) VALUES(1,3,3,3,1);""")
        db.close()
        app = create_app({"TESTING":True,"DATABASE":str(old_path)})
        client = app.test_client()
        self.assertEqual(client.get("/export").status_code, 302)
        result = app.test_cli_runner().invoke(args=["claim-local", "ancien"], input="Mon ancien mot de passe\nMon ancien mot de passe\n")
        self.assertEqual(result.exit_code, 0, result.output)
        client.get("/login")
        with client.session_transaction() as state:
            token = state["csrf"]
        client.post("/login", data={"csrf": token, "username": "ancien", "password": "Mon ancien mot de passe"})
        profile = client.get("/export").get_json()
        self.assertEqual(profile["settings"]["name"], "Ancien profil")
        self.assertEqual(profile["settings"]["goal"], 100)
        self.assertEqual(profile["settings"]["theme"], "normal")
        self.assertEqual(profile["words"][0]["chain"], 3)
        self.assertEqual(profile["words"][0]["favorite"], 1)
        self.assertEqual(len(list(Path(self.tmp.name).glob("old.pre-accounts-*.sqlite3"))), 1)
        create_app({"TESTING":True,"DATABASE":str(old_path)})  # migration is repeatable

    def test_alphabet_letter_and_word_audio(self):
        from html.parser import HTMLParser

        class Buttons(HTMLParser):
            def __init__(self):
                super().__init__()
                self.audio = []

            def handle_starttag(self, tag, attrs):
                attributes = dict(attrs)
                if tag == "button" and "data-speak" in attributes:
                    self.audio.append(attributes)

        self.assertEqual(len(LETTERS), 33)
        self.assertEqual(len({item["letter"] for item in LETTERS}), 33)
        body = self.client.get("/alphabet").get_data(as_text=True)
        parser = Buttons()
        parser.feed(body)
        self.assertEqual(len(parser.audio), 33 * 4)
        self.assertEqual(sum(b.get("data-speech-rate") == "slow" for b in parser.audio), 66)
        self.assertEqual([b["data-speak"] for b in parser.audio if "lettre О" in b["aria-label"]], ["о́", "о́"])
        self.assertIn("Ce signe ne se prononce pas seul.", body)
        fixture = Path(self.tmp.name) / "letters.mp3"
        fixture.write_bytes(b"ID3-letter-fixture")
        with patch("app.generate_audio", return_value=fixture) as generate:
            for item in LETTERS:
                self.assertIn(item["letter"].lower(), item["example"].lower())
                for kind in ("name", "example"):
                    with self.client.get(f'/audio/letter/{item["letter"]}/{kind}?voice=dmitry&rate=slow') as response:
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.mimetype, "audio/mpeg")
                        self.assertEqual(generate.call_args.args[:3], (item[kind], "dmitry", "slow"))
            for button in parser.audio:
                with self.client.get(button["data-audio-url"]) as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(generate.call_args.args[0], button["data-speak"])
        for path in ("/audio/letter/A/name", "/audio/letter/Б/invalid"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/audio/letter/Б/name?voice=invalid").status_code, 400)
        self.assertEqual(self.client.get("/audio/letter/Б/name?rate=invalid").status_code, 400)
        with patch("app.generate_audio", side_effect=RuntimeError("offline")):
            self.assertEqual(self.client.get("/audio/letter/Б/name").status_code, 503)

    def test_audio_routes_validate_and_handle_service_failure(self):
        self.assertEqual(self.client.get("/audio/999999").status_code, 404)
        self.assertEqual(self.client.get("/audio/1?voice=invalid").status_code, 400)
        self.assertEqual(self.client.get("/audio/sample?rate=invalid").status_code, 400)
        fixture = Path(self.tmp.name) / "sample.mp3"
        fixture.write_bytes(b"ID3-audio-fixture")
        with patch("app.generate_audio", return_value=fixture) as generate:
            with self.client.get("/audio/1?voice=dmitry&rate=slow") as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "audio/mpeg")
                self.assertEqual(response.data, b"ID3-audio-fixture")
            self.assertEqual(generate.call_args.args[:3], (BY_ID[1]["ru"], "dmitry", "slow"))
        with patch("app.generate_audio", side_effect=RuntimeError("offline")):
            self.assertEqual(self.client.get("/audio/sample").status_code, 503)
        from speech import AudioBusy
        with patch("app.generate_audio", side_effect=AudioBusy), patch("app.generate_offline_audio") as fallback:
            response = self.client.get("/audio/1?fallback=offline")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.headers["Retry-After"], "1")
            fallback.assert_not_called()

    def test_speech_cache_is_complete_and_reused(self):
        cache = Path(self.tmp.name) / "audio"
        async def save(temporary):
            Path(temporary).write_bytes(b"ID3-generated")
        with patch("edge_tts.Communicate") as communicate:
            communicate.return_value.save.side_effect = save
            one = generate_audio("ко́фе", "svetlana", "normal", cache)
            two = generate_audio("кофе", "svetlana", "normal", cache)
            self.assertEqual(one, two)
            self.assertEqual(one.read_bytes(), b"ID3-generated")
            communicate.assert_called_once_with("кофе", "ru-RU-SvetlanaNeural", rate="-10%")
        self.assertEqual(len(list(cache.iterdir())), 1)

    def test_book_lesson_audio_uses_labelled_offline_voice_on_request(self):
        with patch("app.generate_audio", side_effect=RuntimeError("offline")), \
             patch("app.generate_offline_audio", return_value=b"RIFF-offline-recording") as offline:
            for path, phrase in (("/audio/book/la-maison/0", "— Ива́н, вот дом."), ("/audio/1", BY_ID[1]["ru"])):
                offline.reset_mock()
                with self.client.get(path) as response:
                    self.assertEqual(response.status_code, 503)
                    offline.assert_not_called()
                with self.client.get(f"{path}?fallback=offline") as response:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.mimetype, "audio/wav")
                    self.assertEqual(response.headers["X-Slovo-Audio-Voice"], "offline")
                    self.assertEqual(response.data, b"RIFF-offline-recording")
                offline.assert_called_once_with(phrase)

    def test_speech_retries_a_truncated_recording_with_the_same_voice(self):
        from edge_tts.exceptions import IncompleteAudio

        cache = Path(self.tmp.name) / "audio"

        with patch("edge_tts.Communicate") as communicate:
            async def save(file):
                if communicate.call_count == 1:
                    Path(file).write_bytes(b"ID3-cut-off")
                    raise IncompleteAudio("Connection closed")
                Path(file).write_bytes(b"ID3-complete")

            communicate.return_value.save.side_effect = save
            path = generate_audio("ма́сса", "dmitry", "normal", cache)
            self.assertEqual(path.read_bytes(), b"ID3-complete")
            self.assertEqual(communicate.call_count, 2)
            for call in communicate.call_args_list:
                self.assertEqual(call.args, ("масса", "ru-RU-DmitryNeural"))
                self.assertEqual(call.kwargs, {"rate": "-10%"})

    def test_speech_preserves_stress_for_isolated_o(self):
        cache = Path(self.tmp.name) / "audio"

        async def save(temporary):
            Path(temporary).write_bytes(b"ID3-generated")

        with patch("edge_tts.Communicate") as communicate:
            communicate.return_value.save.side_effect = save
            bare = generate_audio("о", "svetlana", "normal", cache)
            stressed = generate_audio("о́", "svetlana", "normal", cache)
            self.assertNotEqual(bare, stressed)
            self.assertEqual(generate_audio("о́", "svetlana", "normal", cache), stressed)
            communicate.assert_called_with("о́", "ru-RU-SvetlanaNeural", rate="-10%")
            self.assertEqual(communicate.call_count, 2)


if __name__ == "__main__":
    unittest.main()

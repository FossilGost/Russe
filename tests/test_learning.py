"""Unlock enforcement, earned XP, boundaries and persisted existing progress."""
import json
import sqlite3
import unittest
from pathlib import Path
from data.book_lessons import load_book_lessons
import test_app
from app import BY_ID, CATEGORIES, MODES, create_app
from data.calendar_numbers import DAYS_CATEGORY, MONTHS_CATEGORY
from data.learning import TOPIC_XP, MODE_XP, SHEET_LEVELS, sheet_level


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_app.SlovoTests()
        self.fixture.setUp()
        self.app = self.fixture.app
        self.app.config['PROGRESSION_ENABLED'] = True
        self.client = self.fixture.client
        self.post = self.fixture.post

    def tearDown(self):
        self.fixture.tearDown()

    def seed_existing_xp(self, xp):
        with self.client.session_transaction() as session:
            user = session['user_id']
        with sqlite3.connect(self.app.config['DATABASE']) as db:
            db.execute("DELETE FROM answers WHERE run_id='historical-fixture' AND user_id=?", (user,))
            db.execute("INSERT INTO answers(user_id,run_id,position,word_id,correct,xp,day) VALUES(?,'historical-fixture',0,1,1,?,'2026-01-01')", (user,xp))

    def test_sheet_locks_apply_to_practice_and_audio(self):
        self.assertEqual(self.client.get('/audio/fiche/verbes/0').status_code,404)
        self.assertEqual(self.client.get('/courses/verbes-2').status_code,302)
        self.assertIn("Ce quiz se débloque",self.post("/start",sheet="verbes",mode="quiz").get_data(as_text=True))
        self.assertEqual(self.client.get('/export').get_json()['runs'],[])
        self.seed_existing_xp(1000)
        self.assertEqual(self.client.get('/courses/verbes-2').status_code,200)
        self.fixture.read_sheet("verbes")
        self.assertEqual(self.post("/start",sheet="verbes",mode="quiz").status_code,200)

    def test_new_year_sheets_have_independent_training(self):
        self.seed_existing_xp(500)
        sheets = [s for s in test_app.SHEETS if s["category"] == "Le Nouvel An"]
        self.assertEqual([len(s["words"]) for s in sheets], [8, 8])
        for sheet in sheets:
            self.assertTrue(all(row[3] != row[0] and row[4] for row in sheet["dialogues"]))
            self.assertIn("Новогодний_словарь_RU-FR.pdf", self.client.get(
                "/courses/" + sheet["slug"]).get_data(as_text=True))
        self.fixture.read_sheet("nouvel-an")
        self.post("/start", mode="quiz", category="Le Nouvel An")
        questions = json.loads(self.fixture.run_record()["questions"])
        self.assertTrue(questions)
        self.assertTrue(all(464 <= q["word_id"] <= 471 for q in questions))
        self.assertIn("Confirme la lecture", self.post("/start", mode="quiz", sheet="nouvel-an-2").get_data(as_text=True))

    def test_place_sheet_examples_and_training(self):
        slug = "prepositions-5"
        self.seed_existing_xp(750)
        page = self.client.get("/courses/" + slug).get_data(as_text=True)
        self.assertIn("Мяч ря́дом с коро́бкой.", page)
        self.assertIn("Ло́дка проплыва́ет под мосто́м.", page)
        self.assertIn("Confirme la lecture", self.post("/start", mode="quiz", sheet=slug).get_data(as_text=True))
        self.fixture.read_sheet(slug)
        self.post("/start", mode="quiz", sheet=slug)
        questions = json.loads(self.fixture.run_record()["questions"])
        self.assertTrue(questions)
        self.assertTrue(all(452 <= q["word_id"] <= 463 for q in questions))

    def test_opening_a_sheet_does_not_confirm_reading(self):
        self.seed_existing_xp(2250)
        page = self.client.get('/courses/nombres').get_data(as_text=True)
        self.assertIn("J’ai lu cette fiche", page)
        self.assertNotIn("Accéder au test", page)
        for data in ({"sheet": "nombres"}, {"category": "Les nombres de 0 à 100"}, {}):
            self.assertIn("lecture", self.post("/start", mode="quiz", **data).get_data(as_text=True))
        self.assertEqual(self.client.get("/export").json["runs"], [])
        self.assertEqual(self.client.get('/entrainements?foundation=alphabet').location, '/courses/alphabet')
        self.fixture.read_sheet("alphabet")
        self.assertEqual(self.client.get('/entrainements?foundation=alphabet').status_code, 200)
        self.assertNotIn('name="sheet"',self.client.get('/entrainements').get_data(as_text=True))

    def test_unread_subsets_excluded_from_all_sessions_and_choices(self):
        self.seed_existing_xp(2250)
        self.fixture.read_sheet()
        allowed = next(s["words"] for s in test_app.SHEETS if s["slug"] == "nombres")
        eligible = {w["id"] for w in allowed}
        self.assertNotIn('value="nombres-2"',self.client.get('/entrainements').get_data(as_text=True))
        for mode in ("quiz", "mixed", "type", "listen_quiz", "dictation", "copy"):
            for category in ("", "Les nombres de 0 à 100"):
                self.post('/start', mode=mode, category=category)
                questions = json.loads(self.fixture.run_record()["questions"])
                self.assertTrue(questions)
                for q in questions:
                    self.assertIn(q["word_id"], eligible)
                    label = "fr" if q["kind"] == "quiz" else "ru"
                    self.assertLessEqual(set(q["options"]), {w[label] for w in allowed})
        self.assertIn("Confirme la lecture",self.post("/start",mode="quiz",sheet="nombres-2").get_data(as_text=True))
        self.fixture.read_sheet("nombres-2")
        self.post("/start",mode="quiz",sheet="nombres-2")
        self.assertEqual(self.fixture.run_record()["category"],"Les nombres de 0 à 100")
        self.assertTrue(all(11 <= int(BY_ID[q["word_id"]]["fr"]) <= 20
                            for q in json.loads(self.fixture.run_record()["questions"])))

    def test_old_session_and_due_words_require_reading(self):
        self.post("/courses/nombres/complete")
        self.post("/start",mode="copy")
        run = self.fixture.run_record()
        with sqlite3.connect(self.app.config["DATABASE"]) as db:
            db.execute("UPDATE runs SET questions=? WHERE id=?",
                       (json.dumps([dict(word_id=1,kind="copy",options=[])]),run["id"]))
            db.execute("INSERT INTO mastery(user_id,word_id,due) VALUES(?,1,'2000-01-01')",(run["user_id"],))
        self.assertEqual(self.client.get("/practice").location,"/entrainements")
        self.post("/answer",run_id=run["id"],position=0,answer="дом")
        self.assertEqual(self.client.get("/export").json["answers"],[])
        self.assertIn("Aucun mot",self.post("/start",mode="review").get_data(as_text=True))
        self.fixture.read_sheet("quotidien")
        self.post("/start",mode="review")
        self.assertEqual(json.loads(self.fixture.run_record()["questions"])[0]["word_id"],1)

    def test_all_sheet_unlock_boundaries(self):
        slugs = [slug for batch in SHEET_LEVELS.values() for slug in batch]
        self.assertCountEqual(slugs, [s["slug"] for s in test_app.SHEETS])
        for level, batch in SHEET_LEVELS.items():
            threshold = 250 * (level - 1)
            if threshold:
                self.seed_existing_xp(threshold - 1)
                before = self.client.get('/courses?access=available').get_data(as_text=True)
                for slug in batch:
                    self.assertNotIn(f'href="/courses/{slug}"', before)
            self.seed_existing_xp(threshold)
            after = self.client.get('/courses?access=available').get_data(as_text=True)
            self.assertIn(f'Niveau {level}', after)
            for sheet in test_app.SHEETS:
                self.assertEqual(f'href="/courses/{sheet["slug"]}"' in after, sheet_level(sheet)<=level)

    def test_sheet_threshold_from_training_and_lessons(self):
        self.fixture.read_sheet()
        self.seed_existing_xp(240)
        self.assertEqual(self.client.get('/courses/nombres-2').status_code,302)
        self.assertNotIn('value="nombres-2"',self.client.get('/entrainements').get_data(as_text=True))
        self.post('/start',mode='quiz',sheet='nombres-2')
        self.assertEqual(self.client.get('/export').get_json()['runs'],[])
        self.post('/start',mode='quiz')
        run=self.fixture.run_record()
        word=BY_ID[json.loads(run['questions'])[0]['word_id']]
        body=self.post('/answer',run_id=run['id'],position=0,answer=word['fr']).get_data(as_text=True)
        self.assertIn('Niveau 2',body)
        self.assertIn('Les nombres de 11 à 20',body)
        self.assertEqual(self.client.get('/courses/nombres-2').status_code,200)
        self.seed_existing_xp(465)
        lesson=load_book_lessons(Path(self.app.root_path)/'data/book_lessons')[0]
        body=self.post('/courses/livre/la-maison?section=validation',
                       **{f'answer_{i}':q['correct'] for i,q in enumerate(lesson['quiz'],1)}).get_data(as_text=True)
        self.assertIn('Niveau 3',body)
        self.assertEqual(self.client.get('/courses/verbes').status_code,200)

    def test_basics_and_server_side_locks(self):
        self.fixture.read_sheet()
        self.assertEqual(set(TOPIC_XP), set(CATEGORIES))
        self.assertEqual(set(MODE_XP), set(MODES))
        progress = self.client.get('/progress').get_data(as_text=True)
        self.assertIn('Palier 1', progress)
        self.assertIn('Encore <strong>60 XP</strong>', progress)
        self.assertIn('quiz-locked', self.client.get('/entrainements').get_data(as_text=True))
        for mode,category in [('dictation',''),('type',''),('quiz','Les prépositions'),('copy','Les pronoms'),('mixed','Au quotidien')]:
            self.assertIn('Ce quiz se débloque', self.post('/start', mode=mode, category=category).get_data(as_text=True))
            self.assertEqual(self.client.get('/export').get_json()['runs'], [])
        self.post('/start', mode='quiz')
        run = self.fixture.run_record()
        for question in json.loads(run['questions']):
            self.assertEqual(TOPIC_XP[BY_ID[question['word_id']]['category']], 0)
            allowed = {w['fr'] for w in BY_ID.values() if TOPIC_XP[w['category']]==0}
            self.assertTrue(set(question['options']) <= allowed)
        self.assertEqual(self.client.get('/courses').status_code, 200)
        self.assertEqual(self.client.get('/vocabulary').status_code, 200)

    def test_unlocks_are_earned_and_errors_do_not_remove_them(self):
        self.fixture.read_sheet()
        self.seed_existing_xp(50)
        self.post('/start', mode='quiz')
        run = self.fixture.run_record()
        question = json.loads(run['questions'])[0]
        word = BY_ID[question['word_id']]
        data = dict(run_id=run['id'],position=0,answer=word['fr'])
        response = self.client.post('/answer', data={'csrf':self.fixture.csrf,**data}, headers={'X-Slovo-Transition':'1'})
        self.assertIn('Nouveau contenu débloqué', response.get_data(as_text=True))
        self.assertIn('Écoute et choisis', response.get_data(as_text=True))
        self.post('/answer', **data)  # repeated answers must not multiply XP
        self.assertEqual(self.client.get('/export').get_json()['stats']['xp'], 60)
        self.post('/start', mode='listen_quiz', category='Les nombres de 0 à 100')
        run = self.fixture.run_record()
        self.assertEqual(run['mode'], 'listen_quiz')
        question = json.loads(run['questions'])[0]
        wrong = next(v for v in question['options'] if v != BY_ID[question['word_id']]['ru'])
        self.post('/answer',run_id=run['id'],position=0,answer=wrong)
        self.assertEqual(self.client.get('/export').get_json()['stats']['xp'], 60)
        self.post('/start',mode='listen_quiz')
        self.assertEqual(self.fixture.run_record()['mode'],'listen_quiz')

    def test_historical_xp_unlock_boundaries_persist_and_are_per_account(self):
        self.fixture.read_sheet()
        for mode,threshold in [('listen_quiz',60),('type',150),('mixed',300),('dictation',500)]:
            self.seed_existing_xp(threshold-1)
            before = len(self.client.get('/export').get_json()['runs'])
            self.post('/start',mode=mode)
            self.assertEqual(len(self.client.get('/export').get_json()['runs']), before)
            self.seed_existing_xp(threshold)
            self.post('/start',mode=mode)
            self.assertEqual(self.fixture.run_record()['mode'],mode)
        self.seed_existing_xp(1500)
        self.fixture.read_sheet('prepositions')
        self.post('/start',mode='dictation',category='Les prépositions')
        self.assertEqual(self.fixture.run_record()['category'],'Les prépositions')
        restarted = create_app({'TESTING':True,'DATABASE':self.app.config['DATABASE']}).test_client()
        restarted.get('/login')
        with restarted.session_transaction() as state:
            token = state['csrf']
        restarted.post('/login',data={'csrf':token,'username':'testeur','password':'Une phrase de test 123'})
        self.assertIn('Tous les quiz sont débloqués',restarted.get('/progress').get_data(as_text=True))
        self.post('/logout')
        with self.client.session_transaction() as state:
            self.fixture.csrf = state['csrf']
        self.post('/register',username='debutant',password='Une phrase de test 123',confirmation='Une phrase de test 123')
        self.assertIn('Palier 1',self.client.get('/progress').get_data(as_text=True))
        self.assertEqual(self.client.get('/export').get_json()['stats']['xp'],0)

    def test_large_locks_and_sheet_levels(self):
        from data.courses import COURSES
        course=next(item for item in COURSES if item['category']=='Les pronoms')
        path='/courses/'+course['slug']
        training=self.client.get('/entrainements').get_data(as_text=True)
        self.assertIn('class="content-lock-icon"',training)
        self.assertIn('width="72" height="72"',training)
        index=self.client.get('/courses').get_data(as_text=True)
        self.assertIn('course-locked',index)
        self.assertNotIn('href="'+path+'"',index)
        self.assertEqual(self.client.get(path).status_code,302)
        self.post(path+'/complete')
        self.assertEqual(self.client.get('/export').get_json()['courses'],[])
        self.seed_existing_xp(250)
        self.assertEqual(self.client.get(path).status_code,200)
        self.assertIn('href="'+path+'"',self.client.get('/courses').get_data(as_text=True))
        self.seed_existing_xp(2250)
        self.assertNotIn('class="content-lock"',self.client.get('/entrainements').get_data(as_text=True))
        self.seed_existing_xp(2250)
        self.assertNotIn('class="content-lock"',self.client.get('/courses').get_data(as_text=True))

    def test_previously_completed_course_stays_accessible(self):
        from data.courses import COURSES
        course=next(item for item in COURSES if item['category']=='Les prépositions')
        with self.client.session_transaction() as session:
            user=session['user_id']
        with sqlite3.connect(self.app.config['DATABASE']) as db:
            db.execute('INSERT INTO course_progress(user_id,slug,completed) VALUES(?,?,?)',(user,course['slug'],'2026-01-01'))
        self.assertEqual(self.client.get('/courses/'+course['slug']).status_code,200)
        self.assertIn('href="/courses/'+course['slug']+'"',self.client.get('/courses').get_data(as_text=True))
        filtered = self.client.get('/courses?access=available').get_data(as_text=True)
        self.assertIn('href="/courses/'+course['slug']+'"', filtered)

    def test_access_filters_follow_calendar_unlocks(self):
        self.fixture.read_sheet()
        for page, prefix, days, months in [('/courses','courses',250,500),('/entrainements','training',250,500)]:
            for xp, available, locked in [
                (0, (), (DAYS_CATEGORY, MONTHS_CATEGORY)),
                (days, (DAYS_CATEGORY,), (MONTHS_CATEGORY,)),
                (months, (DAYS_CATEGORY, MONTHS_CATEGORY), ()),
            ]:
                self.seed_existing_xp(xp)
                if prefix=="training" and xp:
                    self.fixture.read_sheet("jours-semaine" if xp==days else "mois-annee")
                with self.subTest(xp=xp, page=page):
                    everything = self.client.get(page).get_data(as_text=True)
                    self.assertLess(everything.index(f'id="{prefix}-available"'),
                                    everything.index(f'id="{prefix}-locked"'))
                    for status, present, absent in [('available', available, locked), ('locked', locked, available)]:
                        response = self.client.get(page, query_string={'access': status})
                        self.assertEqual(response.status_code, 200)
                        body = response.get_data(as_text=True)
                        other_status = 'locked' if status == 'available' else 'available'
                        self.assertIn(f'id="{prefix}-{status}"', body)
                        self.assertNotIn(f'id="{prefix}-{other_status}"', body)
                        for category in present:
                            self.assertIn(category, body)
                        for category in absent:
                            self.assertNotIn(category, body)
        self.seed_existing_xp(2250)
        self.assertIn('Toutes les fiches sont déverrouillées.',
                      self.client.get('/courses?access=locked').get_data(as_text=True))
        for sheet in test_app.SHEETS:
            if sheet['words']:
                self.post('/courses/'+sheet['slug']+'/complete')
        self.assertIn('Tous les entraînements sont déverrouillés.',
                      self.client.get('/?access=locked', follow_redirects=True).get_data(as_text=True))

    def test_calendar_course_shows_only_unlocked_training_modes(self):
        self.seed_existing_xp(250)
        days = self.fixture.read_sheet('jours-semaine')
        self.assertIn('value="'+DAYS_CATEGORY+'"', days)
        for mode in ('quiz', 'copy', 'listen_quiz', 'type'):
            self.assertIn(f'name="mode" value="{mode}"', days)
        for mode in ('mixed', 'dictation'):
            self.assertNotIn(f'name="mode" value="{mode}"', days)
        self.assertEqual(self.client.get('/courses/mois-annee').status_code, 302)
        self.seed_existing_xp(500)
        months = self.fixture.read_sheet('mois-annee')
        self.assertIn('value="'+MONTHS_CATEGORY+'"', months)
        self.assertIn('name="mode" value="type"', months)
        self.post('/start', mode='type', category=MONTHS_CATEGORY)
        run = self.fixture.run_record()
        self.assertTrue(all(BY_ID[q['word_id']]['category'] == MONTHS_CATEGORY and q['kind'] == 'type'
                            for q in json.loads(run['questions'])))


if __name__ == '__main__':
    unittest.main()

"""Unlock enforcement, earned XP, boundaries and persisted existing progress."""
import json
import sqlite3
import unittest
import test_app
from app import BY_ID, CATEGORIES, MODES, create_app
from data.calendar_numbers import DAYS_CATEGORY, MONTHS_CATEGORY
from data.learning import TOPIC_XP, MODE_XP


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

    def test_basics_and_server_side_locks(self):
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
        self.post('/start', mode='listen_quiz', category='Les personnes')
        run = self.fixture.run_record()
        self.assertEqual(run['mode'], 'listen_quiz')
        question = json.loads(run['questions'])[0]
        wrong = next(v for v in question['options'] if v != BY_ID[question['word_id']]['ru'])
        self.post('/answer',run_id=run['id'],position=0,answer=wrong)
        self.assertEqual(self.client.get('/export').get_json()['stats']['xp'], 60)
        self.post('/start',mode='listen_quiz')
        self.assertEqual(self.fixture.run_record()['mode'],'listen_quiz')

    def test_historical_xp_unlock_boundaries_persist_and_are_per_account(self):
        for mode,threshold in [('listen_quiz',60),('type',150),('mixed',300),('dictation',500)]:
            self.seed_existing_xp(threshold-1)
            before = len(self.client.get('/export').get_json()['runs'])
            self.post('/start',mode=mode)
            self.assertEqual(len(self.client.get('/export').get_json()['runs']), before)
            self.seed_existing_xp(threshold)
            self.post('/start',mode=mode)
            self.assertEqual(self.fixture.run_record()['mode'],mode)
        self.seed_existing_xp(750)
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

    def test_large_locks_and_course_access_follow_the_same_xp_unlocks(self):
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
        self.seed_existing_xp(60)
        self.assertEqual(self.client.get(path).status_code,200)
        self.assertIn('href="'+path+'"',self.client.get('/courses').get_data(as_text=True))
        self.seed_existing_xp(750)
        self.assertNotIn('class="content-lock"',self.client.get('/entrainements').get_data(as_text=True))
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
        for xp, available, locked in [
            (0, (), (DAYS_CATEGORY, MONTHS_CATEGORY)),
            (60, (DAYS_CATEGORY,), (MONTHS_CATEGORY,)),
            (150, (DAYS_CATEGORY, MONTHS_CATEGORY), ()),
        ]:
            self.seed_existing_xp(xp)
            for page, prefix in [('/courses', 'courses'), ('/entrainements', 'training')]:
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
        self.seed_existing_xp(750)
        self.assertIn('Tous les cours sont déverrouillés.',
                      self.client.get('/courses?access=locked').get_data(as_text=True))
        self.assertIn('Tous les entraînements sont déverrouillés.',
                      self.client.get('/?access=locked', follow_redirects=True).get_data(as_text=True))

    def test_calendar_course_shows_only_unlocked_training_modes(self):
        self.seed_existing_xp(60)
        days = self.client.get('/courses/jours-semaine').get_data(as_text=True)
        self.assertIn('value="'+DAYS_CATEGORY+'"', days)
        for mode in ('quiz', 'copy', 'listen_quiz'):
            self.assertIn(f'name="mode" value="{mode}"', days)
        for mode in ('type', 'mixed', 'dictation'):
            self.assertNotIn(f'name="mode" value="{mode}"', days)
        self.assertEqual(self.client.get('/courses/mois-annee').status_code, 302)
        self.seed_existing_xp(150)
        months = self.client.get('/courses/mois-annee').get_data(as_text=True)
        self.assertIn('value="'+MONTHS_CATEGORY+'"', months)
        self.assertIn('name="mode" value="type"', months)
        self.post('/start', mode='type', category=MONTHS_CATEGORY)
        run = self.fixture.run_record()
        self.assertTrue(all(BY_ID[q['word_id']]['category'] == MONTHS_CATEGORY and q['kind'] == 'type'
                            for q in json.loads(run['questions'])))


if __name__ == '__main__':
    unittest.main()

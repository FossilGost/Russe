"""Learning unlocks derived from lifetime XP, including existing progress."""
XP_PER_LEVEL = 250

# First unlock level of each sheet. General training retains its own XP stages.
SHEET_LEVELS = {
    1: ("alphabet", "prononciation", "consonnes-dures-et-molles", "premiers-mots", "quotidien", "table", "nombres"),
    2: ("pronoms", "personnes", "questions", "jours-semaine", "quotidien-2", "nombres-2", "nouvel-an"),
    3: ("verbes", "expressions", "mois-annee", "meteo", "nombres-3", "nouvel-an-2"),
    4: ("mots-interrogatifs", "etre", "loisirs", "nombres-4", "prepositions-5"),
    5: ("verbes-2", "avoir", "possessifs", "quotidien-3", "nombres-5"),
    6: ("etre-2", "petits-mots", "possessifs-2", "premiers-mots-2", "nombres-6"),
    7: ("avoir-2", "possessifs-3", "prepositions", "quotidien-4", "nombres-7"),
    8: ("phrases", "possessifs-4", "prepositions-2", "nombres-8"),
    9: ("petits-mots-2", "possessifs-5", "prepositions-3", "nombres-9"),
    10: ("phrases-2", "petits-mots-3", "prepositions-4", "nombres-10"),
}
SHEET_LEVEL = {slug: level for level, slugs in SHEET_LEVELS.items() for slug in slugs}


def sheet_level(sheet):
    # Newly authored sheets inherit the first level that includes their theme.
    topic_xp = TOPIC_XP.get(sheet["category"], 0)
    return max(SHEET_LEVEL.get(sheet["slug"], 1), 1 + (topic_xp + XP_PER_LEVEL - 1) // XP_PER_LEVEL)


STAGES = [
    dict(xp=0, title="Les premiers mots", categories=["Premiers mots", "Au quotidien", "À table", "Les nombres de 0 à 100"]),
    dict(xp=60, title="Rencontrer et écouter", categories=["Les personnes", "Les pronoms", "Questions", "Les jours de la semaine"]),
    dict(xp=150, title="Vivre et écrire", categories=["Loisirs", "Météo et soirée", "Les verbes", "Les mois de l’année", "Le Nouvel An"]),
    dict(xp=300, title="Assembler les mots", categories=["Petits mots", "Expressions", "Les possessifs"]),
    dict(xp=500, title="Comprendre les phrases", categories=["Être au présent", "Avoir au présent", "Phrases et intonation"]),
    dict(xp=750, title="Se repérer dans l’espace", categories=["Les prépositions"]),
]
MODE_XP = {"quiz": 0, "copy": 0, "review": 0, "listen_quiz": 60, "type": 150, "mixed": 300, "dictation": 500}
TOPIC_XP = {category: stage["xp"] for stage in STAGES for category in stage["categories"]}


def learning_state(xp, enabled=True):
    stages = [dict(stage, number=index+1, unlocked=not enabled or xp >= stage["xp"], remaining=max(0, stage["xp"]-xp))
              for index, stage in enumerate(STAGES)]
    current = next(stage for stage in reversed(stages) if stage["unlocked"])
    following = next((stage for stage in stages if not stage["unlocked"]), None)
    return dict(xp=xp, stages=stages, current=current, following=following,
                percent=min(100, round((xp-current["xp"])/(following["xp"]-current["xp"])*100)) if following else 100,
                modes={mode:dict(xp=required, unlocked=not enabled or xp>=required, remaining=max(0,required-xp)) for mode,required in MODE_XP.items()},
                topics={topic:dict(xp=required, unlocked=not enabled or xp>=required, remaining=max(0,required-xp)) for topic,required in TOPIC_XP.items()})

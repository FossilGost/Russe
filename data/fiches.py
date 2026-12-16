"""Build themed study sheets from the editable catalog without changing stored slugs."""
import json
from pathlib import Path

from data.calendar_numbers import DAYS, MONTHS

DIALOGUES = json.loads(Path(__file__).with_name("fiche_dialogues.json").read_text("utf-8"))
EXAMPLES = json.loads(Path(__file__).with_name("fiche_examples.json").read_text("utf-8"))
THEMES = {
    "Questions et échanges": ("questions", "mots-interrogatifs", "expressions"),
    "Les verbes": ("verbes", "etre", "avoir"),
    "Nombres et calendrier": ("nombres", "jours-semaine", "mois-annee"),
    "Lire et prononcer": ("alphabet", "prononciation", "consonnes-dures-et-molles"),
    "Vie quotidienne": ("premiers-mots", "quotidien", "table", "loisirs", "meteo", "nouvel-an"),
    "Construire une phrase": ("pronoms", "personnes", "possessifs", "phrases", "prepositions", "petits-mots"),
}
# Each row keeps the existing vocabulary identifiers, including non-contiguous sets.
PARTS = {
    "nouvel-an": [("Nouvel An · Le sapin et les cadeaux", range(464,472)),
                  ("Nouvel An · La neige et la fête", range(472,480))],
    "questions": [("Poser des questions au quotidien", [415,416,108,28,146,29,417,418])],
    "mots-interrogatifs": [("Préciser sa question", range(419,427))],
    "verbes": [("Quatre verbes du quotidien", [427,142,140,428,*range(429,452)]),
               ("Activités et habitudes", [131,132,133,134,135,136,137,138,139,141,165,166])],
    "premiers-mots": [("Les mots de la classe", [10,37,75,77,78,81,127,255,258]),
                      ("Les sciences et les mesures", [39,40,42,44,45,257])],
    "quotidien": [("Dans la maison", [1,3,5,9,14,22,36,41,80,167,168]),
                  ("En ville et sur la route", [2,7,17,31,34,43,59,62,65,82,84,107]),
                  ("Vêtements et affaires personnelles", [6,19,23,46,47,48,74,76,125]),
                  ("La nature et les directions", [11,12,35,38,51,56,57,67,68,70,79,160])],
    "petits-mots": [("Où et quand ?", [26,27,30,33,53,54,71,72,117,143,144]),
                    ("Donner son avis", [66,85,86,147,148,149,161,164]),
                    ("Présenter et relier", [20,21,52,55,116,145,256])],
    "possessifs": [("Mon et ton", [93,94,95,96,97,98,169,170]),
                   ("Notre, votre et leur", [99,100,101,102,103,104,105,106,171,172,173]),
                   ("Mes objets et les tiens", range(174,182)),
                   ("Nos objets et les vôtres", range(182,190)),
                   ("À lui, à elle, à eux", range(190,202))],
    "etre": [("Présenter une chose ou une personne", [202,203,207,208,212,216,219,220,223,224]),
             ("Dire où l’on est", [204,205,206,209,210,211,213,214,215,217,218,221,222])],
    "avoir": [("Dire ce que l’on a", range(225,233)), ("Demander et préciser ce qu’on a", range(233,240))],
    "phrases": [("Présenter et montrer", range(240,249)), ("Compter par deux", range(249,255))],
    "prepositions": [("Lieu, direction et provenance", range(259,267)),
                     ("Accompagnement et position", range(267,275)),
                     ("Se déplacer et se situer", range(275,285)),
                     ("Avec, sans et pour", range(285,297)),
                     ("Les prépositions de lieu : dans, sur, à côté…", range(452,464))],
}
SMALL_FR = ("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix")
SUBJECTS = ("я", "ты", "он", "мы", "вы", "они́")


def number_label(value):
    return SMALL_FR[int(value)] if int(value) < len(SMALL_FR) else value


def parts(item, words):
    slug = item["slug"]
    if slug == "nombres":
        ordered = sorted(words, key=lambda w: int(w["fr"]))
        for i in range(10):
            first, last = (10*i+1 if i else 0), 10*(i+1)
            yield f"Les nombres de {first} à {last}", [w for w in ordered if first <= int(w["fr"]) <= last]
    elif slug in PARTS:
        by_id = {w["id"]: w for w in words}
        for title, ids in PARTS[slug]:
            yield title, [by_id[i] for i in ids if i in by_id]
    else:
        if slug in ("jours-semaine", "mois-annee"):
            order = dict((fr, i) for i, (_, fr) in enumerate(DAYS if slug == "jours-semaine" else MONTHS))
            words = sorted(words, key=lambda w: order.get(w["fr"], len(order)))
        yield item["title"], words


def build_sheets(courses, vocabulary):
    sheets = []
    for item in courses:
        base = item["slug"]
        theme = next((name for name, slugs in THEMES.items() if base in slugs), "Autres fiches")
        for i, (title, words) in enumerate(parts(item, vocabulary.groups.get(item["category"], []))):
            slug = f"{base}-{i+1}" if i else base
            sheet = dict(item, slug=slug, base=base, theme=theme, title=title, words=words)
            if slug in ("questions", "mots-interrogatifs"):
                sheet["dialogues"] = DIALOGUES["questions"][int(slug == "mots-interrogatifs")]
            if slug == "verbes":
                sheet["verbs"] = [dict(v, rows=[
                    (form if i == 3 else f"{SUBJECTS[j]} {form}", v["french"][j])
                    for j, form in enumerate(v["forms"])]) for i, v in enumerate(DIALOGUES["verbs"])]
            if base == "nombres":
                sheet["dialogues"] = [[w["ru"], w["fr"]+" · "+number_label(w["fr"]) if int(w["fr"])<11 else w["fr"], "En classe", "Ско́лько у тебя́ карандаше́й?",
                                       "Combien de crayons as-tu ?", w["ru"].capitalize()+".",
                                       "Je n’en ai aucun." if w["fr"] == "0" else "J’en ai "+number_label(w["fr"])+".",
                                       "Ско́лько signifie « combien ». Tu peux répondre simplement par le nombre."]
                                      for w in words]
            if not sheet.get("dialogues") and not sheet.get("verbs") and base not in ("jours-semaine", "mois-annee"):
                sheet["dialogues"] = [word_context(w, vocabulary) for w in words]
            if base == "nombres":
                sheet["goal"] = "Écoute chaque nombre et compte à voix haute."
            elif base in PARTS and base not in ("questions", "mots-interrogatifs"):
                sheet["goal"] = "Préparer, aller à pied, faire et exprimer la possession." if slug == "verbes" else "Écoute les exemples puis entraîne-toi sur les mots de cette fiche."
            if slug == "prepositions-5":
                sheet["goal"] = "Situe la balle par rapport à la boîte, puis apprends à dire « passer par-dessous » et « passer par-dessus »."
                sheet["sections"] = [
                    ("Sur ou au-dessus ?", "На коро́бке signifie que la balle touche le dessus de la boîte. Над коро́бкой laisse un espace entre les deux."),
                    ("Pourquoi la fin de коро́бка change-t-elle ?", "Pour dire où se trouve la balle, retiens les groupes entiers. В et на donnent коро́бке. Под, над, пе́ред, за et ря́дом с donnent коро́бкой. Après от, on dit коро́бки."),
                    ("Sous ou par-dessous ?", "Ло́дка под мосто́м. La barque est sous le pont. Ло́дка проплыва́ет под мосто́м. La barque passe sous le pont. Le verbe indique le passage."),
                ]
                sheet["tip"] = "Place un objet à côté d’une boîte et décris sa position en russe. Déplace-le et recommence."
            if slug == "nouvel-an":
                sheet["goal"] = "Décore le sapin et distingue un cadeau de plusieurs cadeaux."
            elif slug == "nouvel-an-2":
                sheet.update(
                    goal="Retrouve le Père Gel et la Fille des neiges, puis entre dans la ronde.",
                    sections=[
                        ("Un flocon, des flocons", "Снежи́нка devient снежи́нки au pluriel. Écoute la dernière voyelle de chaque mot."),
                        ("Un seul traîneau", "Са́ни s’emploie toujours au pluriel en russe, même pour un seul traîneau. On dit Вот мои́ са́ни ! pour « Voici mon traîneau ! »."),
                        ("La ronde", "Танцева́ть signifie « danser ». Pour parler de la ronde autour du sapin, dis води́ть хорово́д вокру́г ёлки.")],
                    tip="Pour souhaiter la bonne année, dis « С Но́вым го́дом ! ».")
            sheets.append(sheet)
    order = [slug for group in THEMES.values() for slug in group]
    return sorted(sheets, key=lambda s: order.index(s["base"]) if s["base"] in order else len(order))


def word_context(word, vocabulary):
    key = word["id"]
    example = EXAMPLES.get(str(key))
    if 452 <= key <= 461:
        return [word["ru"], word["fr"], "Retrouve la balle", "Где мяч?", "Où est la balle ?", *example, ""]
    if key in (462, 463):
        scene = "Passer par-dessous" if key == 462 else "Passer par-dessus"
        return [word["ru"], word["fr"], scene, *example, "", "", ""]
    if word["category"] == "Les possessifs":
        match = next((w for w in vocabulary.groups[word["category"]]
                      if w["ru"].startswith(word["ru"]+" ")), word)
        example = ("Вот "+match["ru"]+".", "Voici "+match["fr"]+".")
    if 202 <= key <= 246:
        pair = [word["ru"], word["fr"]]
        lines = pair + example if word["ru"].endswith("?") else example + pair
        return [*pair, "Dans la conversation", *lines, ""]
    ru, fr = example or (word["ru"], word["fr"])
    return [word["ru"], word["fr"], "En situation", ru, fr, "", "", ""]


def sheet_lines(sheet):
    lines = []
    for row in sheet.get("dialogues", []):
        lines.extend([row[0], row[3], row[5]])
    for verb in sheet.get("verbs", []):
        lines.extend([verb["name"], verb["q"], verb["reply"]])
        lines.extend(ru for ru, _ in verb["rows"])
    return list(dict.fromkeys(filter(None, lines)))

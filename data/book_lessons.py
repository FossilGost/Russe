"""Load the ordered book lessons from UTF-8 JSON files."""

import json
import re
import unicodedata


ROMANIZATION = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    ("a", "b", "v", "g", "d", "e", "yo", "zh", "z", "i", "ï", "k", "l",
     "m", "n", "o", "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh",
     "shch", "ʺ", "y", "ʹ", "è", "yu", "ya"),
))


def romanize(text):
    return "".join(
        ROMANIZATION.get(char.lower(), char).capitalize() if char.isupper()
        else ROMANIZATION.get(char, char)
        for char in text
    )


def normalize_book_answer(text, language):
    text = unicodedata.normalize("NFC", text).casefold().replace("\u0301", "")
    if language == "fr":
        text = "".join(char for char in unicodedata.normalize("NFD", text)
                       if not unicodedata.combining(char)).replace("œ", "oe")
    else:
        text = text.replace("ё", "е")
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def book_dialogues(lesson):
    passages = []
    offset = 0
    for size in lesson.get("dialogue_groups") or [len(lesson["examples"])]:
        passages.append([(index, ru, romanize(ru), fr)
                         for index, (ru, fr) in enumerate(lesson["examples"][offset:offset + size], offset)])
        offset += size
    return passages


def book_answers(question):
    if "choices" in question:
        return [question["choices"][index] for index in question["correct"]]
    return question["answers"]


def prepare_book_lesson(slug, position, lesson):
    for key in ("title", "goal", "source"):
        if not isinstance(lesson[key], str) or not lesson[key].strip():
            raise ValueError(f"{key} doit être un texte non vide")
    for key in ("sections", "examples"):
        entries = lesson[key]
        if not isinstance(entries, list) or not entries or any(
            not isinstance(pair, list) or len(pair) != 2
            or not all(isinstance(text, str) and text.strip() for text in pair)
            for pair in entries
        ):
            raise ValueError(f"{key} doit contenir des paires de textes")
    groups = lesson.get("dialogue_groups", [])
    if not isinstance(groups, list) or any(type(count) is not int or count < 1 for count in groups):
        raise ValueError("dialogue_groups doit contenir le nombre de répliques par passage")
    if groups and sum(groups) != len(lesson["examples"]):
        raise ValueError("les passages doivent couvrir toutes les répliques")
    exercise_numbers = set()
    for exercise in lesson.get("exercises", []):
        if not isinstance(exercise["title"], str) or not exercise["title"].strip():
            raise ValueError("un intitulé est requis pour chaque série d’exercices")
        if type(exercise["first"]) is not int or exercise["first"] < 1 or exercise["language"] not in ("fr", "ru"):
            raise ValueError("numéro initial, français ou russe attendus pour les exercices")
        if not isinstance(exercise["items"], list) or not exercise["items"]:
            raise ValueError("chaque série doit contenir des exercices")
        numbers = set(range(exercise["first"], exercise["first"] + len(exercise["items"])))
        if exercise_numbers & numbers:
            raise ValueError("les numéros d’exercice doivent être uniques dans la leçon")
        exercise_numbers.update(numbers)
        for item in exercise["items"]:
            if not isinstance(item["prompt"], str) or not item["prompt"].strip():
                raise ValueError("consigne d’exercice requise")
            replies = item.get("choices", item.get("answers"))
            if not isinstance(replies, list) or not replies or not all(
                isinstance(reply, str) and reply.strip() for reply in replies
            ):
                raise ValueError("options ou réponses attendues pour chaque exercice")
            if "choices" in item and (not item["correct"] or not all(
                type(index) is int and 0 <= index < len(replies) for index in item["correct"]
            )):
                raise ValueError("indices de réponses attendus pour chaque QCM")
    quiz = lesson["quiz"]
    if not isinstance(quiz, list) or not quiz:
        raise ValueError("au moins une question est requise")
    for question in quiz:
        choices, correct = question["choices"], question["correct"]
        if (
            not all(isinstance(question[key], str) and question[key].strip()
                    for key in ("prompt", "explanation"))
            or not isinstance(choices, list) or len(choices) < 2
            or not all(isinstance(choice, str) and choice.strip() for choice in choices)
            or len(set(choices)) != len(choices)
            or type(correct) is not int or not 0 <= correct < len(choices)
        ):
            raise ValueError("question, choix, indice de réponse et explication requis")
    return dict(lesson, slug=slug, position=position, progress_key=f"livre:{slug}",
                passages=book_dialogues(lesson), exercise_numbers=frozenset(exercise_numbers))


def load_book_lessons(directory):
    lessons = {}
    positions = set()
    for path in sorted(directory.glob("*.json")):
        match = re.fullmatch(r"(\d+)-([a-z0-9]+(?:-[a-z0-9]+)*)", path.stem)
        try:
            if match is None:
                raise ValueError("nom attendu : numéro-identifiant.json")
            position, slug = int(match[1]), match[2]
            if position < 1 or position in positions or slug in lessons:
                raise ValueError("numéro positif et identifiant uniques attendus")
            lesson = json.loads(path.read_text(encoding="utf-8-sig"))
            lessons[slug] = prepare_book_lesson(slug, position, lesson)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path.name} : {error}") from error
        positions.add(position)
    return sorted(lessons.values(), key=lambda lesson: lesson["position"])

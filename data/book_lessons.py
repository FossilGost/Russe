"""Load the ordered book lessons from UTF-8 JSON files."""

import json
import re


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
            for photo in lesson.get("photos", []):
                if (not re.fullmatch(r"[A-Za-z0-9_-]+\.jpg", photo["file"])
                        or not isinstance(photo["pages"], str) or not photo["pages"].strip()):
                    raise ValueError("chaque photo doit indiquer un fichier JPEG et ses pages")
                if not (directory.parent / "book_pages" / photo["file"]).is_file():
                    raise ValueError(f"photo introuvable : {photo['file']}")
            for exercise in lesson.get("exercises", []):
                if not isinstance(exercise["title"], str) or not exercise["title"].strip():
                    raise ValueError("un intitulé est requis pour chaque série d’exercices")
                items = exercise["items"]
                if not isinstance(items, list) or not items or any(
                    not isinstance(pair, list) or len(pair) != 2
                    or not all(isinstance(text, str) and text.strip() for text in pair)
                    for pair in items
                ):
                    raise ValueError("les exercices doivent contenir des paires consigne et corrigé")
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
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path.name} : {error}") from error
        positions.add(position)
        lessons[slug] = dict(lesson, slug=slug, position=position, progress_key=f"livre:{slug}")
    return sorted(lessons.values(), key=lambda lesson: lesson["position"])

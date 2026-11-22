"""Requested pedagogical supplement: calendar names and cardinal numbers."""
DAYS_CATEGORY = 'Les jours de la semaine'
MONTHS_CATEGORY = 'Les mois de l’année'
NUMBERS_CATEGORY = 'Les nombres de 0 à 100'
DAYS = [
    ('понеде́льник', 'lundi'), ('вто́рник', 'mardi'), ('среда́', 'mercredi'),
    ('четве́рг', 'jeudi'), ('пя́тница', 'vendredi'), ('суббо́та', 'samedi'),
    ('воскресе́нье', 'dimanche'),
]
MONTHS = [
    ('янва́рь', 'janvier'), ('февра́ль', 'février'), ('март', 'mars'),
    ('апре́ль', 'avril'), ('май', 'mai'), ('ию́нь', 'juin'), ('ию́ль', 'juillet'),
    ('а́вгуст', 'août'), ('сентя́брь', 'septembre'), ('октя́брь', 'octobre'),
    ('ноя́брь', 'novembre'), ('дека́брь', 'décembre'),
]
SMALL = ['ноль', 'оди́н', 'два', 'три', 'четы́ре', 'пять', 'шесть', 'семь',
         'во́семь', 'де́вять', 'де́сять', 'оди́ннадцать', 'двена́дцать',
         'трина́дцать', 'четы́рнадцать', 'пятна́дцать', 'шестна́дцать',
         'семна́дцать', 'восемна́дцать', 'девятна́дцать']
TENS = {20:'два́дцать', 30:'три́дцать', 40:'со́рок', 50:'пятьдеся́т',
        60:'шестьдеся́т', 70:'се́мьдесят', 80:'во́семьдесят', 90:'девяно́сто'}


def number_ru(number):
    if not 0 <= number <= 100:
        raise ValueError('Only numbers from 0 to 100 are supported')
    if number < 20:
        return SMALL[number]
    if number == 100:
        return 'сто'
    tens, unit = divmod(number, 10)
    return TENS[tens*10] + (' '+SMALL[unit] if unit else '')


def supplement_rows():
    return [(ru,fr,DAYS_CATEGORY,'calendar_numbers') for ru,fr in DAYS] + [
        (ru,fr,MONTHS_CATEGORY,'calendar_numbers') for ru,fr in MONTHS] + [
        (number_ru(value),str(value),NUMBERS_CATEGORY,'calendar_numbers') for value in range(101)]

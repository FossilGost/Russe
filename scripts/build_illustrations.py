"""Build local vocabulary scenes from CC BY 4.0 Twemoji vector artwork.

Run explicitly to refresh assets; the application never downloads illustrations.
"""
import concurrent.futures
import json
from pathlib import Path
import urllib.request
import xml.etree.ElementTree as ET
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from data.calendar_numbers import DAYS, MONTHS, DAYS_CATEGORY, MONTHS_CATEGORY, NUMBERS_CATEGORY
DEST = ROOT / 'static' / 'illustrations'
ICONS = DEST / 'icons'
BASE = 'https://raw.githubusercontent.com/jdecked/twemoji/v16.0.1/'

# Each item corresponds to the stable vocabulary ID, starting at 1.
FIRST = '''🏠|🌉|🌳🌷|🍲|🛏️💭|☂️|🏦|🧃|🐈|🔊|📅|🔥|💧|🪟|👩👶|👨👶|⛲|🥛|👗|📋✅|🍎🍎🍎|🏺|👜|👩|📦|➡️📍|📅⏳|➡️❓|📅❓|💡➡️|🚃|🍌|⏱️➡️|🏭|🧭➡️|🏫|🔤|⬅️🧭|⚛️|🚀🌌|🛁|⚖️|🛒💳|⚖️|➕🟰|🧥|📁|📷|🏙️|✍️📜|💼|👉📦|📍|📍➡️|👉|✋|🌹|👦👦|🛣️|🎭|📅🌱|🚜|🧑🤝🧑|🏅⚽|🚗🚌|🧩|🗺️|🌱|🌍|⛰️|📅➡️|🌅|❓|👖|📖✏️|🛂|💬|📖|↔️|🛏️🪟|💬💬|🏪🥕|🌤️|🛣️|💰|💬✂️|🙋|👉🧑|👨|🧑🧑|👉🧑🧑|👥|🙋📘|🙋👜|🙋🪟|👉📘|👉👜|👉🪟|👨📘|👩📘|👥📘|👥👜|👥🪟|👉👥📘|👉👥👜|👥📚|🚗|📍❓|🎶📋|🎟️|🎤🎸|🎤🎵|🧑🤝🧑|🏪☕|☕|✨🎁|✅⏱️|🌧️|🌬️|🏘️|📅|🌆|🍵|🎵|📱|🇫🇷|💬🌍|🎬|⚽|🏪🍽️|🧑🏠|🧑💼|📖✏️|👂🎵|👁️|❤️|💭⭐|🚶🌳|📱💬|🛠️|🥛|🚶|📅📍|🏠|➕|❓💭|🌟|👍|📅✅|👋|💬❓|👍😊|🧑🛠️❓|👋➡️|🚶🌳💭|❤️☕|🙋☂️|🏘️🌧️|👩👶|🐋|🌟🌟🌟|👧👧|👨|✅'''.split('|')

def assignments():
    result = {i: value for i, value in enumerate(FIRST, 1)}
    extra = {
        165:'🧑',166:'🧑🎁',167:'🪑',168:'📚',169:'🙋📚',170:'👉📚',171:'👥📚',172:'👉👥🪟',173:'👉👥📚',
        202:'👉🙋🏠',203:'👉📷',204:'👨🏠',205:'👩🏙️',206:'👩🏠',207:'✨🧥',208:'👉🏙️',209:'👩🏠',210:'📍🪟',211:'🏦➡️',212:'🙋🛏️',213:'➡️⛲',214:'👩🏠',215:'➡️🌳',216:'🙋🏫',217:'👥🏠',218:'🙋🏠',219:'👨✅❓',220:'👨🎓',221:'👥🏢',222:'👥📍❓',223:'🧑🤝🧑',224:'🙋🎓',
        225:'🙋👦',226:'👉☂️',227:'👨🛂',228:'👩📷',229:'👥☂️',230:'👥🏠🏠',231:'🙋📷',232:'🙋📋',233:'👉⏰❓',234:'👨🚗',235:'👩💡',236:'👥🧩✅',237:'👥❓',238:'👥🏅',239:'🙋📖',
        240:'👉💧',241:'👉🏺',242:'👩➡️',243:'👩',244:'👉👜',245:'👉☂️',246:'👉📷',247:'📜',248:'✍️📜',249:'🧑🤝🧑',250:'👦👦',251:'📖📖',252:'🔁',253:'🏠🏠',254:'📅📅',255:'📜',256:'💡➡️',257:'🏁',258:'📝',
        266:'🚫',267:'🎁🧑',268:'🧑🤝🧑',273:'💬🧑',274:'🚶🏘️',280:'🙋🏠',285:'☕🚫🧊',286:'🎁🧑',287:'🧑🤝🧑',295:'💬🧑',296:'🚶🏘️'}
    result.update(extra)
    result.update({464:'🎄',468:'🎁',469:'🎁🎁🎁',471:'🧑🎄',472:'❄️',473:'❄️❄️❄️',
                   474:'⛄',475:'🛷',476:'🎅',477:'👧❄️',478:'💃🎵',479:'👫🎄👫'})
    questions = '🧑❓|💰❓|📱❓|🧥❓|🚌❓|📖❓|📖👁️|🌷❓|⚽❓|🎬❓|💬❓|🐈❓'.split('|')
    forms = [person+action for action in ['🍲','🚶','🛠️','🎁']
             for person in ['🙋','👉','👨','👥','👉👥','👥']]
    result.update(enumerate(questions + ['🍲','🙋🎁'] + forms[:18] + forms[19:], 415))
    for start, person in [(174,'🙋'),(178,'👉'),(182,'👥'),(186,'👉👥'),(190,'👨'),(194,'👩'),(198,'👥')]:
        for offset, obj in enumerate(['🪑','👜','🪟','📚']):
            result[start+offset] = person+obj
    return result

def emoji_parts(value):
    # All scenes use individual emoji; no ZWJ or skin tone sequences.
    parts = []
    for char in value:
        if ord(char) == 0xfe0f:
            continue
        if 0x1f1e6 <= ord(char) <= 0x1f1ff and parts and len(parts[-1]) == 1 and 0x1f1e6 <= ord(parts[-1]) <= 0x1f1ff:
            parts[-1] += char
        else:
            parts.append(char)
    return parts

def code(emoji):
    return '-'.join(f'{ord(char):x}' for char in emoji)

def download(emoji):
    path = ICONS / (code(emoji)+'.svg')
    if not path.exists():
        payload = urllib.request.urlopen(BASE+'assets/svg/'+path.name, timeout=30).read()
        ET.fromstring(payload)
        path.write_bytes(payload)
    return emoji, path

def frame(content):
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 160"><rect width="320" height="160" rx="18" fill="#f2f7fc"/><ellipse cx="160" cy="137" rx="125" ry="7" fill="#dce8f2"/>'+content+'</svg>'

# Pedagogical spatial diagrams: dot = object/person, outline = house/table.
SPATIAL = {
    259:('house','inside',False),260:('table','above',False),261:('house','near',False),262:('house','near',True),263:('house','out',True),264:('house','away',True),265:('house','near',True),269:('table','under',False),270:('table','high',False),271:('house','front',False),272:('house','behind',False),
    275:('house','inside',False),276:('house','inside',True),277:('table','above',False),278:('table','above',True),279:('house','near',False),281:('house','near',True),282:('house','out',True),283:('house','away',True),284:('house','near',True),288:('table','out',True),289:('table','under',False),290:('table','under',True),291:('table','high',False),292:('house','front',False),293:('house','behind',False),294:('house','behind',True)}

SPATIAL.update({
    452: ('box','inside',False), 453: ('box','above',False),
    454: ('box','under',False), 455: ('box','high',False),
    456: ('box','near',False), 457: ('box','between',False),
    458: ('box','front',False), 459: ('box','behind',False),
    460: ('box','left',False), 461: ('box','right',False),
    462: ('bridge','under',True), 463: ('bridge','high',True),
})


def place_picture(obj, relation):
    def ball(x, y):
        return f'<circle cx="{x}" cy="{y}" r="15" fill="#ed8759" stroke="#fff" stroke-width="2"/>'

    if obj == 'bridge':
        y = 110 if relation == 'under' else 30
        bridge = '<path d="M32 58H288V133H243V126C243 60 77 60 77 126V133H32Z" fill="#9abdd5" stroke="#51758e" stroke-width="4"/>'
        return frame(bridge + f'<path d="M100 {y}h120m-10 -9 10 9 -10 9" fill="none" stroke="#28614c" stroke-width="4"/>' + ball(155,y))

    def box(x):
        return f'<g transform="translate({x} 0)" stroke="#51758e" stroke-width="3"><rect y="65" width="94" height="58" rx="4" fill="#c8ddeb"/><path d="M0 65l15 -13h64l15 13Z" fill="#e1edf6"/></g>'

    if relation == 'between':
        return frame(box(24) + ball(160,109) + box(202))
    if relation == 'inside':
        return frame(box(113) + '<path d="M115 65l14 -12h62l14 12Z" fill="#51758e"/>' + ball(160,68) +
                     '<path d="M115 70h90v50h-90Z" fill="#c8ddeb" fill-opacity=".52"/>')
    if relation == 'under':
        return frame('<g transform="translate(0 -35)">' + box(113) + '</g>' + ball(160,111))
    if relation == 'behind':
        return frame(ball(204,73) + box(113))
    x, y = {'above':(160,37), 'high':(160,19), 'near':(227,108),
            'front':(160,122), 'left':(62,108), 'right':(258,108)}[relation]
    return frame(box(113) + ball(x,y))


def spatial(obj, relation, motion):
    if obj in ('box', 'bridge'):
        return place_picture(obj, relation)
    shape = '<path d="M110 80 L170 32 L230 80 V137 H110 Z" fill="#c8ddeb" stroke="#51758e" stroke-width="4"/>' if obj=='house' else '<path d="M95 90 H245 M115 90 V140 M225 90 V140" fill="none" stroke="#51758e" stroke-width="10" stroke-linecap="round"/>'
    x,y = {'inside':(170,110),'above':(170,68),'under':(170,120),'high':(170,30),'near':(70,119),'front':(170,137),'behind':(210,56),'out':(277,110),'away':(280,120)}[relation]
    dot = f'<circle cx="{x}" cy="{y}" r="14" fill="#ed8759" stroke="#fff" stroke-width="3"/>'
    if relation=='behind':
        shape = dot+shape
        dot = ''
    arrow = ''
    if motion:
        start = (170,110) if relation in ('out','away') else (30,50)
        arrow = f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10Z" fill="#28614c"/></marker></defs><path d="M{start[0]} {start[1]} L{x} {y}" stroke="#28614c" stroke-width="4" fill="none" marker-end="url(#a)"/>'
    return frame(shape+arrow+dot)


def calendar_number_picture(word):
    if word['category'] == NUMBERS_CATEGORY:
        number = int(word['fr'])
        tens, units = divmod(number,10)
        picture = f'<text x="85" y="103" text-anchor="middle" font-family="Arial,sans-serif" font-weight="700" font-size="72" fill="#245ba1">{number}</text>'
        for index in range(tens):
            picture += f'<rect x="{169+(index%5)*23}" y="{24+(index//5)*44}" width="15" height="34" rx="4" fill="#5684c6"/>'
        for index in range(units):
            picture += f'<circle cx="{175+(index%5)*23}" cy="{119+(index//5)*17}" r="5" fill="#ed8759"/>'
        return frame(picture),f'{number} · {tens} dizaine(s) et {units} unité(s)'
    names = DAYS if word['category'] == DAYS_CATEGORY else MONTHS
    position = next(index+1 for index,(_,fr) in enumerate(names) if fr == word['fr'])
    count = len(names)
    picture = '<rect x="42" y="18" width="236" height="122" rx="12" fill="#fff" stroke="#bdcfe1" stroke-width="2"/><path d="M54 18H266Q278 18 278 30V45H42V30Q42 18 54 18" fill="#5684c6"/>'
    cols = 7 if count==7 else 4
    rows = 1 if count==7 else 3
    width = 210/cols
    height = 77/rows
    for index in range(count):
        x,y = 55+(index%cols)*width,53+(index//cols)*height
        active = index+1==position
        fill,text_fill = ('#ed8759','#fff') if active else ('#edf3fa','#334e68')
        picture += f'<rect x="{x:.1f}" y="{y:.1f}" width="{width-4:.1f}" height="{height-4:.1f}" rx="5" fill="{fill}"/>'
        picture += f'<text x="{x+(width-4)/2:.1f}" y="{y+(height-4)/2+5:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="16" font-weight="700" fill="{text_fill}">{index+1}</text>'
    return frame(picture),f'{word["fr"].capitalize()} · {"jour" if count==7 else "mois"} {position} / {count}'

def holiday_pictures():
    def ornament(x, y, color):
        return (f'<path d="M{x} 12V{y}" stroke="#b88c35" stroke-width="3"/>'
                f'<rect x="{x-9}" y="{y-35}" width="18" height="14" rx="3" fill="#dcae4b"/>'
                f'<circle cx="{x}" cy="{y}" r="29" fill="{color}"/>'
                f'<circle cx="{x-10}" cy="{y-11}" r="6" fill="white" opacity=".7"/>')

    lights = '<path d="M32 36Q160 135 288 36" stroke="#28614c" stroke-width="5" fill="none"/>'
    for x, y, color in [(52,51,'#df4756'),(106,77,'#f5b530'),(160,86,'#3987c8'),
                        (214,77,'#25a37f'),(268,51,'#df4756')]:
        lights += f'<ellipse cx="{x}" cy="{y+12}" rx="10" ry="15" fill="{color}"/>'
    sack = ('<path fill="#c43b45" d="M139 46L125 18Q155 31 191 14L179 46C242 105 212 138 161 136S76 110 139 46Z"/>'
            '<path d="M136 45H181L202 60M176 45L186 73" fill="none" stroke="#f6bd49" stroke-width="7" stroke-linecap="round"/>'
            '<path d="M138 67Q106 110 140 119" fill="none" stroke="#ef7077" stroke-width="9" stroke-linecap="round"/>')
    return {465:lights, 466:ornament(160,85,'#d7364a'),
            467:ornament(94,71,'#3189ba')+ornament(160,99,'#d7364a')+ornament(226,71,'#f5b530'), 470:sack}


def main():
    ICONS.mkdir(parents=True, exist_ok=True)
    scenes = assignments()
    words = json.loads((ROOT/'data/vocabulary.json').read_text(encoding='utf-8'))['words']
    supplements = {word['id'] for word in words if word['category'] in (DAYS_CATEGORY,MONTHS_CATEGORY,NUMBERS_CATEGORY)}
    holiday = holiday_pictures()
    assert set(scenes) | set(SPATIAL) | supplements | set(holiday) == {w['id'] for w in words}
    emojis = {emoji for value in scenes.values() for emoji in emoji_parts(value)}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        icons = dict(executor.map(download, sorted(emojis)))
    manifest = {}
    for word in words:
        word_id = word['id']
        if word_id in holiday:
            content, caption = frame(holiday[word_id]), 'Repère visuel : '+word['fr']
        elif word_id in supplements:
            content,caption = calendar_number_picture(word)
        elif word_id in SPATIAL:
            content = spatial(*SPATIAL[word_id])
            caption = 'Schéma : '+word['fr']+' · point orange = personne ou objet'
        else:
            parts = emoji_parts(scenes[word_id])
            size = min(100, 250/len(parts))
            content = ''
            for index, emoji in enumerate(parts):
                element = ET.fromstring(icons[emoji].read_text(encoding='utf-8'))
                element.set('x', str(160-len(parts)*size/2+index*size))
                element.set('y', str(80-size/2))
                element.set('width', str(size))
                element.set('height', str(size))
                content += ET.tostring(element, encoding='unicode')
            content = frame(content)
            caption = 'Repère visuel : '+word['fr']
        picture_path = DEST/f'{word_id}.svg'
        if not picture_path.exists() or picture_path.read_text(encoding='utf-8') != content:
            picture_path.write_text(content, encoding='utf-8')
        manifest[str(word_id)] = {'caption':caption}
    (ROOT/'data/illustrations.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    if not (DEST/'LICENSE-GRAPHICS.txt').exists():
        license_text = urllib.request.urlopen(BASE+'LICENSE-GRAPHICS', timeout=30).read()
        (DEST/'LICENSE-GRAPHICS.txt').write_bytes(license_text)
    (DEST/'CREDITS.md').write_text('Illustrations: Twemoji, Twitter, Inc. and other contributors.\nSource: https://github.com/jdecked/twemoji/tree/v16.0.1/assets/svg\nLicense: CC BY 4.0 https://creativecommons.org/licenses/by/4.0/\nModifications: grouped and resized into vocabulary scenes on a background.\nSpatial, number and calendar diagrams: original Slovo pedagogical illustrations.\n',encoding='utf-8')
    print(f'{len(manifest)} illustrated entries; {len(icons)} local source icons.')

if __name__ == '__main__':
    main()

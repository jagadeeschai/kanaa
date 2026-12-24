"""A song's pictures, planned on this Mac: how many, where each begins, and what each one shows in plain English.

With a text model in AI settings the lyric director (lyric_director_service.py) can read the lyrics and write the scenes.
Without one, or when the person would rather not send their lyrics anywhere, this does it: the lyrics are searched for
things a picture can show (the moon, rain, a peacock, a temple), in Tamil and English, and those are woven into a set of
shots that fit the feel and the people. Nothing is sent anywhere, and lyric words never reach an image prompt.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Literal

Feel = Literal['romantic', 'energetic', 'calm']
Who = Literal['man', 'woman', 'couple', 'group', 'nobody']
Where = Literal['song', 'village', 'sea', 'hills', 'garden', 'temple', 'town', 'stage']
SECONDS_A_PICTURE, FEWEST, MOST = 27, 3, 8

# What a word shows. kind: 'time' and 'place' set the whole video's; 'thing' belongs to the scene that sings it. A stem of
# three letters or fewer must be the whole word or start it with an ending; longer ones may sit inside a compound word.
PICTURES: list[tuple[str, str, str]] = [
    ('time', 'நிலவ நிலா வெண்ணில சந்திர தண்மதி வெண்மதி திங்கள் moon moonlight', 'a full silver moon in a clear night sky'),
    ('time', 'சூரிய ஞாயிறு கதிரவ உதய sunrise sun dawn', 'a golden sunrise low on the horizon'),
    ('time', 'விடிய விடியல் காலையில் காலைப் morning', 'soft early morning light with thin mist'),
    ('time', 'அந்தி மாலைப்பொழுது மாலையில் பொன்மாலை sunset evening dusk', 'a warm amber sunset'),
    ('time', 'இரவு இரவில் நள்ளிரவு night midnight', 'a deep blue night lit by small lamps'),
    ('time', 'மழை தூறல் சாரல் rain monsoon', 'soft monsoon rain with wet, shining ground'),
    ('place', 'கடல் அலைகள் அலைகட கரையோர sea ocean beach shore waves', 'a quiet sandy seashore with gentle waves and palm trees'),
    ('place', 'ஆறு ஆற்றங்கரை நதி ஓடம் படகு river boat', 'a calm river with a wooden country boat and coconut palms'),
    ('place', 'மலைச மலைமேல் மலையில் குன்றி சிகர mountain hill hills', 'green misty hills with a winding path'),
    ('place', 'சோலை பூங்கா தோட்ட பூஞ்சோலை garden', 'a lush flowering grove'),
    ('place', 'காடு காட்டில் காட்டினில் வனத்தி forest jungle', 'a quiet green forest with shafts of light'),
    ('place', 'வயல் கழனி உழவ நெல்ம விவசாய field fields farm farmer', 'wide green paddy fields with a narrow footpath'),
    ('place', 'கோயில் கோவில் இறைவ தெய்வ temple god', 'the stone courtyard of an old South Indian temple with a tall gopuram'),
    ('place', 'வீதி தெருவ நகரம் நகரில் ஊருகெட்ட street city town', 'a lively old town street with colourful houses'),
    ('place', 'கிராம ஊரில் village', 'a quiet village with tiled roofs and neem trees'),
    ('place', 'மரத்தின் ஆலமர மரத்தடி நிழலில் banyan tree shade', 'a great old banyan tree with hanging roots beside a village lane'),
    ('place', 'பள்ளி நூலக புத்தக school books library', 'an old library with sunlit wooden shelves'),
    ('thing', 'மயில் மயிலே peacock', 'a peacock with its tail open nearby'),
    ('thing', 'குயில் கிளி பறவை பறந்த bird birds', 'small birds taking flight'),
    ('thing', 'அன்ன அன்னம் swan swans', 'white swans on still water'),
    ('thing', 'வண்டு வண்டின் தேனீ bee bees honey', 'bees around bright blossoms'),
    ('thing', 'மான் புள்ளிமான் deer', 'a spotted deer looking on from the trees'),
    ('thing', 'பூக்க பூவே பூவை மலர் மலர்க பூஞ்சோலை கமல தாமரை முல்லை மல்லிகை ரோஜா flower flowers rose jasmine lotus blossom', 'fresh flowers in full bloom close to the camera'),
    ('thing', 'தென்றல் காற்று காற்றில் wind breeze', 'a gentle breeze moving hair and cloth'),
    ('thing', 'விளக்கு தீபம் சுடர் lamp lamps candle light', 'a row of small brass oil lamps'),
    ('thing', 'விண்மீன் நட்சத்திர stars star', 'a sky full of stars'),
    ('thing', 'மேகம் மேகங்கள் முகில் cloud clouds', 'soft drifting clouds'),
    ('thing', 'பனிம பனித்து பனியில் dew mist fog', 'dew drops and thin mist'),
    ('thing', 'ஊஞ்சல் swing', 'a wooden swing hung with flowers'),
    ('thing', 'வீணை புல்லாங்குழல் குழலோ யாழ் இசைவள flute veena music', 'a traditional musical instrument resting close by'),
    ('thing', 'தென்னை இளநீர் coconut palm palms', 'tall coconut palms'),
    ('thing', 'புடவை சேலை saree sari', 'the soft folds of a cotton saree in the light'),
    ('thing', 'வளையல் கொலுசு bangles anklet', 'glass bangles and silver anklets catching the light'),
    ('thing', 'கண்ணீர் அழுத அழுகி துன்ப tears cry sorrow', 'a quiet, thoughtful moment by a window'),
    ('thing', 'தாய் அன்னைய அம்மா mother', 'an elderly mother smiling at a doorway'),
    ('thing', 'குழந்தை மழலை children child', 'the distant silhouettes of a family walking together'),
    ('thing', 'பாதை பயண பயணம் road journey path', 'a long path leading into the distance'),
    ('thing', 'வானவில் rainbow', 'a faint rainbow'),
]
SPOKEN = {'ta': 'Tamil', 'te': 'Telugu', 'ml': 'Malayali', 'kn': 'Kannada', 'hi': 'North Indian', 'en': ''}
PLACES = {'romantic': 'a quiet riverside village with coconut palms and old stone steps', 'energetic': 'a colourful festival street strung with lights and flower garlands',
          'calm': 'an old temple tank with stone steps and still water, green hills far behind'}
TIMES = {'romantic': 'golden hour turning to blue dusk, with small warm lamps', 'energetic': 'late golden afternoon with strong warm sunlight', 'calm': 'soft early morning light with thin mist'}
# Where the person says it happens; 'song' leaves it to the words.
WHERE = {'village': 'a quiet village with tiled roofs, neem trees and paddy fields', 'sea': 'a quiet sandy seashore with gentle waves and palm trees', 'hills': 'green misty hills with a winding path',
         'garden': 'a lush flowering grove', 'temple': 'the stone courtyard of an old South Indian temple with a tall gopuram', 'town': 'a lively old town street with colourful houses',
         'stage': 'a grand outdoor music stage with warm lights and flower garlands'}
MOODS = {'romantic': 'tender and romantic, unhurried', 'energetic': 'joyful and full of energy, like a big music video', 'calm': 'calm, peaceful and devotional in spirit'}
COLOURS = {'romantic': 'deep blue shadows, warm amber light, soft rose accents', 'energetic': 'bold marigold, magenta and teal, rich contrast', 'calm': 'soft greens, ivory and pale gold'}

# Shots in order, one line each, so no two pictures in a video are the same size or angle. {they} is the cast in a few words.
SHOTS: dict[str, tuple[str, ...]] = {
    'couple': ('a wide establishing view: {they} small in the scene, walking towards each other', '{they} meeting with shy smiles, seen from the waist up through leaves in the foreground',
               'the woman looking back over her shoulder, the man softly out of focus behind her', '{they} sitting side by side talking, seen from a low angle with a deep background',
               'the man singing with his eyes on the woman, close and warm, she listens with a smile', '{they} walking away along a path, seen from behind in a wide view',
               '{they} laughing together in the middle of the scene, cloth and hair moving', 'a calm closing view: {they} standing close, looking out at the wide scenery'),
    'man': ('a wide establishing view: {they} small in the scene, walking slowly', '{they} in the middle of the song, seen from the waist up with leaves in the near foreground', '{they} looking into the distance, a close portrait in soft side light',
            '{they} sitting and thinking, seen from a low angle with a deep background', '{they} walking towards the camera singing, arms open', '{they} seen from behind, looking out at the wide scenery',
            '{they} smiling to himself, a close view with bright points of light behind', 'a calm closing view: {they} standing still in the middle of the wide scene'),
    'woman': ('a wide establishing view: {they} small in the scene, walking slowly', '{they} in the middle of the song, seen from the waist up with leaves in the near foreground', '{they} looking into the distance, a close portrait in soft side light',
              '{they} sitting and thinking, seen from a low angle with a deep background', '{they} turning with a smile, her saree moving', '{they} seen from behind, looking out at the wide scenery',
              '{they} laughing softly, a close view with bright points of light behind', 'a calm closing view: {they} standing still in the middle of the wide scene'),
    'group': ('a wide establishing view: {they} arriving together', '{they} singing side by side, seen from the waist up', 'the lead singer of the group close to the camera, the others softly behind', '{they} dancing in formation, seen from a low angle',
              '{they} walking towards the camera in a line', 'two of the group sharing a laugh, a warm close view', '{they} mid-movement with arms raised, bright light behind', 'a closing view: {they} standing together, looking out at the wide scenery'),
    'nobody': ('a wide establishing view of the place', 'a close detail in the foreground with the place soft behind it', 'a low view along the ground leading far into the scene', 'light falling through leaves onto the place',
               'the place seen from above, wide and open', 'a still life of small everyday things left in the scene', 'a doorway or arch framing the view beyond', 'a calm closing view as the light changes'),
}
CAST = {
    'couple': ('the couple', 'The same two {people}adults in their late twenties in every scene: a man with short wavy black hair, a trimmed beard, a cream cotton shirt and a white veshti; a woman with a long braid with jasmine flowers, a small bindi, and a lavender silk saree with a gold border.'),
    'man': ('the singer', 'The same {people}man in his late twenties in every scene: short wavy black hair, a trimmed beard, warm brown skin, a cream cotton shirt with rolled sleeves and a white veshti.'),
    'woman': ('the singer', 'The same {people}woman in her late twenties in every scene: a long black braid with jasmine flowers, a small bindi, warm brown skin, a lavender silk saree with a gold border.'),
    'group': ('the group', 'The same five {people}adults in their twenties in every scene, a music group: three men and two women in matching black and gold festive clothes, each with their own clear hairstyle.'),
    'nobody': ('', 'No people at all in any scene: only the place, nature, light and small objects.'),
}


def _stem(stem: str) -> str:
    """A stem as a pattern. One that ends in a bare consonant takes its endings on that letter: கடல், கடலில், கடலே, but
    மான் is not மானம்."""
    if stem.isascii():
        return rf'^{stem}$'
    ending = f'{stem[:-1]}[\u0bbe-\u0bcd]' if stem.endswith('\u0bcd') else stem
    return ending if len(stem) >= 5 else f'^{ending}'


SHOWN = [(kind, re.compile('|'.join(_stem(stem) for stem in stems.split())), picture) for kind, stems, picture in PICTURES]


def shown_by(text: str) -> list[tuple[str, str]]:
    """What a text's words can show: [(kind, picture)], in the order of the list, each once for every time it is sung."""
    words = re.findall(r"[\w\u0b80-\u0bff']+", text.casefold())
    return [(kind, picture) for kind, pattern, picture in SHOWN for word in words if pattern.search(word)]


def language_of(text: str) -> str:
    """The language of most of its letters."""
    scripts = {'ta': (0x0b80, 0x0bff), 'te': (0x0c00, 0x0c7f), 'kn': (0x0c80, 0x0cff), 'ml': (0x0d00, 0x0d7f), 'hi': (0x0900, 0x097f), 'en': (0x41, 0x7a)}
    return max(scripts, key=lambda each: sum(scripts[each][0] <= ord(letter) <= scripts[each][1] for letter in text))


def people(who: Who, language: str) -> str:
    return CAST[who][1].format(people=f'{SPOKEN[language]} ' if SPOKEN.get(language) else '')


def how_many(seconds: float, lines: int) -> int:
    return max(1, min(lines, MOST, max(FEWEST, round(seconds / SECONDS_A_PICTURE))))


def split(cues: list[dict[str, Any]], count: int, seconds: float) -> list[tuple[int, int]]:
    """The lines of each picture, [first, end): near even in time, changed where the singer rests longest."""
    count = max(1, min(count, len(cues)))
    cuts, first = [0], 0
    for n in range(1, count):
        want, reach = seconds * n / count, seconds / count * 0.45
        choices = range(first + 1, len(cues) - (count - n) + 1)

        def worth(k: int) -> float:
            rest = min(6.0, max(0.0, cues[k]['start'] - cues[k - 1]['end']))
            return rest * 0.6 - abs(cues[k]['start'] - want) / reach * 2
        first = max(choices, key=worth)
        cuts.append(first)
    return list(zip(cuts, [*cuts[1:], len(cues)]))


def write(cues: list[dict[str, Any]], seconds: float, feel: Feel, who: Who, wishes: str, language: str, where: Where = 'song', count: int | None = None) -> dict[str, Any]:
    """{'bible', 'scenes': [{'first', 'end', 'visual'}]}, as the lyric director gives them."""
    sung = Counter(shown_by(' '.join(cue['text'] for cue in cues)))

    def most(kind: str, otherwise: str) -> str:
        return next((picture for (what, picture), _ in sung.most_common() if what == kind), otherwise)
    place, when = WHERE.get(where) or most('place', PLACES[feel]), most('time', TIMES[feel])
    called = CAST[who][0]
    wishes = wishes.strip().rstrip('.')
    bible = ' '.join(part for part in (
        f'{wishes}.' if wishes else '', people(who, language),
        '' if wishes else f'Place: {place}, the same in every scene, seen from different sides.', '' if wishes else f'Light: {when}.',
        f'Mood: {MOODS[feel]}.', f'Colours: {COLOURS[feel]}.', 'Real, natural faces and hands, modest clothes, a near foreground and a far background in every picture.') if part)
    pieces = split(cues, count or how_many(seconds, len(cues)), seconds)
    shots, scenes, used = SHOTS[who], [], set()
    for n, (first, end) in enumerate(pieces):
        # The opening opens and the ending closes, whatever the number of pictures.
        shot = shots[-1] if n and n == len(pieces) - 1 else shots[n % (len(shots) - 1)]
        things = [picture for (kind, picture), _ in Counter(shown_by(' '.join(cue['text'] for cue in cues[first:end]))).most_common() if kind == 'thing']  # Another place or hour would break the one the video keeps.
        fresh = next((picture for picture in things if picture not in used), None)
        used.add(fresh)
        scenes.append({'first': first, 'end': end, 'visual': shot.format(they=called) + (f', with {fresh}' if fresh else '')})
    return {'bible': bible, 'scenes': scenes}

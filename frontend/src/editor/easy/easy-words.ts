/**
 * The simple editor's words in everyday Tamil. They are kept apart from the main table because the same English label
 * can need another word here (Words are lyrics here, the transcript there).
 */
import { LANGUAGE, t } from '../../i18n';

const TAMIL: Record<string, string> = {
  'My videos': 'என் வீடியோக்கள்', 'More tools': 'கூடுதல் வசதிகள்', Finish: 'முடி', Undo: 'திரும்பப் பெறு', Redo: 'மீண்டும் செய்',
  Pictures: 'படங்கள்', Words: 'வரிகள்', Song: 'பாட்டு', Style: 'ஸ்டைல்', 'Ask Kanaa': 'கேளுங்கள்',
  Picture: 'படம்', Video: 'வீடியோ', Lyric: 'பாடல் வரி', Title: 'தலைப்பு', Caption: 'வசனம்', Graphic: 'வரைகலை', Sound: 'ஒலி', 'Hidden area': 'மறைத்த இடம்', Settings: 'அமைப்புகள்',
  'Make another': 'இன்னொன்று', Remove: 'நீக்கு', Close: 'மூடு', Play: 'இயக்கு', Pause: 'நிறுத்து',
  'Shape of the video': 'வீடியோவின் வடிவம்', 'Full screen preview': 'முழுத்திரை', 'Add to your video': 'வீடியோவில் சேர்க்க',
  'Your video, scene by scene': 'உங்கள் வீடியோ, காட்சி காட்சியாக', 'Move through the video': 'வீடியோவில் நகர',
  'Picture {n}, {seconds} seconds': 'படம் {n}, {seconds} நொடி', '{n} s': '{n} நொடி', '{count} more here': 'இங்கே இன்னும் {count}',
  'Removing this would push the later pictures out of time with the song.': 'இதை நீக்கினால் அடுத்த படங்கள் பாட்டோடு பொருந்தாமல் போகும்.',
  'All lyrics': 'எல்லா வரிகளும்', 'Only this one': 'இது மட்டும்', Change: 'மாற்ற', 'How they appear': 'வரிகள் தோன்றும் விதம்', 'How it appears': 'தோன்றும் விதம்', 'Its own way': 'தனி விதம்',
  Softly: 'மெதுவாக', 'Rise up': 'மேலெழும்', 'Word by word': 'சொல் சொல்லாக', 'Out of the mist': 'பனியிலிருந்து', 'From far away': 'தொலைவிலிருந்து', 'At once': 'உடனே',
  Letters: 'எழுத்து', Plain: 'எளிமை', Gold: 'பொன்', 'Dark card': 'கருப்பு அட்டை', 'White card': 'வெள்ளை அட்டை', Rose: 'ரோஜா', Outline: 'கோடு',
  'Where on the picture': 'படத்தில் எங்கே', Top: 'மேலே', Middle: 'நடுவில்', Bottom: 'கீழே', 'Light up as sung': 'பாடும்போது ஒளிரட்டும்', 'Behind the person': 'நபருக்குப் பின்னால்', 'Only this lyric': 'இந்த வரி மட்டும்',
  'Change picture': 'படத்தை மாற்று', 'From this Mac': 'இந்த Mac-இலிருந்து', 'Your other pictures': 'உங்கள் மற்ற படங்கள்', 'All pictures': 'எல்லாப் படங்களும்', 'How it moves': 'எப்படி நகர வேண்டும்',
  Still: 'அசையாமல்', 'Move closer': 'அருகே செல்', 'Move back': 'பின்னே செல்', 'Drift past': 'பக்கமாக நகர்', 'Move around': 'சுற்றி வா', 'Lift up': 'மேலே எழு',
  'How it arrives': 'எப்படி வர வேண்டும்', 'How they arrive': 'எப்படி வர வேண்டும்', Straight: 'நேராக', Melt: 'கரைந்து', 'Soft blur': 'மங்கலாக', 'Through black': 'இருள் வழியே', 'Sweep of light': 'ஒளிக்கீற்று',
  Colour: 'நிறம்', 'As it is': 'உள்ளபடி', Warm: 'இதமான', Cool: 'குளிர்ந்த', Bright: 'பளிச்', 'Like film': 'திரைப்படம் போல', 'Black and white': 'கருப்பு வெள்ளை',
  'How long it stays': 'எவ்வளவு நேரம்', 'The picture beside it takes up the difference, so the song stays in time.': 'பாட்டோடு பொருந்த, பக்கத்துப் படம் மீதி நேரத்தை ஈடுசெய்யும்.',
  'Picture changed.': 'படம் மாறியது.', 'Picture changed. Its camera move is being made.': 'படம் மாறியது. அதன் கேமரா நகர்வு உருவாகிறது.', 'Making the camera move… {percent}%': 'கேமரா நகர்வு உருவாகிறது… {percent}%',
  'Only this picture changed.': 'இந்தப் படம் மட்டும் மாறியது.', 'All {count} pictures changed.': 'எல்லா {count} படங்களும் மாறின.',
  'More choices': 'மேலும் தேர்வுகள்', 'Simple choices': 'எளிய தேர்வுகள்',
  'All {count} lyrics changed.': 'எல்லா {count} வரிகளும் மாறின.', 'Only this lyric changed.': 'இந்த வரி மட்டும் மாறியது.', 'Changed.': 'மாற்றப்பட்டது.',
  'Finding the person. This can take a minute.': 'நபரைக் கண்டறிகிறது. ஒரு நிமிடம் ஆகலாம்.', 'There is no room to do that here.': 'இங்கே அதைச் செய்ய இடமில்லை.',
  'All tools are on. To come back: Settings, then Easy.': 'எல்லா வசதிகளும் தெரிகின்றன. திரும்ப வர: அமைப்புகள், பிறகு எளிது.',
};

export function ez(label: string, values: Record<string, string | number> = {}): string {
  const text = LANGUAGE === 'ta' ? TAMIL[label] : label;
  return text === undefined ? t(label, values) : text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name]) : whole));
}

/** Said instead of removing a picture that nothing beside it can make up for. */
export const KEEPS_TIME = ez('Removing this would push the later pictures out of time with the song.');

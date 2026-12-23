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
  'All tools are on. To come back: Settings, then Easy.': 'எல்லா வசதிகளும் தெரிகின்றன. திரும்ப வர: அமைப்புகள், பிறகு எளிது.',
};

export function ez(label: string, values: Record<string, string | number> = {}): string {
  const text = LANGUAGE === 'ta' ? TAMIL[label] : label;
  return text === undefined ? t(label, values) : text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name]) : whole));
}

/** Said instead of removing a picture that nothing beside it can make up for. */
export const KEEPS_TIME = ez('Removing this would push the later pictures out of time with the song.');

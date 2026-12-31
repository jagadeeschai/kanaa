import type { TextItem } from './model.ts';

/** Everything about a title's look, without its timing. A template is one, with sample words to replace. */
export type TitleLook = Omit<TextItem, 'id' | 'start' | 'length' | 'transform'>;
/** What else a template brings: an effect laid over the video for the title's length (effect_service.py ids), or the
 * picture behind softening while the title sharpens (a full-frame blur box fading in). */
export type TemplateExtra = { effect?: string; effects?: string[]; transition?: boolean; defocus?: boolean };
/** A saved title's own movement: where it sits, its keyframed moves (in the title's own seconds, so they work at any
 * point of any video) and how long it shows. Built-in templates have none and use the defaults. */
export type TitleMotion = { transform: TextItem['transform']; length: number };
export type Template = { id: string; label: string; look: TitleLook; extra?: TemplateExtra; motion?: TitleMotion };

import { CINEMATIC_TEMPLATES } from './cinematicTemplates.ts';
export { cinematicJoinFor, cinematicJoinTime, addTemplateEffects } from './cinematicTemplates.ts';

const fade = (duration: number) => ({ preset: 'fade' as const, duration });

/** English fonts are this Mac's own; Tamil ones are bundled with Kanaa (`file`), so the editor can show them too. */
export type FontChoice = { family: string; label: string; file?: string };
export const ENGLISH_FONTS: FontChoice[] = [
  { family: 'Noto Sans', label: 'Standard' }, { family: 'Inter', label: 'Modern (Inter)', file: 'Inter-Bold.ttf' }, { family: 'Futura', label: 'Futura' }, { family: 'Gill Sans', label: 'Gill Sans' }, { family: 'Optima', label: 'Optima' },
  { family: 'DIN Condensed', label: 'DIN Condensed' }, { family: 'Impact', label: 'Impact' }, { family: 'Didot', label: 'Didot' }, { family: 'Bodoni 72', label: 'Bodoni' },
  { family: 'Baskerville', label: 'Baskerville' }, { family: 'Georgia', label: 'Georgia' }, { family: 'Rockwell', label: 'Rockwell' }, { family: 'American Typewriter', label: 'Typewriter' },
  { family: 'Copperplate', label: 'Copperplate' }, { family: 'Snell Roundhand', label: 'Script' }, { family: 'SignPainter', label: 'Sign painter' },
  { family: 'Marker Felt', label: 'Marker' }, { family: 'Noteworthy', label: 'Noteworthy' }, { family: 'Chalkduster', label: 'Chalk' },
];
export const TAMIL_FONTS: FontChoice[] = [
  { family: 'Noto Sans Tamil', label: 'Standard', file: 'NotoSansTamil-Bold.ttf' }, { family: 'Hind Madurai', label: 'Hind Madurai', file: 'HindMadurai-Bold.ttf' },
  { family: 'Catamaran', label: 'Catamaran', file: 'Catamaran-Bold.ttf' }, { family: 'Baloo Thambi 2', label: 'Baloo Thambi', file: 'BalooThambi2-Bold.ttf' },
  { family: 'Arima', label: 'Arima', file: 'Arima-Bold.ttf' }, { family: 'Pavanam', label: 'Pavanam', file: 'Pavanam-Regular.ttf' }, { family: 'Kavivanar', label: 'Kavivanar', file: 'Kavivanar-Regular.ttf' },
];

/** Designed to read well in Tamil and English, on phones. Sizes are at a 720-wide frame and grow with the video. */
export const TEMPLATES: Template[] = [
  ...CINEMATIC_TEMPLATES,
  // Made of something (title_magic.py): big, few words, in heavy letters.
  { id: 'liquid-gold', label: 'Liquid gold', look: { font: 'Copperplate', tamil_font: 'Baloo Thambi 2', text: 'பாடல் பெயர்', style: 'shadow', position: 'center', color: '#ffffff', size: 84, enter: { preset: 'molten-gold', duration: 2.4 }, exit: fade(0.6) } },
  { id: 'lightning', label: 'Lightning', look: { font: 'Impact', tamil_font: 'Baloo Thambi 2', text: 'மாஸ்', style: 'shadow', position: 'center', color: '#ffffff', size: 96, enter: { preset: 'lightning', duration: 1.6 }, exit: { preset: 'lightning', duration: 1 } } },
  { id: 'marigolds', label: 'Marigolds', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'பொங்கல்', style: 'shadow', position: 'center', color: '#ffffff', size: 92, enter: { preset: 'marigold', duration: 2.4 }, exit: { preset: 'marigold', duration: 1.4 } } },
  { id: 'roses', label: 'Roses', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'Arun & Priya', style: 'shadow', position: 'center', color: '#ffffff', size: 64, enter: { preset: 'roses', duration: 2.4 }, exit: { preset: 'roses', duration: 1.4 } } },
  { id: 'jasmine', label: 'Jasmine', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'திருமணம்', style: 'shadow', position: 'center', color: '#ffffff', size: 88, enter: { preset: 'jasmine', duration: 2.4 }, exit: { preset: 'jasmine', duration: 1.4 } } },
  { id: 'painted', label: 'Painted', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'புதிய நாள்', style: 'plain', position: 'center', color: '#ffffff', band_color: '#f2542d', size: 84, enter: { preset: 'paint', duration: 0.9 }, exit: { preset: 'paint', duration: 0.6 } } },
  { id: 'painted-wood', label: 'Painted wood', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'நம் வாழ்வு', style: 'plain', position: 'center', color: '#22b3b0', word_colors: ['#22b3b0', '#9a4db3', '#ffc21f', '#5db040', '#f5842a', '#d8412f'], size: 72, enter: { preset: 'wood', duration: 1.8 }, exit: { preset: 'wood', duration: 0.3 } } },
  // A credit as labels show it: the role in Tamil and English above the name, gold title alone, no box behind.
  // Song credits in one title: type the lines in order (title, its English name, then label · ROLE, name, English name,
  // a blank line between credits); each line is styled by what it is.
  // Video inside the words: a black card with the letters cut out, big, pushing in slowly; the picture under it shows through.
  { id: 'video-inside', label: 'Video inside text', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'கனா', style: 'plain', position: 'center', color: '#ffffff', size: 100, knockout: '#000000',
    enter: fade(0.4), exit: fade(0.8) }, motion: { length: 4, transform: { x: 0.5, y: 0.5, scale: 1.8, opacity: 1, rotation: 0, keyframes: { scale: [{ t: 0, v: 1.8, ease: 'easeOut' }, { t: 4, v: 2.05 }] } } } },
  { id: 'song-details', label: 'Song credits', look: { font: 'Arima', tamil_font: 'Arima', layout: 'credits',
    text: 'பாடல் பெயர்\nSONG NAME\n\nபாடல் வரிகள் · LYRICS\nபெயர்\nName\n\nஇசை · MUSIC\nபெயர்', style: 'shadow', position: 'center', color: '#f2c46d', subtitle_color: '#ffffff', size: 34, enter: fade(0.6), exit: fade(0.6) } },
  { id: 'cinematic', label: 'Cinematic', look: { font: 'Futura', tamil_font: 'Arima', text: 'கனவு', subtitle: 'A FILM BY YOU', subtitle_size: 30, subtitle_spacing: 9, subtitle_color: '#d9c7a0', style: 'outline', position: 'center', color: '#ffffff', size: 88, spacing: 14, enter: fade(1), exit: fade(0.6) } },
  { id: 'name-card', label: 'Name card', look: { font: 'Gill Sans', tamil_font: 'Hind Madurai', text: 'Your name', subtitle: 'What you do', style: 'band', band_color: '#7c3aed', align: 'left', position: 'bottom', color: '#ffffff', size: 44, enter: { preset: 'slide-right', duration: 0.5 }, exit: fade(0.3) } },
  { id: 'festival', label: 'Festival', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'Happy Pongal', subtitle: 'இனிய பொங்கல் வாழ்த்துகள்', subtitle_size: 36, subtitle_color: '#ffffff', style: 'outline', position: 'center', color: '#ffd400', size: 60, enter: { preset: 'pop', duration: 0.6 }, exit: fade(0.4) } },
  { id: 'chapter', label: 'Chapter', look: { font: 'Futura', tamil_font: 'Catamaran', text: 'The journey', subtitle: 'PART 1', subtitle_above: true, subtitle_spacing: 8, subtitle_color: '#f5a623', style: 'outline', position: 'center', color: '#ffffff', size: 80, enter: { preset: 'slide-up', duration: 0.7 }, exit: fade(0.4) } },
  { id: 'quote', label: 'Quote', look: { font: 'Georgia', tamil_font: 'Kavivanar', text: '“Dream big, start small.”', subtitle: '— Your name', subtitle_size: 28, subtitle_color: '#e5e5e5', style: 'shadow', position: 'center', color: '#ffffff', size: 40, enter: fade(0.8), exit: fade(0.5) } },
  { id: 'location', label: 'Location', look: { font: 'DIN Condensed', tamil_font: 'Catamaran', text: 'Kodaikanal', subtitle: '12 March', style: 'shadow', align: 'right', position: 'top', color: '#ffffff', size: 40, enter: { preset: 'slide-left', duration: 0.5 }, exit: fade(0.3) } },
  { id: 'bold-reel', label: 'Bold reel', look: { font: 'Impact', tamil_font: 'Baloo Thambi 2', text: 'WAIT FOR IT…', style: 'band', band_color: '#ef4444', position: 'center', color: '#ffffff', size: 72, enter: { preset: 'pop', duration: 0.4 }, exit: fade(0.3) } },
  { id: 'minimal', label: 'Minimal', look: { font: 'Optima', tamil_font: 'Pavanam', text: 'Simple and clean', style: 'shadow', position: 'bottom', color: '#ffffff', size: 34, enter: fade(0.4), exit: fade(0.4) } },
  { id: 'news', label: 'News', look: { text: 'Big news today', subtitle: 'More details here', subtitle_color: '#facc15', style: 'band', band_color: '#0f172a', align: 'left', position: 'bottom', color: '#ffffff', size: 40, enter: { preset: 'slide-up', duration: 0.4 }, exit: fade(0.3) } },
  { id: 'end-card', label: 'End card', look: { font: 'Snell Roundhand', tamil_font: 'Arima', text: 'Thank you', subtitle: '@yourchannel', subtitle_size: 36, subtitle_color: '#a5b4fc', style: 'outline', position: 'center', color: '#ffffff', size: 80, enter: { preset: 'zoom', duration: 0.6 }, exit: fade(0.5) } },
  // Laid-out titles (title_design.py): bars and layouts drawn with the words, the same picture in preview and export.
  { id: 'gradient-black', label: 'Gradient black', look: { design: 'gradient', font: 'Gill Sans', tamil_font: 'Hind Madurai', text: 'Your name', subtitle: 'Where or what', subtitle_color: '#e5e5e5', style: 'shadow', align: 'left', position: 'bottom', color: '#ffffff', size: 40, enter: { preset: 'reveal', duration: 0.6 }, exit: fade(0.4) } },
  { id: 'gradient-white', label: 'Gradient white', look: { design: 'gradient', band_color: '#ffffff', font: 'Gill Sans', tamil_font: 'Hind Madurai', text: 'Your name', subtitle: 'Where or what', subtitle_color: '#b45309', style: 'shadow', align: 'left', position: 'bottom', color: '#1f2937', size: 40, enter: { preset: 'reveal', duration: 0.6 }, exit: fade(0.4) } },
  { id: 'formal', label: 'Formal', look: { design: 'formal', font: 'Baskerville', tamil_font: 'Arima', text: 'Arun & Priya', subtitle: '15 January 2026', subtitle_color: '#b08d57', style: 'shadow', position: 'bottom', color: '#3b2f1e', size: 38, enter: fade(0.6), exit: fade(0.6) } },
  { id: 'overlap', label: 'Overlap', look: { design: 'overlap', font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'Pongal', subtitle: 'பொங்கல்', subtitle_size: 54, subtitle_color: '#ffffff', style: 'shadow', position: 'center', color: '#ef4444', size: 84, enter: { preset: 'pop', duration: 0.5 }, exit: fade(0.4) } },
  { id: 'four-corners', label: 'Four corners', look: { design: 'corners', font: 'DIN Condensed', tamil_font: 'Catamaran', text: 'Kodaikanal', subtitle: '12 March', style: 'shadow', position: 'center', color: '#ffffff', size: 48, enter: { preset: 'soft-edge', duration: 0.7 }, exit: fade(0.4) } },
  { id: 'clouds', label: 'Clouds', look: { design: 'clouds', font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'Happy birthday', subtitle: 'பிறந்தநாள் வாழ்த்துகள்', subtitle_color: '#ffffff', style: 'shadow', position: 'bottom', color: '#1f3a5f', size: 44, enter: { preset: 'pop', duration: 0.5 }, exit: fade(0.4) } },
  { id: 'paper', label: 'Paper', look: { design: 'paper', font: 'American Typewriter', tamil_font: 'Kavivanar', text: 'Day one', subtitle: 'Where it all began', subtitle_color: '#9a3412', style: 'shadow', align: 'left', position: 'bottom', color: '#2b2b2b', size: 36, enter: { preset: 'slide-right', duration: 0.5 }, exit: fade(0.4) } },
  { id: 'torn-black', label: 'Torn edge black', look: { design: 'torn', font: 'Gill Sans', tamil_font: 'Hind Madurai', text: 'Madurai diaries', subtitle: 'Day 3', subtitle_color: '#e5e5e5', style: 'shadow', align: 'right', position: 'bottom', color: '#ffffff', size: 40, enter: { preset: 'slide-up', duration: 0.5 }, exit: fade(0.4) } },
  { id: 'torn-tan', label: 'Torn edge tan', look: { design: 'torn', band_color: '#d8c9a3', font: 'Baskerville', tamil_font: 'Arima', text: 'Our story', subtitle: 'நம் கதை', subtitle_color: '#7c2d12', style: 'shadow', align: 'right', position: 'bottom', color: '#3b2f1e', size: 40, enter: { preset: 'slide-up', duration: 0.5 }, exit: fade(0.4) } },
  { id: 'organic', label: 'Flourishes', look: { design: 'organic', font: 'Snell Roundhand', tamil_font: 'Arima', text: 'Happy Pongal', subtitle: 'இனிய பொங்கல் வாழ்த்துகள்', subtitle_color: '#ffffff', style: 'shadow', position: 'center', color: '#ffd400', size: 60, enter: fade(0.8), exit: fade(0.6) } },
  { id: 'organic-lower', label: 'Flourishes lower', look: { design: 'organic', font: 'Snell Roundhand', tamil_font: 'Arima', text: 'Arun & Priya', subtitle_color: '#f3dfb0', style: 'shadow', position: 'bottom', color: '#ffffff', size: 40, enter: fade(0.8), exit: fade(0.6) } },
  // Titles that bring their own light, sparkle or focus.
  { id: 'horizontal-blur', label: 'Horizontal blur', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'Into the city', subtitle: 'நகருக்குள்', subtitle_color: '#e5e5e5', style: 'shadow', position: 'center', color: '#ffffff', size: 64, enter: { preset: 'blur-sideways', duration: 0.8 }, exit: { preset: 'blur-sideways', duration: 0.6 } } },
  { id: 'lens-flare', label: 'Lens flare', look: { font: 'Optima', tamil_font: 'Catamaran', text: 'Golden hour', subtitle: 'மாலைப் பொழுது', subtitle_color: '#fde68a', style: 'shadow', position: 'center', color: '#ffffff', size: 60, enter: fade(0.8), exit: fade(0.6) }, extra: { effect: 'lens-flare' } },
  { id: 'pixie-dust', label: 'Pixie dust', look: { font: 'Snell Roundhand', tamil_font: 'Arima', text: 'Once upon a time', subtitle: 'ஒரு காலத்தில்', subtitle_color: '#e9d5ff', style: 'shadow', position: 'center', color: '#ffffff', size: 60, enter: { preset: 'magic-form', duration: 1.2 }, exit: { preset: 'magic-vanish', duration: 0.8 } }, extra: { effect: 'sparkles' } },
  { id: 'boogie-lights', label: 'Boogie lights', look: { font: 'Futura', tamil_font: 'Baloo Thambi 2', text: 'Party time', subtitle: 'கொண்டாட்டம்', subtitle_color: '#fbcfe8', style: 'shadow', position: 'center', color: '#ffffff', size: 64, enter: { preset: 'pop-letters', duration: 1 }, exit: fade(0.5) }, extra: { effect: 'bokeh' } },
  { id: 'pull-focus', label: 'Pull focus', look: { font: 'Optima', tamil_font: 'Catamaran', text: 'Remember this', subtitle: 'இதை நினைவில் கொள்', subtitle_color: '#e5e5e5', style: 'shadow', position: 'center', color: '#ffffff', size: 56, enter: { preset: 'blur', duration: 1 }, exit: fade(0.6) }, extra: { defocus: true } },
  { id: 'date', label: 'Date', look: { design: 'corners', font: 'DIN Condensed', tamil_font: 'Catamaran', text: 'The date', subtitle: 'The day', style: 'shadow', position: 'center', color: '#ffffff', size: 40, enter: fade(0.5), exit: fade(0.5) } },
  { id: 'date-tamil', label: 'Date in Tamil', look: { design: 'corners', font: 'DIN Condensed', tamil_font: 'Catamaran', text: 'தேதி', subtitle: 'நாள்', style: 'shadow', position: 'center', color: '#ffffff', size: 40, enter: fade(0.5), exit: fade(0.5) } },
];

/** A title's movement, for saving with its look: so a title designed in one project comes back in the next moving the
 * same way, with only its words new. */
export function motionOf(text: TextItem): TitleMotion {
  return { transform: text.transform ? JSON.parse(JSON.stringify(text.transform)) : text.transform, length: text.length };
}

/** A new title from a template at `start`: its look, and its own movement and length when it was saved with them. */
export function fromTemplate(template: Template, id: string, start: number, defaultLength: number): TextItem {
  const motion = template.motion && template.motion.length > 0 ? template.motion : null;
  return { ...template.look, id, start, length: motion ? motion.length : defaultLength, ...(motion?.transform ? { transform: JSON.parse(JSON.stringify(motion.transform)) } : {}) } as TextItem;
}

/** The parts of a title that make its look, for saving as a style. Words and timing stay behind. */
export function lookOf(text: TextItem): TitleLook {
  const { id: _id, start: _start, length: _length, transform: _transform, ...look } = text;
  return look;
}

const SAVED_KEY = 'kanaa.titleStyles';
export const MAX_SAVED = 12;

/** Styles the person saved. Kept on this Mac; a missing or broken list is just empty. */
export function savedStyles(): Template[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(SAVED_KEY) ?? '[]');
    return Array.isArray(parsed) ? parsed.filter((item) => item && typeof item.id === 'string' && item.look && typeof item.look.text === 'string') : [];
  } catch { return []; }
}

export function saveStyles(styles: Template[]) {
  try { localStorage.setItem(SAVED_KEY, JSON.stringify(styles.slice(0, MAX_SAVED))); } catch { /* It just won't be remembered. */ }
}

export const isDateTemplate = (id: string) => id === 'date' || id === 'date-tamil';
const MONTHS = { en: ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
  ta: ['ஜனவரி', 'பிப்ரவரி', 'மார்ச்', 'ஏப்ரல்', 'மே', 'ஜூன்', 'ஜூலை', 'ஆகஸ்ட்', 'செப்டம்பர்', 'அக்டோபர்', 'நவம்பர்', 'டிசம்பர்'] };
const DAYS = { en: ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'], ta: ['ஞாயிறு', 'திங்கள்', 'செவ்வாய்', 'புதன்', 'வியாழன்', 'வெள்ளி', 'சனி'] };

/** A date title's words from 'YYYY-MM-DDTHH:MM' local time (or now): the date, then the day and time. */
export function dateWords(recorded: string | null, language: 'en' | 'ta', now: Date = new Date()): { text: string; subtitle: string } {
  const match = recorded?.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  const [year, month, day, hour, minute] = match ? match.slice(1).map(Number) : [now.getFullYear(), now.getMonth() + 1, now.getDate(), now.getHours(), now.getMinutes()];
  const weekday = new Date(year, month - 1, day).getDay();
  const clock = `${hour % 12 || 12}:${String(minute).padStart(2, '0')} ${hour < 12 ? 'am' : 'pm'}`;
  return { text: `${day} ${MONTHS[language][month - 1]} ${year}`, subtitle: `${DAYS[language][weekday]} · ${clock}` };
}

export const DEFOCUS_AMOUNT = 0.35;
/** Pull focus: a full-frame soft blur over the picture under the title, fading in as the title sharpens and out as it leaves. */
export function defocusBox(id: string, start: number, length: number, inSeconds: number, outSeconds: number) {
  const round = (value: number) => Math.round(value * 1000) / 1000;
  const fadeIn = Math.min(inSeconds, length / 2), fadeOut = Math.min(outSeconds, length / 2);
  return { id, start: round(start), length: round(length), style: 'blur' as const, shape: 'box' as const, amount: DEFOCUS_AMOUNT, width: 1, height: 1,
    transform: { x: 0.5, y: 0.5, scale: 1, opacity: 1, rotation: 0, keyframes: { opacity: [
      { t: 0, v: 0, ease: 'easeInOut' as const }, { t: round(fadeIn), v: 1, ease: 'linear' as const },
      { t: round(length - fadeOut), v: 1, ease: 'easeInOut' as const }, { t: round(length), v: 0, ease: 'linear' as const }] } } };
}

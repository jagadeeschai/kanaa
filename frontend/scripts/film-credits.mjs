// Film-style credits put into a timeline (film-credits.ts), for the lyric video builder and Kanaa's MCP server.
// Reads {timeline, details, kind, rolling, opening, focus: {x, people, face_boxes, width, height}, pictures: {photo id: {media_id, width, height}}, poster, span, id}
// as JSON on stdin; writes {timeline, shown}. `kind` whole places every part; people and poster need a span; tall turns
// (plan-sequence and lay-sequence: when a movie title sequence plays, and its made video put there.)
// the credits of a wide video (`from`: its format) for the tall frame it now has.
import { laySequence, planSequence } from '../src/timeline/title-sequence.ts';
import { addPeople, addPoster, filmCredits, placeCredits, turnCredits } from '../src/timeline/film-credits.ts';

let input = '';
process.stdin.setEncoding('utf8');
for await (const chunk of process.stdin) input += chunk;
const { timeline, details, kind = 'whole', rolling, opening, focus, pictures = {}, poster, span, id, from, style = 'gold', plan, media_id } = JSON.parse(input);
const ready = new Map(Object.entries(pictures).map(([photo, picture]) => [Number(photo), picture]));
const result = kind === 'plan-sequence' ? { plan: planSequence(timeline, details, style) } : kind === 'lay-sequence' ? { timeline: laySequence(timeline, plan, media_id) } : kind === 'whole' ? filmCredits(timeline, details, { rolling, opening, focus, pictures: ready })
  : { timeline: kind === 'tall' ? turnCredits(timeline, from, focus) : kind === 'people' ? addPeople(timeline, details, ready, span, id) : kind === 'poster' ? addPoster(timeline, details, poster, span, id) : placeCredits(timeline, kind, details, ready, focus), shown: null };
process.stdout.write(JSON.stringify(result));

// Film-style credits put into a timeline (film-credits.ts), for the lyric video builder and Kanaa's MCP server.
// Reads {timeline, details, kind, rolling, opening, focus: {x, people, face_boxes, width, height}, pictures: {photo id: {media_id, width, height}}, poster, span, id}
// as JSON on stdin; writes {timeline, shown}. `kind` whole places every part; people and poster need a span.
import { addPeople, addPoster, filmCredits, placeCredits } from '../src/timeline/film-credits.ts';

let input = '';
process.stdin.setEncoding('utf8');
for await (const chunk of process.stdin) input += chunk;
const { timeline, details, kind = 'whole', rolling, opening, focus, pictures = {}, poster, span, id } = JSON.parse(input);
const ready = new Map(Object.entries(pictures).map(([photo, picture]) => [Number(photo), picture]));
const result = kind === 'whole' ? filmCredits(timeline, details, { rolling, opening, focus, pictures: ready })
  : { timeline: kind === 'people' ? addPeople(timeline, details, ready, span, id) : kind === 'poster' ? addPoster(timeline, details, poster, span, id) : placeCredits(timeline, kind, details, ready, focus), shown: null };
process.stdout.write(JSON.stringify(result));

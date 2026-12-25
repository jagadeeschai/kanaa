// The film of Clips to movie as a timeline, exactly as the page builds it (src/timeline/movie.ts), for Kanaa's MCP server.
// Reads {plan, feel, format, title, subtitle, song, sources} as JSON on stdin and writes the timeline. Run with node from the frontend folder.
import { movieTimeline } from '../src/timeline/movie.ts';

let input = '';
process.stdin.setEncoding('utf8');
for await (const chunk of process.stdin) input += chunk;
const { plan, sources, ...wanted } = JSON.parse(input), known = new Map(sources.map((source) => [source.media_id, source]));
let count = 0;
process.stdout.write(JSON.stringify(movieTimeline(plan, { ...wanted, source: (id) => known.get(id), newId: () => `movie-${count += 1}` })));

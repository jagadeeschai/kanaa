import { compareIdeas } from '../src/timeline/compareIdeas.ts';
let input = '';
process.stdin.setEncoding('utf8');
for await (const chunk of process.stdin) input += chunk;
const { source, replacements, clip, anchor, id } = JSON.parse(input);
process.stdout.write(JSON.stringify(compareIdeas(source, replacements, clip, anchor, id)));

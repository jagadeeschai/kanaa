import { sceneFromAnchor } from '../src/timeline/spokenScene.ts';

let input = '';
process.stdin.setEncoding('utf8');
for await (const chunk of process.stdin) input += chunk;
const { clip, anchor, labels, style, action, id } = JSON.parse(input);
process.stdout.write(JSON.stringify(sceneFromAnchor(clip, anchor, labels, style, action, id)));

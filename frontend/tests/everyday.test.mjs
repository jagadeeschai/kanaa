import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildEveryday, fitWords, templates, looks } from '../src/timeline/everyday.ts';
import { execFileSync } from 'node:child_process';

test('every template and look produces a GPU-supported timeline',()=>{
  const recipes = templates.flatMap((spec,index)=>Object.keys(looks).map(look=>buildEveryday({
    template:spec.id, fields:spec.fields.map(label=>label), media:spec.slots.map((_,i)=>i+1), look, logo:5, cue:4, split:.5,x:.72,y:.44,
    audio:{asset_id:'a'.repeat(32),name:'Demo',duration:20,beats:[5.25]},
  },media_id=>({media_id,media_type:'image',width:1600,height:1200}))));
  assert.equal(recipes.length,21);
  execFileSync('../backend/.venv/bin/python',['-c',`
import sys,json
sys.path.insert(0,'../backend')
from app.services.timeline_schema import Timeline
from app.services.gpu_render import unsupported
from types import SimpleNamespace
for recipe in json.load(sys.stdin):
    timeline=Timeline.model_validate(recipe)
    errors=unsupported(timeline,lambda _:SimpleNamespace(media_type='image',rotation=0,is_hdr=False))
    assert not errors, errors
`],{input:JSON.stringify(recipes)});
});

test('long words wrap onto more lines rather than shrinking below a size that reads on a phone',()=>{
  const short=fitWords('Idli vada',{most:64,least:48,lines:3});
  assert.equal(short.size,64); assert.equal(short.lines,1);
  const long=fitWords('Chennai Kings vs Madurai Tigers at Chepauk tonight',{most:64,least:48,lines:3});
  assert.ok(long.size>=48); assert.ok(long.lines>1); assert.equal(long.text.split('\n').length,long.lines);
  const tamil=fitWords('சென்னை கிங்ஸ் மதுரை டைகர்ஸ் அணிகள் இன்று மோதுகின்றன',{most:44,least:40,lines:3});
  assert.ok(tamil.size>=40);
});

test('photos fill the vertical frame and the cover art keeps its whole picture',()=>{
  const facts=media_id=>({media_id,media_type:'image',width:1600,height:1200});
  const shop=buildEveryday({template:'shop',fields:['A','B','C','D','E'],media:[1],look:'Warm paper',tamil:false,cue:5,split:.5,x:.5,y:.5},facts);
  assert.ok(shop.layers[0].items[0].transform.scale>2.3);
  const song=buildEveryday({template:'song',fields:['A','B','C','D','E'],media:[1],look:'Warm paper',tamil:false,cue:5,split:.5,x:.5,y:.5,
    audio:{asset_id:'a'.repeat(32),name:'Demo',duration:20,beats:[5.5]}},facts);
  assert.ok(song.layers[0].items[0].transform.scale>2.3);
  assert.equal(song.layers.find(l=>l.id==='cover').items[0].transform.scale,1);
});

test('the template order does not decide what each template does',()=>{
  const ids=templates.map(spec=>spec.id);
  assert.equal(new Set(ids).size,ids.length);
  const facts=media_id=>({media_id,media_type:'image'});
  const menu=buildEveryday({template:'menu',fields:templates.find(s=>s.id==='menu').fields.map(f=>f),media:[1,2,3],look:'Warm paper',tamil:false,cue:5,split:.5,x:.5,y:.5},facts);
  assert.deepEqual(menu.layers[0].items.map(c=>c.start),[0,5,10]);
});

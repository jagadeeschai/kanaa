import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildEveryday, templates, looks } from '../src/timeline/everyday.ts';
import { execFileSync } from 'node:child_process';

test('every template and look produces a GPU-supported timeline',()=>{
  const recipes = templates.flatMap((spec,index)=>Object.keys(looks).map(look=>buildEveryday({
    index, fields:spec.fields.map(label=>label), media:spec.slots.map((_,i)=>i+1), look, logo:5, cue:4, split:.5,x:.72,y:.44,
    audio:{asset_id:'a'.repeat(32),name:'Demo',duration:20,beats:[5.25]},
  },media_id=>({media_id,media_type:'image'}))));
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

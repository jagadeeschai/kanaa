from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,Field
from typing import Literal
from app.services.timeline_schema import Timeline
from app.services.documentary_audio import shift_narration,pause_before
from app.services.sound_effect_service import use

router=APIRouter()
@router.post('/documentary/source-check')
def source_check(body:dict):
    from app.services.source_graphics import missing_sources
    try:timeline=Timeline.model_validate(body)
    except ValueError:raise HTTPException(400,'This timeline is not valid.') from None
    return {'missing_sources':missing_sources(timeline.model_dump(by_alias=True))}

class Edit(BaseModel):
    timeline:dict
    action:Literal['lead','trail','pause','sounds']
    item_id:str=''
    seconds:float=Field(default=.4,ge=.1,le=3,allow_inf_nan=False)
    enabled:bool=True

@router.post('/documentary/edit')
def edit(body:Edit):
    try:
        Timeline.model_validate(body.timeline)
        if body.action=='pause':return pause_before(body.timeline,body.item_id,body.seconds)
        if body.action in ('lead','trail'):return shift_narration(body.timeline,body.item_id,body.seconds*(-1 if body.action=='lead' else 1))
        effect=use('kanaa-whoosh')
        return {**body.timeline,'documentary_sound':{'enabled':body.enabled,**{k:effect[k] for k in ('asset_id','duration','peak')}}}
    except ValueError as exc:raise HTTPException(400,str(exc)) from None

class Light(BaseModel):
    timeline:dict
    colour:str=Field(default='#3aa3c9',pattern=r'^#[0-9a-fA-F]{6}$')
    strength:float=Field(default=.55,ge=.1,le=.95,allow_inf_nan=False)
    off:bool=False

@router.post('/documentary/light')
def light_explainer(body:Light):
    """Light the explainer (lighting.py): a finish over it all and a backlight behind each big graphic, or off."""
    from app.services.lighting import light
    try:
        Timeline.model_validate(body.timeline)
        lit=light(body.timeline,body.colour,body.strength,body.off)
        Timeline.model_validate(lit)
        return lit
    except ValueError as exc:raise HTTPException(400,str(exc)) from None

class Reveal(BaseModel):
    timeline:dict
    off:bool=False

@router.post('/documentary/reveal-sounds')
def reveal_sounds(body:Reveal):
    """A soft pop as each step, box or line of a graphic appears (reveal_sounds.py)."""
    from app.services.reveal_sounds import place
    try:
        Timeline.model_validate(body.timeline)
        placed=place(body.timeline,body.off)
        Timeline.model_validate(placed)
        return placed
    except ValueError as exc:raise HTTPException(400,str(exc)) from None

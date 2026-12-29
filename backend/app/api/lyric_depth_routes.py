"""Cinematic depth for the lyrics: how each line comes and where it rests. The page writes it on the video."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import lyric_depth_service
from app.services.job_service import update_job
from app.services.render_queue_service import enqueue_render
from app.services.timeline_schema import Timeline

router = APIRouter()


class DepthRequest(BaseModel):
    timeline: Timeline
    ids: list[str] = Field(min_length=1, max_length=500)


@router.post('/lyric-depth')
def plan_depth(data: DepthRequest):
    from app.api.timeline_routes import get_media, media_facts
    timeline = data.timeline.model_dump(mode='json', by_alias=True)
    words = {item['id'] for layer in timeline['layers'] if layer['kind'] == 'text' for item in layer['items']}
    if not next((layer['items'] for layer in timeline['layers'] if layer['kind'] == 'video'), None):
        raise HTTPException(400, 'Add pictures to your video first.')
    ids = [identifier for identifier in data.ids if identifier in words]
    if not ids:
        raise HTTPException(400, 'These lyrics are no longer in the video.')

    def run(should_cancel):
        lines = lyric_depth_service.make(timeline, ids, media_facts, get_media, lambda **values: update_job(job_id, **values), should_cancel)
        return {'progress': 100, 'phase': 'Done', 'lines': lines}

    job_id = enqueue_render('lyric_depth', 'Giving the lyrics depth', run, total=100)
    return {'job_id': job_id}

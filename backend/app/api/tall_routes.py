"""A tall version of a finished wide lyric video (kanaa_mcp/tall_version.py), made as a new project beside it."""
import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from app.api.timeline_routes import project_for
from app.services import release_service
from app.services.job_service import JobCancelled, update_job
from app.services.render_queue_service import enqueue_render
from app.services.timeline_schema import Timeline
from kanaa_mcp import tall_version

router = APIRouter()


@router.post('/projects/{identifier}/tall')
def make_tall_version(identifier: int, request: Request, body: dict | None = None):
    """Queues it. `timeline`: the video as it is in the editor now, else as it was saved. This project is only read; the
    job's result has the new one's `project_id` and `name`, and what was done (tall_version.turn)."""
    import httpx
    from kanaa_mcp import server as mcp
    row = project_for(identifier)
    timeline = (body or {}).get('timeline') or json.loads(row['recipe'] or 'null')
    if not timeline:
        raise HTTPException(400, 'This project is empty.')
    try:
        timeline = Timeline.model_validate(timeline).model_dump(by_alias=True, mode='json')
    except ValidationError as exc:
        raise HTTPException(400, str(exc.errors()[0].get('msg', 'This timeline is not valid.')).removeprefix('Value error, ')) from exc
    problem = tall_version.why_not(timeline)
    if problem:
        raise HTTPException(400, problem)
    base = str(request.base_url).rstrip('/') + '/api'

    def run(should_cancel):
        def say(phase, percent):
            if should_cancel():  # Moving pictures take minutes: a stopped one asks for no more, and makes no project.
                raise JobCancelled()
            update_job(job_id, phase=phase, progress=percent)
        with httpx.Client(base_url=base, timeout=600) as http:
            made = tall_version.create(mcp.KanaaApi(http), identifier, timeline, say)
        release_service.remember(identifier, release_service.digest(timeline), made['project_id'])  # A release pack uses this one.
        return {'progress': 100, 'phase': 'Ready to review', **made}

    job_id = enqueue_render('tall_version', f"Tall version: {row['name']}", run, total=100)
    return {'job_id': job_id}

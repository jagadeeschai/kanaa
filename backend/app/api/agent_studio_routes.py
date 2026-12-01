from fastapi import APIRouter

from app.services import agent_studio

router = APIRouter()


@router.get('/agent-studio')
def agent_studio_status():
    return agent_studio.status()


@router.post('/agent-studio/start')
def agent_studio_start():
    return agent_studio.start(wait=15)

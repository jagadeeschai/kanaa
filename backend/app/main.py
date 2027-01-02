import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel
from app.services import phone_service
from app.db.database import init_db
from app.services.render_queue_service import recover_after_restart
from app.api.routes import router
from app.api.ai_routes import router as ai_router
from app.api.lights_routes import router as lights_router
from app.api.signature_routes import router as signature_router
from app.api.dye_routes import router as dye_router
from app.api.still_routes import router as still_router
from app.api.timeline_routes import router as timeline_router
from app.services.lyric_image_service import recover_scene_jobs

@asynccontextmanager
async def lifespan(app):
    init_db()
    recover_after_restart()
    recover_scene_jobs()
    from app.services import cache_service, export_batch_service, song_batch_service
    export_batch_service.recover_after_restart()
    song_batch_service.recover_after_restart()
    threading.Thread(target=cache_service.trim_redrawn, daemon=True, name='cache-trim').start()
    from app.services import agent_studio
    if os.getenv('KANAA_AGENT_STUDIO', '1') == '1':
        agent_studio.start()  # Kanaa Studio comes and goes with Kanaa.
    yield
    agent_studio.stop()

app = FastAPI(title='Kanaa', lifespan=lifespan)


@app.middleware('http')
async def phone_gate(request: Request, call_next):
    """The Mac itself always gets in. Another device needs phone access turned on and its PIN entered once."""
    device = request.client.host if request.client else ''
    if phone_service.is_local(device):
        return await call_next(request)
    path = request.url.path
    if not phone_service.enabled():
        return JSONResponse({'detail': 'Phone access is off. Turn it on in Kanaa on your Mac.'}, status_code=403)
    if path == '/api/phone/login' and request.method == 'POST':
        return await call_next(request)
    if phone_service.signed_in(request.cookies.get(phone_service.COOKIE)):
        if path.startswith('/api/phone') and path != '/api/phone/login':
            return JSONResponse({'detail': 'Phone access is managed on your Mac.'}, status_code=403)
        return await call_next(request)
    if path.startswith('/api/'):
        return JSONResponse({'detail': 'Enter the PIN first.'}, status_code=401)
    return HTMLResponse(phone_service.LOGIN_PAGE, headers={'Cache-Control': 'no-store'})


class PhoneLogin(BaseModel):
    pin: str


class PhoneSwitch(BaseModel):
    enabled: bool


def mac_only(request: Request) -> None:
    if not phone_service.is_local(request.client.host if request.client else ''):
        raise HTTPException(403, 'Phone access is managed on your Mac.')


@app.get('/api/phone')
def phone_status(request: Request):
    mac_only(request)
    return phone_service.status()


@app.post('/api/phone')
def phone_switch(body: PhoneSwitch, request: Request):
    mac_only(request)
    return phone_service.set_enabled(body.enabled)


@app.post('/api/phone/new-pin')
def phone_new_pin(request: Request):
    mac_only(request)
    return phone_service.renew_pin()


@app.post('/api/phone/login')
def phone_login(body: PhoneLogin, request: Request):
    token, problem = phone_service.sign_in(body.pin, request.client.host if request.client else '')
    if not token:
        raise HTTPException(403 if problem and 'off' in problem else 401, problem)
    response = JSONResponse({'ok': True})
    response.set_cookie(phone_service.COOKIE, token, max_age=phone_service.SESSION_SECONDS, httponly=True, samesite='strict', path='/')
    return response

from app.api.agent_studio_routes import router as agent_studio_router
app.include_router(router, prefix='/api')
app.include_router(agent_studio_router, prefix='/api')

app.include_router(ai_router, prefix="/api")
app.include_router(timeline_router, prefix='/api')
app.include_router(lights_router, prefix='/api')
app.include_router(signature_router, prefix='/api')
app.include_router(dye_router, prefix='/api')
app.include_router(still_router, prefix='/api')
from app.api.tall_routes import router as tall_router
from app.api.release_routes import router as release_router
from app.api.lyric_depth_routes import router as lyric_depth_router
from app.api.lyric_timing_routes import router as lyric_timing_router
from app.api.song_video_routes import router as song_video_router
from app.api.movie_routes import router as movie_router
app.include_router(tall_router, prefix='/api')
app.include_router(release_router, prefix='/api')
app.include_router(lyric_depth_router, prefix='/api')
app.include_router(lyric_timing_router, prefix='/api')
app.include_router(song_video_router, prefix='/api')
app.include_router(movie_router, prefix='/api')
from app.api.voice_routes import router as voice_router
app.include_router(voice_router, prefix='/api')
from app.api.visualiser_routes import router as visualiser_router
app.include_router(visualiser_router, prefix='/api')
from app.api.youtube_routes import router as youtube_router
app.include_router(youtube_router, prefix='/api')
from app.api.export_batch_routes import router as export_batch_router
app.include_router(export_batch_router, prefix='/api')
from app.api.documentary_routes import router as documentary_router
app.include_router(documentary_router, prefix='/api')


FRONTEND = Path(__file__).resolve().parents[2] / 'frontend' / 'dist'


@app.get('/{path:path}', include_in_schema=False)
def frontend(path: str):
    """The built page, for the Mac app. In development Vite serves it instead."""
    if path.startswith('api/') or not FRONTEND.is_dir():
        raise HTTPException(404, 'Not Found')
    root = FRONTEND.resolve()
    file = (root / path).resolve()
    return FileResponse(file if file.is_file() and root in file.parents else root / 'index.html')

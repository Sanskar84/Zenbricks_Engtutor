import json
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from tutor.engine import Engine
from tutor.models import ClientMessage
from tutor.provider import GoogleProvider, ROOT, Settings


def create_app(provider=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        app.state.provider = provider or GoogleProvider(Settings())
        yield
        if provider is None:
            await app.state.provider.close()

    app = FastAPI(title="English Practice · English, one conversation at a time", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/")
    async def index():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "configured": app.state.provider.configured}

    @app.websocket("/ws")
    async def conversation(ws: WebSocket):
        # Prevent an unrelated website from using the local server's API credentials.
        origin = ws.headers.get("origin", "")
        if origin and urlsplit(origin).netloc != ws.headers.get("host"):
            await ws.close(code=1008)
            return
        await ws.accept()
        engine = Engine(app.state.provider, ws.send_json)
        await ws.send_json({"type": "connected", "configured": app.state.provider.configured})
        try:
            while True:
                raw = await ws.receive_text()
                if len(raw) > 11_300_000:
                    await ws.close(code=1009)
                    break
                try:
                    message = ClientMessage.model_validate_json(raw)
                except (ValidationError, json.JSONDecodeError):
                    await ws.send_json({"type": "error", "request_id": engine.session.request_id,
                                        "message": "Invalid request. Refresh the page and try again."})
                    continue
                await engine.handle(message)
        except WebSocketDisconnect:
            pass
        finally:
            await engine.close()

    return app


app = create_app()

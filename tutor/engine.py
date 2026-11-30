"""One engine per WebSocket. New requests invalidate old work on both ends."""

import asyncio
import base64
import binascii
import logging
from collections.abc import Awaitable, Callable

from .models import ClientMessage
from .provider import ProviderError
from .state import Session, TOPICS, Turn

logger = logging.getLogger(__name__)
MAX_AUDIO_BYTES = 8 * 1024 * 1024
MAX_TURNS = 40
REQUEST_TIMEOUT_SECONDS = 110


class Engine:
    def __init__(self, provider, send: Callable[[dict], Awaitable[None]]):
        self.provider = provider
        self.send = send
        self.session = Session()
        self.task: asyncio.Task | None = None
        self.tasks: set[asyncio.Task] = set()
        self.audio_turn: Turn | None = None
        self.measure_latency = False

    async def emit(self, request_id: int, event: str, **data) -> None:
        if request_id == self.session.request_id:
            await self.send({"type": event, "request_id": request_id, **data})

    async def handle(self, message: ClientMessage) -> None:
        rid = message.request_id
        if message.type == "played":
            if rid == self.session.request_id and self.audio_turn:
                self.audio_turn.audio_status = "heard completely"
                if self.measure_latency and self.audio_turn.latency_ms is None:
                    self.audio_turn.latency_ms = message.latency_ms
                await self.emit(rid, "metrics", **self.session.metrics())
            return
        if rid <= self.session.request_id:
            return
        self.session.interrupt()
        self.session.request_id = rid
        self.audio_turn = None
        self.measure_latency = message.type == "turn"
        if self.task and not self.task.done():
            self.task.cancel()
        if message.type == "reset":
            self.session = Session(request_id=rid)
            await self.emit(rid, "reset", **self.session.metrics())
            return
        if message.type == "cancel":
            await self.emit(rid, "cancelled")
            return
        self.task = asyncio.create_task(self.run(message))
        self.tasks.add(self.task)
        self.task.add_done_callback(self.tasks.discard)

    async def run(self, message: ClientMessage) -> None:
        rid = message.request_id
        speaking_turn = None
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
                if message.type == "summary":
                    if not self.session.turns:
                        raise ProviderError("Have a conversation first, then create your summary.")
                    await self.emit(rid, "status", status="Preparing your practice notes")
                    result = await self.provider.summary(self.session)
                    await self.emit(rid, "summary", summary=result.model_dump(),
                                    corrections=self.session.corrections(),
                                    transitions=self.session.transitions, metrics=self.session.metrics())
                    return
                if message.type == "retry_audio":
                    if not self.session.turns:
                        raise ProviderError("There is no tutor response to play yet.")
                    speaking_turn = self.session.turns[-1]
                    await self.speak(rid, speaking_turn)
                    return
                if message.type == "turn" and self.session.learner_turn_count >= MAX_TURNS:
                    raise ProviderError("You've reached 40 turns. Save your summary and start a new session.")
                if message.type == "topic":
                    if message.topic not in TOPICS:
                        raise ProviderError("Please choose one of the available practice topics.")
                    self.session.topic = message.topic
                    text = f"Let's practise: {message.topic}. Please ask me the first question."
                elif message.audio:
                    if message.text:
                        raise ProviderError("Send either a recording or a typed answer, not both.")
                    mime = message.mime.split(";")[0]
                    if mime not in {"audio/webm", "audio/mp4", "audio/ogg", "audio/wav"}:
                        raise ProviderError("This recording format is unsupported. Try Chrome or type your answer.")
                    try:
                        audio = base64.b64decode(message.audio, validate=True)
                    except (ValueError, binascii.Error) as exc:
                        raise ProviderError("This recording could not be read. Please record again.") from exc
                    if not audio or len(audio) > MAX_AUDIO_BYTES:
                        raise ProviderError("Record a short answer, up to 60 seconds, and try again.")
                    await self.emit(rid, "status", status="Listening to your words")
                    text = await self.provider.transcribe(audio, mime)
                else:
                    text = message.text.strip()
                    if not text:
                        raise ProviderError("Record or type an answer first.")
                if rid != self.session.request_id:
                    return
                if message.type != "topic":
                    await self.emit(rid, "transcript", text=text)
                await self.emit(rid, "status", status="Thinking of a helpful reply")
                reply = await self.provider.reply(self.session, text)
                if rid != self.session.request_id:
                    return
                if message.type == "topic":
                    reply = reply.model_copy(update={"correction": None, "learner_signal": "neutral"})
                transition = self.session.commit(rid, text, reply, is_topic=message.type == "topic")
                await self.emit(rid, "reply", reply=reply.model_dump(), transition=transition,
                                metrics=self.session.metrics())
                if rid != self.session.request_id:
                    return
                speaking_turn = self.session.turns[-1]
                await self.speak(rid, speaking_turn)
        except asyncio.CancelledError:
            return
        except TimeoutError:
            if speaking_turn is not None:
                await self.audio_failed(rid, speaking_turn, "Voice generation timed out. Please retry the voice.")
            else:
                await self.emit(rid, "error", message="This request took too long. Please try again.")
        except ProviderError as exc:
            await self.emit(rid, "error", message=str(exc))
        except Exception:
            # Do not log transcripts, audio, keys, or upstream response bodies.
            logger.error("Tutor request failed unexpectedly (request %s)", rid)
            await self.emit(rid, "error", message="Something went wrong. Please retry or start a new session.")

    async def speak(self, rid: int, turn: Turn) -> None:
        if rid != self.session.request_id:
            return
        turn.audio_status = "pending"
        await self.emit(rid, "status", status="Preparing your tutor's voice")
        try:
            audio = await self.provider.speak(turn.reply.spoken_reply)
        except ProviderError as exc:
            await self.audio_failed(rid, turn, str(exc))
            return
        if rid != self.session.request_id:
            return
        self.audio_turn = turn
        turn.audio_status = "pending"
        await self.emit(rid, "audio", audio=base64.b64encode(audio).decode(), mime=self.provider.audio_mime)

    async def audio_failed(self, rid: int, turn: Turn, message: str) -> None:
        if rid == self.session.request_id:
            turn.audio_status = "audio unavailable; text was displayed"
        await self.emit(rid, "audio_error", message=f"{message} Your written reply is still available.")

    async def close(self) -> None:
        self.session.request_id += 1
        for task in self.tasks:
            task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)

import asyncio
import base64

import pytest

from tutor.engine import Engine
from tutor.models import ClientMessage, Correction, LearningSummary, TutorReply
from tutor.provider import ProviderError
from tutor.state import Session


def reply(signal="neutral", correction=None):
    return TutorReply(spoken_reply="Tell me a little more about your day.", correction=correction,
                      learner_signal=signal, evidence="Observed response evidence")


class FakeProvider:
    configured = True
    audio_mime = "audio/wav"

    def __init__(self):
        self.response = reply()
        self.reply_calls = []
        self.tts_error = False

    async def transcribe(self, audio, mime):
        return "Yesterday I go to office."

    async def reply(self, session, text):
        self.reply_calls.append((session.context(), text))
        return self.response

    async def speak(self, text):
        if self.tts_error:
            raise ProviderError("Speech service unavailable")
        return b"test-audio-only"

    async def summary(self, session):
        return LearningSummary(overview="Practice session", practice=["Past tense", "Word choice", "Introduce yourself"],
                               progress="An indicative assessment only.")


def make_engine(provider=None):
    events = []

    async def send(event):
        events.append(event)

    return Engine(provider or FakeProvider(), send), events


async def submit(engine, **kwargs):
    await engine.handle(ClientMessage(**kwargs))
    if engine.task:
        await engine.task


async def test_voice_turn_and_playback_metrics():
    engine, events = make_engine()
    await submit(engine, type="turn", request_id=1, audio=base64.b64encode(b"audio").decode())
    assert [e["type"] for e in events] == ["status", "transcript", "status", "reply", "status", "audio"]
    assert engine.session.turns[0].learner == "Yesterday I go to office."
    assert engine.session.metrics()["average_latency_ms"] is None
    await engine.handle(ClientMessage(type="played", request_id=1, latency_ms=1500))
    assert engine.session.metrics()["average_latency_ms"] == 1500
    assert engine.session.turns[0].audio_status == "heard completely"


async def test_ten_turn_memory_and_session_isolation():
    provider = FakeProvider()
    engine, _ = make_engine(provider)
    other, _ = make_engine()
    for i in range(10):
        await submit(engine, type="turn", request_id=i + 1, text=f"My answer {i}")
    assert len(engine.session.turns) == 10
    assert provider.reply_calls[-1][0][0]["content"] == "My answer 0"
    assert other.session.context() == []


def test_adaptation_requires_consecutive_evidence_and_is_bounded():
    session = Session(request_id=1)
    for _ in range(3):
        session.commit(1, "A complete English answer", reply("successful"))
    assert session.level == "Intermediate"
    assert session.transitions
    session.commit(1, "Hindi clarification", reply("neutral"))
    assert session.level == "Intermediate"
    for _ in range(2):
        session.commit(1, "I don't understand", reply("struggling"))
    assert session.level == "Beginner"
    for _ in range(3):
        session.commit(1, "confused", reply("struggling"))
    assert session.level == "Beginner"
    assert session.commit(0, "stale", reply("successful")) is None


async def test_uncancellable_old_reply_cannot_commit_or_play():
    started = asyncio.Event()
    release = asyncio.Event()

    class SlowProvider(FakeProvider):
        async def reply(self, session, text):
            if text == "old":
                started.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    # Simulate a provider that completes despite cancellation.
                    await release.wait()
            return reply("successful")

    engine, events = make_engine(SlowProvider())
    await engine.handle(ClientMessage(type="turn", request_id=1, text="old"))
    old_task = engine.task
    await started.wait()
    await submit(engine, type="turn", request_id=2, text="new")
    release.set()
    await old_task
    assert [t.learner for t in engine.session.turns] == ["new"]
    assert not any(e["request_id"] == 1 and e["type"] in {"reply", "audio"} for e in events)


async def test_cancel_during_tts_preserves_displayed_text_marks_unheard():
    started = asyncio.Event()

    class SlowTTS(FakeProvider):
        async def speak(self, text):
            started.set()
            await asyncio.Event().wait()

    engine, events = make_engine(SlowTTS())
    await engine.handle(ClientMessage(type="turn", request_id=1, text="Hello"))
    old_task = engine.task
    await started.wait()
    await engine.handle(ClientMessage(type="cancel", request_id=2))
    await old_task
    assert len(engine.session.turns) == 1
    assert "interrupted" in engine.session.turns[0].audio_status
    assert not any(e["type"] == "audio" for e in events)
    await engine.handle(ClientMessage(type="played", request_id=1, latency_ms=1000))
    assert engine.session.metrics()["latency_samples"] == 0


async def test_audio_failure_and_retry_do_not_duplicate_turns():
    provider = FakeProvider()
    provider.tts_error = True
    engine, events = make_engine(provider)
    await submit(engine, type="turn", request_id=1, text="Hello")
    assert events[-1]["type"] == "audio_error"
    assert len(engine.session.turns) == 1
    provider.tts_error = False
    await submit(engine, type="retry_audio", request_id=2)
    assert events[-1]["type"] == "audio"
    assert len(engine.session.turns) == 1
    await engine.handle(ClientMessage(type="played", request_id=2, latency_ms=200))
    assert engine.session.metrics()["latency_samples"] == 0


async def test_audio_retry_never_replaces_original_pipeline_latency():
    engine, _ = make_engine()
    await submit(engine, type="turn", request_id=1, text="Hello")
    await engine.handle(ClientMessage(type="played", request_id=1, latency_ms=7000))
    await submit(engine, type="retry_audio", request_id=2)
    await engine.handle(ClientMessage(type="played", request_id=2, latency_ms=800))
    assert engine.session.metrics()["average_latency_ms"] == 7000


@pytest.mark.parametrize("data", [
    {"text": "   "}, {"audio": "invalid!"},
    {"audio": "YQ==", "mime": "text/html"}, {"audio": "YQ==", "text": "both"},
])
async def test_invalid_input_never_calls_tutor(data):
    provider = FakeProvider()
    engine, events = make_engine(provider)
    await submit(engine, type="turn", request_id=1, **data)
    assert events[-1]["type"] == "error"
    assert provider.reply_calls == []


async def test_topic_change_retains_memory_and_reset_clears_it():
    engine, _ = make_engine()
    await submit(engine, type="turn", request_id=1, text="My name is Asha.")
    await submit(engine, type="topic", request_id=2, topic="Ordering food")
    assert engine.session.topic == "Ordering food"
    assert engine.session.context()[0]["content"] == "My name is Asha."
    await engine.handle(ClientMessage(type="reset", request_id=3))
    assert engine.session.context() == []
    assert engine.session.level == "Beginner"


async def test_summary_uses_recorded_corrections():
    provider = FakeProvider()
    provider.response = reply("struggling", Correction(original="I did a mistake", corrected="I made a mistake",
                                                       explanation_hi="यहाँ made इस्तेमाल करें।"))
    engine, events = make_engine(provider)
    await submit(engine, type="turn", request_id=1, text="I did a mistake")
    await submit(engine, type="summary", request_id=2)
    summary = events[-1]
    assert summary["type"] == "summary"
    assert len(summary["summary"]["practice"]) == 3
    assert summary["corrections"][0]["original"] == "I did a mistake"


async def test_duplicate_request_is_ignored_and_empty_summary_is_actionable():
    engine, events = make_engine()
    await submit(engine, type="summary", request_id=1)
    assert "conversation first" in events[-1]["message"]
    await submit(engine, type="turn", request_id=2, text="Hello")
    await submit(engine, type="turn", request_id=2, text="Duplicate")
    assert len(engine.session.turns) == 1


async def test_disconnect_cancels_pending_work():
    started = asyncio.Event()

    class Slow(FakeProvider):
        async def reply(self, session, text):
            started.set()
            await asyncio.Event().wait()

    engine, _ = make_engine(Slow())
    await engine.handle(ClientMessage(type="turn", request_id=1, text="Hello"))
    await started.wait()
    await engine.close()
    assert not engine.session.turns


async def test_cancel_ack_has_no_ui_status():
    engine, events = make_engine()
    await engine.handle(ClientMessage(type="cancel", request_id=1))
    assert events == [{"type": "cancelled", "request_id": 1}]


@pytest.mark.parametrize("retry", [False, True])
async def test_outer_speech_timeout_marks_audio_unavailable_and_allows_retry(monkeypatch, retry):
    import tutor.engine as module

    provider = FakeProvider()
    engine, events = make_engine(provider)
    if retry:
        await submit(engine, type="turn", request_id=1, text="Hello")

    async def stalled_speech(text):
        await asyncio.Event().wait()

    original_speak = provider.speak
    provider.speak = stalled_speech
    monkeypatch.setattr(module, "REQUEST_TIMEOUT_SECONDS", 0.01)
    await submit(engine, type="retry_audio" if retry else "turn", request_id=2, text="Hello")
    assert events[-1]["type"] == "audio_error"
    assert "timed out" in events[-1]["message"]
    assert engine.session.turns[-1].audio_status == "audio unavailable; text was displayed"
    provider.speak = original_speak
    await submit(engine, type="retry_audio", request_id=3)
    assert events[-1]["type"] == "audio"
    assert len(engine.session.turns) == 1


async def test_topic_is_not_a_learner_answer_or_proficiency_signal(monkeypatch):
    import tutor.engine as module
    provider = FakeProvider()
    provider.response = reply("successful", Correction(original="fake", corrected="fake", explanation_hi="fake"))
    engine, events = make_engine(provider)
    engine.session.successes = 2
    monkeypatch.setattr(module, "MAX_TURNS", 1)
    await submit(engine, type="topic", request_id=1, topic="Ordering food")
    assert not any(e["type"] == "transcript" for e in events)
    assert engine.session.metrics()["turns"] == 0
    assert engine.session.corrections() == []
    assert engine.session.successes == 2
    assert engine.session.level == "Beginner"
    await submit(engine, type="turn", request_id=2, text="A learner answer")
    assert engine.session.metrics()["turns"] == 1
    await submit(engine, type="topic", request_id=3, topic="Job interview")
    assert events[-1]["type"] == "audio"
    await submit(engine, type="turn", request_id=4, text="Beyond the limit")
    assert events[-1]["type"] == "error"


def test_topic_history_bounded_without_removing_learner_memory():
    from tutor.state import MAX_TOPIC_EVENTS
    session = Session(request_id=1)
    session.commit(1, "My name is Asha", reply())
    for i in range(MAX_TOPIC_EVENTS + 5):
        session.commit(1, f"topic {i}", reply(), is_topic=True)
    assert len(session.turns) == MAX_TOPIC_EVENTS + 1
    assert session.context()[0]["content"] == "My name is Asha"
    assert session.turns[1].learner == "topic 5"
    assert session.learner_turn_count == 1

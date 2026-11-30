import base64
import io
import json
import wave

import httpx
import pytest

from tutor.models import TutorReply
from tutor.provider import GoogleProvider, ProviderError, Settings


def envelope(parts):
    return {"status": "completed", "steps": [{"type": "model_output", "content": parts}]}


async def mocked_provider(handler):
    provider = GoogleProvider(Settings(gemini_api_key="test-only", _env_file=None))
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(base_url="https://example.test/", transport=httpx.MockTransport(handler))
    return provider


async def test_google_transcription_sends_original_audio_and_no_server_storage():
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/interactions"
        assert body["store"] is False
        assert body["model"] == "gemini-3.5-flash-lite"
        assert base64.b64decode(body["input"][0]["data"]) == b"recording"
        assert body["input"][0]["mime_type"] == "audio/webm"
        assert "Preserve grammar mistakes" in body["system_instruction"]
        return httpx.Response(200, json=envelope([{"type": "text", "text": "Yesterday I go."}]))

    provider = await mocked_provider(handler)
    try:
        assert await provider.transcribe(b"recording", "audio/webm") == "Yesterday I go."
    finally:
        await provider.close()


async def test_structured_output_schema_and_history():
    expected = {"spoken_reply": "Tell me more.", "correction": None, "learner_signal": "neutral", "evidence": "Hindi question"}
    def handler(request):
        body = json.loads(request.content)
        assert body["response_format"]["mime_type"] == "application/json"
        assert body["response_format"]["schema"]["additionalProperties"] is False
        assert json.loads(body["input"])[0]["content"] == "मेरा नाम आशा है।"
        return httpx.Response(200, json=envelope([{"type": "text", "text": json.dumps(expected)}]))

    provider = await mocked_provider(handler)
    try:
        result = await provider.structured("Tutor instructions", [{"role": "user", "content": "मेरा नाम आशा है।"}], TutorReply)
        assert result.model_dump() == expected
    finally:
        await provider.close()


async def test_google_tts_returns_playable_wav_and_separate_style_metadata():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\0\0" * 240)
    audio = buffer.getvalue()

    def handler(request):
        body = json.loads(request.content)
        assert body["model"] == "gemini-3.8-flash-lite-tts"
        assert body["input"][0]["content"][0]["text"] == "Hello नमस्ते"
        assert body["input"][0]["content"][0]["annotations"][0]["type"] == "speech_metadata"
        assert body["generation_config"]["speech_config"] == [{"voice": "Kore"}]
        return httpx.Response(200, json=envelope([{"type": "audio", "data": base64.b64encode(audio).decode()}]))

    provider = await mocked_provider(handler)
    try:
        assert await provider.speak("Hello नमस्ते") == audio
        assert provider.audio_mime == "audio/wav"
    finally:
        await provider.close()


@pytest.mark.parametrize("body", [
    {"status": "failed", "error": "private detail"},
    {"status": "completed", "steps": []},
    envelope([{"type": "audio", "data": "not-base64"}]),
    envelope([{"type": "audio", "data": "YWJj"}]),
])
async def test_invalid_audio_or_blocked_generation_is_actionable(body):
    provider = await mocked_provider(lambda request: httpx.Response(200, json=body))
    try:
        with pytest.raises(ProviderError) as exc:
            await provider.speak("Hello")
        assert "private detail" not in str(exc.value)
    finally:
        await provider.close()


async def test_empty_transcript_does_not_invent_speech():
    provider = await mocked_provider(lambda request: httpx.Response(200, json=envelope([])))
    try:
        with pytest.raises(ProviderError, match="No speech"):
            await provider.transcribe(b"silence", "audio/wav")
    finally:
        await provider.close()


async def test_missing_key_fails_before_network():
    provider = GoogleProvider(Settings(gemini_api_key="", _env_file=None))
    try:
        with pytest.raises(ProviderError, match="GEMINI_API_KEY"):
            await provider.speak("Hello")
    finally:
        await provider.close()


@pytest.mark.parametrize("code, message", [(401, "rejected"), (429, "quota"), (500, "unavailable"), (404, "model")])
async def test_api_failures_have_safe_messages(code, message):
    provider = GoogleProvider(Settings(gemini_api_key="test-only", _env_file=None))
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(base_url="https://example.test/", transport=httpx.MockTransport(
        lambda request: httpx.Response(code, json={"error": "sensitive upstream content"})))
    try:
        with pytest.raises(ProviderError, match=message) as error:
            await provider.speak("Hello")
        assert "sensitive" not in str(error.value)
    finally:
        await provider.close()


async def test_malformed_structured_response_and_timeout():
    provider = GoogleProvider(Settings(gemini_api_key="test-only", _env_file=None))
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(base_url="https://example.test/", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": "{}"}]}]})))
    try:
        with pytest.raises(ProviderError, match="incomplete"):
            await provider.structured("test", [], TutorReply)
    finally:
        await provider.close()

    def timeout(request):
        raise httpx.ReadTimeout("test")

    provider.client = httpx.AsyncClient(base_url="https://example.test/", transport=httpx.MockTransport(timeout))
    try:
        with pytest.raises(ProviderError, match="timed out"):
            await provider.speak("Hello")
    finally:
        await provider.close()

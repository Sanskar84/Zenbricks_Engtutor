"""Check Google credentials/model metadata; --live also uses generation quota."""

import argparse
import asyncio
from urllib.parse import quote

from tutor.provider import GoogleProvider, ProviderError, Settings
from tutor.state import Session


async def check(live: bool = False) -> int:
    settings = Settings()
    provider = GoogleProvider(settings)
    try:
        if not provider.configured:
            print("Setup needed: create an AI Studio key and set GEMINI_API_KEY in .env.")
            print("Instructions: GOOGLE_SETUP.md")
            return 1
        print("Gemini key is present (value hidden). Checking model metadata…")
        for model in dict.fromkeys((settings.stt_model, settings.llm_model, settings.tts_model)):
            await provider.request("GET", f"models/{quote(model, safe='')}")
            print(f"Model metadata available: {model}")
        print("Metadata checks passed. This does not verify generation quota or live voice quality.")
        if live:
            print("Running synthetic speech → transcription → tutor checks. This uses API quota.")
            audio = await provider.speak("Hello. I am learning English. नमस्ते।")
            text = await provider.transcribe(audio, provider.audio_mime)
            reply = await provider.reply(Session(), text)
            print(f"Voice: {len(audio)} WAV bytes; transcription: {len(text)} characters; tutor JSON: valid.")
            print(f"Tutor response: {reply.spoken_reply}")
            print("Live pipeline passed. Test real learner recordings and interruptions in the browser next.")
        return 0
    except ProviderError as exc:
        print(f"Setup check failed: {exc}")
        return 1
    finally:
        await provider.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Generate synthetic audio and a tutor reply (uses API quota).")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(check(args.live)))

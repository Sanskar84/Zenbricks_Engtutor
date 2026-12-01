# English Practice — English, one conversation at a time

English Practice is a voice-based English tutor for Hindi-speaking adult learners.
Speak English, Hindi, or Hinglish to the tutor.
The tutor replies aloud, explains mistakes in Hindi, adjusts difficulty, and creates written practice notes.

## Run locally

You need **Python 3.11+**, a Google AI Studio Gemini API key with model quota, an internet connection, and a browser with a microphone.
Google Chrome on localhost is the recommended browser.
Read [Google setup instructions](GOOGLE_SETUP.md) to configure the free tier.

```bash
cd Zenbricks_Engtutor
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
cp .env.example .env
# Edit .env and set GEMINI_API_KEY. Do not put the key in the browser or commit it.
python check_setup.py
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --ws-max-size 11300000
```

You can also use `uv`:

```bash
uv venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.lock
```

Open <http://127.0.0.1:8000>.
Stop and restart the server after you change `.env`.
The interface loads without a key, but it disables AI actions until you add a key.
The application has **no fake or demo response mode**.

1. Select a topic or select **Let's get started**.
2. Select **Tap to speak**, allow microphone access, and select **Send recording** when you finish.
3. The tutor replies aloud and shows the transcript. Useful corrections appear in learning notes.
4. Select **Stop**, start a new recording, type a question, or select a new topic to interrupt.
5. Select **Finish & review** and download the practice notes before you close or refresh the page.

If the browser blocks autoplay, select **Play tutor response**.
If voice generation fails, the text reply stays visible.
Select **Retry voice** to generate the audio again without duplicating the turn.

## Architecture and decisions

```mermaid
flowchart TB
    subgraph Browser["Browser (static/app.js)"]
        Input["Mic / Text / Topic"]
        Stop["Stop or New Action (stops audio, bumps request_id)"]
        Player["WAV Playback and Latency Timer"]
    end

    subgraph Backend["FastAPI Server (app.py + tutor/)"]
        WS["WebSocket /ws (Origin and size checks)"]
        Engine["Engine (cancels prior asyncio.Task)"]
        Guard{"rid == session.request_id?"}
        Session["Session State (40 turns, streaks, corrections)"]
        Drop["Discard stale output"]
    end

    subgraph Gemini["Gemini Interactions API (v1beta, store=false)"]
        STT["STT: gemini-3.5-flash-lite"]
        LLM["LLM and Summary: gemini-3.5-flash-lite (JSON Schema)"]
        TTS["TTS: gemini-3.8-flash-lite-tts (Kore to WAV)"]
    end

    Input -->|"turn / topic / summary"| WS
    Stop -->|"cancel (new rid)"| WS
    WS --> Engine
    Engine -->|"audio"| STT
    STT -->|"verbatim transcript"| Engine
    Session -.->|"history + audio status"| Engine
    Engine -->|"context + user input"| LLM
    LLM -->|"TutorReply JSON"| Guard
    Engine -->|"spoken_reply"| TTS
    TTS -->|"validated WAV"| Guard
    Guard -->|"no"| Drop
    Guard -->|"yes"| Session
    Guard -->|"yes (reply, audio, metrics)"| WS
    WS --> Player
    Player -->|"played + latency_ms"| WS
```

- **Python backend:** FastAPI handles requests and uses async HTTPX calls. Each WebSocket connection owns a separate session, request counter, task set, correction list, and proficiency estimate. Learners do not share memory.
- **Plain browser UI:** The UI uses plain HTML, CSS, and JavaScript without a build tool. Direct browser audio control stops playback immediately. We chose this custom UI instead of Gradio for that control.
- **Google-only backend (compared with local models):** Local open-source models ran too slowly on CPU without a GPU. The hosted Google Gemini Developer API (Interactions API, `store=false`) gives free-tier access under one `GEMINI_API_KEY`. It processes requests quickly and handles Hindi, Hinglish, and English well.
- **STT:** `gemini-3.5-flash-lite` transcribes the audio input. The system prompt instructs the model to keep Hindi, Hinglish, English, and learner mistakes unchanged. This uses prompted transcription rather than Google Cloud Speech-to-Text.
- **LLM:** `gemini-3.5-flash-lite` returns JSON validated by JSON Schema and Pydantic. One call produces the spoken reply, an optional correction, a learner signal, and short evidence.
- **TTS:** `gemini-3.8-flash-lite-tts` uses the `Kore` voice. The request sends speech style separately from the spoken text. The backend checks the WAV header and frame count before playback.
- **Cost:** Both selected models offer free-tier access, subject to project quotas and account eligibility. Each voice turn sends three API requests. Projects with billing enabled can incur charges.
- **Provider configuration:** Environment variables set the API key, model IDs, voice, and timeout. `tutor/provider.py` isolates all external API calls. The server does not log keys, raw audio, or transcript text.
- **Memory:** Each session keeps full history up to 40 learner answers. Topic selections act as session events. They keep context and create an opening question without adding a learner bubble, using the answer limit, or changing proficiency. Topic changes keep relevant history, and a reset clears the session. Reloading or closing the tab clears the session by design. The session keeps only the latest 20 topic-opening events so history stays bounded without dropping learner answers.
- **Adaptive difficulty:** Every session starts at Beginner. Three consecutive `successful` English answers raise the level by one step. Two consecutive `struggling` answers lower it by one step. A `neutral` signal resets both streaks. Hindi use alone counts as `neutral`. The next prompt uses the new level. The tutor simplifies immediately when the learner shows confusion. Level changes and evidence appear in the UI as an indicative estimate, not a formal CEFR score.
- **Summary:** The LLM writes a brief overview, three specific practice activities, and a cautious progress note. Corrections come directly from stored turn data.

### Interruption and stale-response prevention

The browser increases its `request_id` before every new command.
It stops audio playback and discards any active recording.
The backend WebSocket receive loop stays active while STT, LLM, and TTS run in a separate `asyncio` task.
Each new command cancels the previous task.

Task cancellation is best effort because the API provider can still finish a request already sent.
Before the backend updates session memory or sends data to the browser, it checks that the response `request_id` matches the active session `request_id`.
The browser also ignores messages, playback events, and recording callbacks from older IDs.
Tests verify this behavior with a fake provider that ignores cancellation.

If a reply already appears in the chat, the session keeps it and marks its audio as interrupted until playback finishes.
The next LLM call receives this status so it does not assume the learner heard the full explanation.
Stale replies that never reached the UI do not enter session memory.

This design uses **push-to-talk with explicit interruption**.
It does not implement automatic voice activity detection, full-duplex barge-in, or token and audio streaming.
It handles topic changes and question changes reliably without claiming those features.

### Reliability and boundaries

- Each API call times out after 35 seconds by default. A full operation times out after 110 seconds.
- The UI shows clear error messages for missing audio, unsupported formats, invalid JSON, and empty transcripts. It also handles refusals, schema errors, quota or key failures, and TTS errors.
- Recordings stop automatically after 60 seconds. Audio payloads cannot exceed 8 MiB, and text inputs cannot exceed 2,000 characters.
- The backend does not retry failed requests automatically. This prevents duplicate requests and unexpected quota use.
- The server keeps audio in memory and sends it to Google without writing it to disk. Session text also goes to Google for replies and summaries, under Google provider terms.
- Bind the server to `127.0.0.1` for local use. This build has no login, global rate limit, or database, so do not expose it to the public internet. WebSocket connections check the `Origin` header against the host. Remote microphone access requires HTTPS.
- The UI uses Google Fonts with local system font fallbacks.

## Tests and evaluation

```bash
source .venv/bin/activate
python -m pytest -q
node --test tests/ui.test.cjs
```

Automated tests use fake providers only inside tests, never in the live application.
Backend tests check 10-turn memory, session isolation, level adaptation, and cancellation during LLM and TTS calls. They also test late uncancellable replies, summary corrections, audio retries, latency metrics, invalid inputs, API errors, timeouts, origin checks, and resets.
Frontend tests use a lightweight DOM and media mock to check onboarding reset, cancel status handling, retry controls, and delayed recording stops.
Automated tests do not replace live microphone and browser tests.

The backend sends conversation history as JSON role and content records inside one Gemini input, with tutor instructions in `system_instruction`.
We chose this format in the application layer.
It is not required by `store=false` and differs from native role-separated history.

The browser starts the latency timer when recording stops or when the learner submits text.
It stops the timer at the first `playing` audio event.
The session records the sample only after playback completes.
Interrupted turns, failed audio, topic openings, and voice-retry calls are excluded.
Manual autoplay click delays remain included, so the UI shows the **mean latency of completed audio samples**.

### Evaluation results

- **End-to-end API smoke check (December 1, 2026):** Passed with `python check_setup.py --live` (synthetic TTS generation, STT transcription, and structured tutor reply).
- **Scripted learner trials:** **5 / 5** required learner cases passed in the live voice demo. These covered grammar, word choice, Hinglish, confusion, and topic change or interruption.
- **Measured playback-start latency (MacBook Pro M3 Pro, Google Chrome, ~100 Mbps Wi-Fi):** Session 1 averaged **6.2s** across 7 completed samples out of 9 exchanges (2 interrupted turns excluded). Session 2 averaged **6.6s** across 5 completed samples (**~6.4s** weighted mean across 12 samples). Read [`EVALUATION.md`](EVALUATION.md) for full details.

## Future scope

- **Multi-provider benchmarking and fallback LLMs:** Test other STT (`gemini-3.5-transcribe`, Whisper variants, Deepgram), LLM, and TTS models for latency, Hindi accuracy, cost, and quota limits. Add automatic fallback providers if the primary LLM, STT, or TTS service is unreachable, times out, or hits `429`.
- **Background noise handling:** Add audio denoising (WebRTC or RNNoise, high-pass filters, or Silero VAD). Add signal-to-noise checks so noisy rooms ask the learner to repeat instead of making false transcripts.
- **Automatic pause detection:** Add client-side `AudioContext` and `AnalyserNode` silence detection (1.5s to 1.8s pause after speech starts). Learners will not need to tap **Send recording** each turn. Keep manual send and **Stop** buttons for noisy rooms.
- **Latency reduction (from the measured ~6.4s baseline):**
  - *Collapse the three sequential calls:* Combine STT and LLM into one audio turn that returns transcript and reply together. Or move to the **Gemini Live API** (`gemini-3.8-live`) over WebSockets.
  - *Stream text and audio chunks:* Stream LLM tokens and generate sentence audio as `audio/l16` PCM chunks. Play chunks with the Web Audio API instead of waiting for a full WAV file.
  - *Separate voice from structured notes:* Speak the reply first. Generate Hindi correction notes and proficiency metadata in parallel so extra JSON output does not delay audio start.
  - *Reduce payload and prompt size:* Send binary WebSocket frames instead of base64 JSON (~33% overhead). Trim silence before upload, and compress long histories near 40 turns.
- **Learner playback and script options:** Add `0.85x` and `1.0x` playback speed controls for beginners. Add a toggle between Devanagari (`हिंदी`) and Romanized Hinglish explanations.
- **Pronunciation and acoustic feedback:** Analyze spoken audio directly for pronunciation, stress, and fluency cues alongside text corrections.
- **Full database setup and spaced repetition:** Replace in-memory sessions with a database setup (SQLite or Postgres), user login, and saved sessions. Keep full transcripts, vocabulary gaps, past corrections, and proficiency history across visits.
- **Automated audio tests and deployment hardening:** Add fixed audio-clip tests to catch latency or accuracy regressions. Add rate limits and HTTPS before public deployment.

## AI assistance disclosure

We built this project with OpenAI Codex and Antigravity for implementation, automated tests, architecture review, and documentation.

## References

- [Google key configuration](https://ai.google.dev/gemini-api/docs/api-key)
- [Gemini audio input](https://ai.google.dev/gemini-api/docs/audio)
- [Structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)
- [Gemini speech generation](https://ai.google.dev/gemini-api/docs/speech-generation)
- [Pricing and free-tier availability](https://ai.google.dev/gemini-api/docs/pricing)

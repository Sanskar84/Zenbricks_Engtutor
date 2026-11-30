# English Practice — English, one conversation at a time

A voice-based English tutor for Hindi-speaking learners, built for the ZenBricks assignment.
Speak English, Hindi, or Hinglish; get a short spoken response, useful corrections explained
in Hindi, adaptive prompts, and written practice notes.

## Run locally

Requires **Python 3.11+**, a Google AI Studio Gemini API key with access/quota for the selected models,
an internet connection, and a browser with microphone support. Chrome on localhost is a
good starting point. See [Google setup instructions](GOOGLE_SETUP.md) for the free-tier configuration.

```bash
cd zenbricks-tutor
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
cp .env.example .env
# Edit .env and set GEMINI_API_KEY. Never put the key in the browser or commit it.
python check_setup.py
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --ws-max-size 11300000
```

Alternatively, with uv: `uv venv --python 3.12`, then
`uv pip install --python .venv/bin/python -r requirements.lock`.

Open <http://127.0.0.1:8000>. After changing `.env`, stop and restart the server.
The interface loads without a key, but clearly disables AI interaction until configured.
There is **no fake/demo response mode** in the application.

1. Choose a topic or select **Let's get started**.
2. Select **Tap to speak**, grant microphone access, and select **Send recording** when done.
3. The tutor replies aloud and displays the transcript. Meaningful corrections appear in learning notes.
4. Select **Stop**, start a new recording, type another question, or choose a topic to interrupt.
5. Select **Finish & review** and download the practice notes before closing or refreshing.

If autoplay is blocked, select **Play tutor response**. If TTS fails, the written answer remains
available and **Retry voice** generates audio again without duplicating the conversation.

## Architecture and decisions

```text
Browser: MediaRecorder → base64 audio over one WebSocket
       ↓
Python/FastAPI: per-connection Engine + Session
       ↓
STT → verbatim transcript → LLM + conversation history → validated tutor reply
                                                        ↓
                                               TTS → WAV → browser playback
```

- **Python backend:** FastAPI + async HTTPX calls. Each WebSocket owns a separate session,
  request counter, tasks, correction history, and proficiency estimate. No shared learner memory.
- **Plain browser UI:** no frontend build tool. Browser audio control makes stopping playback
  immediate. This is why a custom UI was chosen over the initially considered Gradio interface.
- **Google-only backend:** one AI Studio `GEMINI_API_KEY` for all requests using the
  Gemini Interactions API. `store=false` keeps conversation state in our own session.
- **STT:** `gemini-3.5-flash-lite` audio understanding with instructions to preserve original
  Hindi/Hinglish/English and mistakes. This is prompted transcription, not Google's separate
  Cloud Speech-to-Text service. Validate fidelity on real recordings.
- **LLM:** `gemini-3.5-flash-lite` with JSON Schema and Pydantic validation. One call produces
  the reply, optional correction, learning signal and evidence.
- **TTS:** `gemini-3.8-flash-lite-tts`, voice `Kore`. Speech style is supplied separately from
  the exact spoken text; returned WAV is checked before playback. There is no OpenAI dependency.
- **Cost:** both selected models currently list free-tier access, subject to project/model
  quotas and eligibility. A voice turn makes three requests. Billing-enabled projects may incur
  charges. Free-tier data may be used to improve Google's products; see `GOOGLE_SETUP.md`.
- **Provider configuration:** models, voice, key, and timeout are environment settings; services
  are isolated in `tutor/provider.py`. No keys, raw recordings, or transcript contents are logged.
- **Memory:** full history with a limit of 40 learner answers. Topic selections are session
  events: they preserve context and generate an opening question without creating a learner
  bubble, consuming the answer limit, or affecting proficiency. A topic change preserves relevant
  history; an explicit reset clears it. Reloading/disconnecting loses the session by design.
  Only the latest 20 topic-opening events are retained, keeping total history bounded without
  dropping learner answers.
- **Adaptive difficulty:** start at Beginner. Three consecutive successful English answers
  increase the level by one; two consecutive struggling answers lower it by one. Neutral
  signals break the streaks. Hindi use alone is neutral. The next prompt uses the updated
  level. Explicit confusion is addressed immediately by the tutor, regardless of the counter.
  Level changes and evidence appear in the UI. This is an estimate, not a CEFR certification.
- **Summary:** the LLM provides an overview, exactly three practice activities, and cautious
  progress assessment. Corrections come directly from recorded turn data, not regenerated claims.

### Interruption and stale-response prevention

The browser increments its request ID before every new command, stops local playback, and
discards a pending recording if appropriate. The backend receive loop remains active while
STT/LLM/TTS run in a separate asyncio task. Each new command cancels the prior task.

Cancellation is best effort: the upstream provider may already have processed a paid request.
Every result is also checked against the current ID before it can update memory or be sent.
The browser ignores events from older IDs, including delayed playback and recording callbacks.
Tests cover a provider that deliberately ignores cancellation and still returns an old result.

A reply already displayed is retained, but its audio is marked interrupted unless playback
completion was acknowledged. That annotation is passed to the next LLM call so it does not
assume the entire explanation was heard. Not-yet-displayed stale replies never enter memory.

This is **push-to-talk with explicit interruption**, not automatic voice activity detection,
full-duplex barge-in, or token/audio streaming. It handles the assignment's topic-change and
question-change cases without claiming those advanced capabilities.

### Reliability and boundaries

- Individual API calls time out after 35 seconds by default; a full operation has a 110-second cap.
- Missing audio, unsupported formats, invalid payloads, blank transcripts, refusals, malformed
  structured replies, API quota/authentication failures, and TTS failures have visible messages.
- Recordings stop after 60 seconds; audio payloads are capped at 8 MiB and text at 2,000 characters.
- Requests are not automatically retried, preventing unexpected duplicate billed calls.
- Audio is kept in memory, sent to Google, and not written to disk by this app. Session text is
  also sent to Google for conversation/summary. Provider retention terms apply.
- Bind to localhost. This assignment build has no login, global rate limiting, or persistent
  storage and should not be exposed publicly without those controls. WebSocket origins are
  checked against the serving host. For remote microphone use, HTTPS is required.
- The page uses Google Fonts with local system-font fallbacks.

## Tests and evaluation

```bash
source .venv/bin/activate
python -m pytest -q
node --test tests/ui.test.cjs
```

Automated tests use fakes **only inside tests**, never as the product's conversation engine.
They cover 10-turn memory, session isolation, adaptation, cancellation during generation/TTS,
late uncancellable responses, corrections in summaries, audio retries, latency accounting,
malformed inputs, API failures/timeouts, WebSocket behavior, origin checks, and reset/disconnect.
Frontend callback tests use a small DOM/media test harness to cover restored onboarding,
cancel acknowledgements, retry visibility, and the delayed recording-stop race. They do not
replace real microphone/browser tests.

Conversation history is intentionally serialized as ordered role/content JSON in one Gemini
input, with tutor instructions passed separately. This is an application design choice, not a
requirement of `store=false`, and is not equivalent to native role-separated model history.

The browser's latency timer starts at recording completion (or typed request submission)
and stops at the first audio `playing` event. A sample is committed after playback completes;
interrupted/failed audio is excluded, as are topic openings and TTS-only retries. Manual autoplay approval delays
are included. The displayed mean is therefore a **completed-playback sample mean**, not a
claim about all requests. For the assignment, run voice-only trials with autoplay enabled,
record failures separately, and report the machine, browser, sample count, and network conditions.

**Live AI smoke check passed on December 1, 2026:** Gemini generated synthetic speech,
transcribed it, and returned a valid tutor response. This verifies the configured API pipeline,
not real microphone quality, learner-case accuracy, or voice latency. Complete the five scripted
learner cases and record voice-only latency in `EVALUATION.md` before submission.

## Demo and submission

Suggested 3–5 minute recording:

1. Explain English Practice’s purpose and start a real conversation (20 seconds).
2. Say “Yesterday I go to office” and show the Hindi correction (40 seconds).
3. Use a Hinglish sentence and request a simpler explanation (40 seconds).
4. Give several successful English answers; show a level change and harder next prompt (45 seconds).
5. Interrupt during processing/playback and change the topic to ordering food (35 seconds).
6. Show the written summary, then explain request IDs, async cancellation, and future improvements (60 seconds).

Also run at least one 10-turn session separately. Add your repository URL, actual evaluation
results, and video URL to the submission. Deadline in the supplied brief: December 1, 2026,
11:59 PM IST. No repository has been published or video recorded by this implementation.

**AI assistance disclosure:** Built with OpenAI Codex for implementation, automated tests,
documentation, and review. The submitter should read, run, and be able to explain/debug the code.

## References

- [Google key configuration](https://ai.google.dev/gemini-api/docs/api-key)
- [Gemini audio input](https://ai.google.dev/gemini-api/docs/audio)
- [Structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)
- [Gemini speech generation](https://ai.google.dev/gemini-api/docs/speech-generation)
- [Pricing and free-tier availability](https://ai.google.dev/gemini-api/docs/pricing)

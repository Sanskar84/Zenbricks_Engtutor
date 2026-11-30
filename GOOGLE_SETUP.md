# Connect English Practice to Google Gemini

English Practice now uses the **Gemini Developer API through Google AI Studio**. One key covers
audio transcription, the tutor, summaries, and text-to-speech. You do not need to enable
separate Google Cloud Speech-to-Text, Cloud Text-to-Speech, or Vertex AI services for this build.

## 1. Create your key

1. Open [Google AI Studio API keys](https://aistudio.google.com/apikey) and sign in yourself.
2. Complete any eligibility/terms prompts yourself, then choose **Create API key**.
3. Select or create a project for this assignment. Keep it on the **Free** tier if your aim
   is zero charges. Do not enable billing or choose a billing-enabled project inadvertently.
4. Copy the key into your local `.env` file as shown below. Do not paste it into chat or commit it.
   New AI Studio keys use Google's current restricted authorization-key flow by default.
   A web-referrer restriction is inappropriate for this server-side Python app.

Google determines account, region, project and model eligibility. If your account cannot use
the free tier, this app cannot bypass that requirement. Creating a key alone does not guarantee quota.

## 2. Edit the already-created local file

File: `zenbricks-tutor/.env`. Replace the empty `GEMINI_API_KEY=` value:

```dotenv
GEMINI_API_KEY=your_key_here
STT_MODEL=gemini-3.5-flash-lite
LLM_MODEL=gemini-3.5-flash-lite
TTS_MODEL=gemini-3.8-flash-lite-tts
TTS_VOICE=Kore
API_TIMEOUT_SECONDS=35
```

An old `OPENAI_API_KEY` entry can be removed; this build does not read or use it.
No additional Python dependency or Google service-account JSON file is required.

## 3. Check the connection and start

From the project directory:

```bash
source .venv/bin/activate
python check_setup.py
```

This verifies key authentication and retrieval of the selected models' metadata. It does not
generate content and does not prove generation quota. For an actual synthetic pipeline check:

```bash
python check_setup.py --live
```

The live check generates a brief greeting, transcribes it, and asks for a tutor response.
It uses quota and may incur charges if your selected project has billing enabled. It does not
send personal recordings. It does not replace real learner accuracy tests.

Stop the existing server with Ctrl+C in its terminal, then run:

```bash
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --ws-max-size 11300000
```

Reload <http://127.0.0.1:8000>. “Setup needed” should become “Connected” when a nonempty key
is loaded. That badge indicates local configuration; the checker/live request verifies access.
Start with a typed “Hello”, then allow microphone access and test a short recording.

## Costs and free-tier limits

As checked on November 29, 2026, Google's pricing table lists free-tier input and output for
`gemini-3.5-flash-lite` and `gemini-3.8-flash-lite-tts`. Free does **not** mean unlimited.
Check your actual project's limits in AI Studio; quotas can vary by model and account.

- A spoken turn uses two Flash-Lite requests (transcription + tutor) and one TTS request.
- A typed turn uses one tutor request and one TTS request.
- A summary uses one tutor-model request; Retry voice uses one TTS request.
- Rate limits apply at project level; creating another key in the same project is not a quota fix.
- On HTTP 429 the app shows a quota message and does not automatically retry or switch providers.
- Free-tier submitted content may be used to improve Google's products. Use fictional practice
  details for testing. `store=false` disables Interactions conversation storage; it does not
  override Google's service-level data terms.
- If you later enable paid usage, review the live pricing page first. Budget alerts are not a
  guaranteed spending cap. The app does not enroll you in billing or enforce a monetary cap.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Setup needed | `GEMINI_API_KEY` is nonempty in `.env`; restart the server after editing. |
| 400 / key rejected | Copy the exact AI Studio key, avoid placeholder text, and check model settings. |
| 403 / access denied | AI Studio project, region eligibility, API enabled status and key restrictions. |
| 404 / model unavailable | Model ID and account access; check Google’s model catalog rather than substituting an OpenAI model. |
| 429 / quota reached | Current model limits, quota reset and project tier in AI Studio. A zero quota may mean no free access. |
| Text works, voice fails | TTS model's separate availability/quota; use Retry voice after quota recovers. |
| Port 8000 already in use | Stop the existing tutor server before starting another. |
| Microphone fails | Use localhost/HTTPS and grant browser permission; Chrome's WebM recording is the primary path. |

Official references:
- [Key setup](https://ai.google.dev/gemini-api/docs/api-key)
- [Pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
- [Audio input](https://ai.google.dev/gemini-api/docs/audio)
- [Speech output](https://ai.google.dev/gemini-api/docs/speech-generation)

# Connect English Practice to Google Gemini

English Practice uses the **Gemini Developer API through Google AI Studio**.
One API key covers audio transcription, tutor replies, summaries, and text-to-speech.
You do not need Google Cloud Speech-to-Text, Cloud Text-to-Speech, or Vertex AI.

## 1. Create your key

1. Open [Google AI Studio API keys](https://aistudio.google.com/apikey) and sign in.
2. Accept any account or terms prompts, then select **Create API key**.
3. Select or create a project for this app. Keep the project on the **Free** tier for zero charges. Do not attach billing unless you want paid usage.
4. Copy the key into your local `.env` file. Never paste the key in chat or commit it to Git. New keys use Google's restricted authorization flow by default. Do not add a web-referrer restriction, because the Python server sends requests from the backend.

Google controls account, region, project, and model access.
If your account cannot use the free tier, this app cannot override that limit.
Creating a key alone does not guarantee model quota.

## 2. Edit the local .env file

Open `Zenbricks_Engtutor/.env` and set your `GEMINI_API_KEY` value:

```dotenv
GEMINI_API_KEY=your_key_here
STT_MODEL=gemini-3.5-flash-lite
LLM_MODEL=gemini-3.5-flash-lite
TTS_MODEL=gemini-3.8-flash-lite-tts
TTS_VOICE=Kore
API_TIMEOUT_SECONDS=35
```

You can remove any old `OPENAI_API_KEY` entry, because this build does not read it.
No extra Python package or service-account JSON file is needed.

## 3. Check the connection and start

Run these commands from the `Zenbricks_Engtutor` folder:

```bash
source .venv/bin/activate
python check_setup.py
```

This command checks key authentication and reads metadata for the configured models.
It does not generate content or prove generation quota.
Run a synthetic pipeline check with:

```bash
python check_setup.py --live
```

The live check creates a short greeting, transcribes it, and requests a tutor reply.
It uses API quota and can incur charges if your project has billing enabled.
It does not send personal audio and does not replace real learner testing.

Stop any running server with `Ctrl+C`, then start the app:

```bash
python -m uvicorn app:app --host 127.0.0.1 --port 8000 --ws-max-size 11300000
```

Open <http://127.0.0.1:8000>.
The status badge changes from "Setup needed" to "Connected" when a nonempty key is loaded.
That badge shows local configuration only; `check_setup.py --live` verifies real API access.
Test with a typed "Hello" first, then allow microphone access and test a voice recording.

## Costs and free-tier limits

Google's pricing table lists free-tier input and output for `gemini-3.5-flash-lite` and `gemini-3.8-flash-lite-tts`.
Free access is not unlimited.
Check your live project limits in AI Studio, because quotas vary by model and account.

- One spoken turn sends two Flash-Lite requests (transcription and tutor reply) and one TTS request.
- One typed turn sends one tutor request and one TTS request.
- One session summary sends one tutor request.
- **Retry voice** sends one TTS request.
- Limits apply per project, so creating extra keys in the same project does not increase quota.
- On HTTP `429`, the app shows a quota error and does not retry or switch providers automatically.
- Free-tier content can be used by Google to improve its products, so use fictional test details. Setting `store=false` disables Interactions storage, but it does not override Google's service terms.
- If you enable billing later, review the live pricing page first. Budget alerts do not guarantee a hard spending cap, and this app does not enforce one.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Setup needed | Make sure `GEMINI_API_KEY` is nonempty in `.env`, then restart the server. |
| 400 / key rejected | Copy the exact AI Studio key without placeholder text, and check model settings. |
| 403 / access denied | Check your AI Studio project, region access, enabled APIs, and key restrictions. |
| 404 / model unavailable | Check the model IDs in `.env` against Google's model list. |
| 429 / quota reached | Check model limits, reset time, and project tier in AI Studio. A zero quota means no free access. |
| Text works, voice fails | The TTS model has separate quota or access limits. Select **Retry voice** after quota recovers. |
| Port 8000 in use | Stop the running tutor server before you start a new one. |
| Microphone fails | Open the app on `localhost` or HTTPS and allow microphone access. Chrome WebM recording is the main path. |

Official references:
- [Key setup](https://ai.google.dev/gemini-api/docs/api-key)
- [Pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
- [Audio input](https://ai.google.dev/gemini-api/docs/audio)
- [Speech output](https://ai.google.dev/gemini-api/docs/speech-generation)

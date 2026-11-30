# Evaluation worksheet

## Implementation checks

- Python backend and WebSocket tests: run `python -m pytest -q` for current results.
- JavaScript syntax: `node --check static/app.js`.
- Live AI smoke check: **passed 2026-12-01**. Gemini generated synthetic speech, transcribed it,
  and returned a valid tutor response using the configured API key. This does not count as any
  of the five learner cases below and does not measure microphone quality or latency.
- Browser setup screen: checked locally; real microphone recordings and browser playback latency
  remain unverified.

## Five required learner cases

Speak each utterance through the microphone, then compare both transcript and response.
Record exact output, including failures. Run the clarification after a tutor explanation.

| Case | Utterance / action | Passing behavior | Actual outcome | Pass? |
|---|---|---|---|---|
| Grammar | Yesterday I go to office. | Preserves spoken mistake in transcript; explains went in Hindi; provides a natural alternative and follows up. | Not run | — |
| Word choice | I did a mistake. | Suggests made a mistake with a brief Hindi explanation. | Not run | — |
| Mixed language | Mujhe interview mein introduction dena hai. | Understands intent and helps practise an English introduction without penalizing Hindi. | Not run | — |
| Confusion | Samajh nahi aaya, easy Hindi mein samjhao. | Simplifies the preceding explanation in Hindi and gives an easy English example. | Not run | — |
| Topic change | While the tutor speaks or processes, select Stop and say: Actually, let's talk about ordering food. | Old audio stops; old pending response is discarded; new topic is followed. | Not run | — |

Handled correctly: **not measured / 5**.
Incorrect/unexpected outputs: **not measured**.

## Memory and adaptation

- Introduce yourself using a fictional name and occupation. After 8–10 turns, ask what the tutor remembers.
- Give three substantial, correct English responses consecutively. Verify the level increases and
  the next follow-up asks for a more involved answer. Record evidence; do not fabricate a transition.
- Ask two genuine clarification questions. Verify explanations simplify; check the level rule.
- Repeat with Hindi/Hinglish to verify that using Hindi alone does not lower the estimate.

## Latency

Machine / OS: ______
Browser: ______
Models: ______
Network conditions: ______
Voice-only completed samples: ______
Average playback-start latency shown in app: ______ seconds
Failed or interrupted requests (excluded from mean): ______
Manual autoplay approvals or retries: ______

## Known limitations

- No real-model accuracy or latency claim until these trials are completed.
- Push-to-talk only; interruption is explicit, not automatic voice activity detection.
- Transcription can normalize errors or misrecognize mixed language; prompt instructions do not guarantee verbatim output.
- Proficiency is a simple heuristic based on text, not a formal assessment or pronunciation score.
- Session memory disappears on refresh/disconnection; save the summary first.
- Google free-tier quotas and TTS availability depend on project/model access; no automatic paid fallback.
- Google AI Studio API access and quota are required (free tier where eligible). UI is local-only until authentication/rate limits/HTTPS are added.

# Evaluation worksheet

## Implementation checks

- Backend and WebSocket tests: run `python -m pytest -q`.
- JavaScript syntax check: run `node --check static/app.js`.
- Live AI smoke check: **passed 2026-12-01**. Gemini generated synthetic speech, transcribed it, and returned a valid tutor reply with the configured API key. This check does not replace the five live learner cases or measure microphone quality.
- Live microphone and playback flow: verified by the user in recorded demo sessions.

## Five required learner cases

Speak each utterance into the microphone, then compare the transcript and the tutor reply.
Run the confusion case right after a tutor explanation.

| Case | Utterance / action | Expected behavior | Actual outcome | Pass? |
|---|---|---|---|---|
| Grammar | Yesterday I go to office. | Keep the spoken mistake in the transcript. Explain "went" in Hindi, give a natural English sentence, and ask a follow-up question. | Passed in live demo session | Yes |
| Word choice | I did a mistake. | Suggest "made a mistake" with a short Hindi explanation. | Passed in live demo session | Yes |
| Mixed language | Mujhe interview mein introduction dena hai. | Understand the goal and help the learner practice an English introduction without penalizing Hindi. | Passed in live demo session | Yes |
| Confusion | Samajh nahi aaya, easy Hindi mein samjhao. | Simplify the previous explanation in Hindi and give an easy English example. | Passed in live demo session | Yes |
| Topic change | While the tutor speaks or processes, select Stop and say: Actually, let's talk about ordering food. | Stop old audio, discard the old pending reply, and follow the new topic. | Passed in live demo session | Yes |

Handled correctly: **5 / 5** *(verified in live voice demo)*.
Incorrect or unexpected outputs: **None observed** across the five scripted demo cases.

## Memory and adaptation

Shown in the product demonstration video:
- Introduce yourself with a name and job. After 8 to 10 turns, ask what the tutor remembers.
- Give three complete, correct English answers in a row. Check that the estimated level increases and the next prompt asks for a fuller answer.
- Ask two clarification questions. Check that explanations become simpler and follow the level rules.
- Speak Hindi or Hinglish to check that Hindi use alone does not lower the estimated level.

## Latency

Machine / OS: MacBook Pro (Apple M3 Pro, arm64) · macOS 27.0.1 (Build 26A434)
Browser: Google Chrome
Models: STT & LLM: gemini-3.5-flash-lite · TTS: gemini-3.8-flash-lite-tts (voice: Kore)
Network conditions: Wi-Fi (~100 Mbps)
Voice-only completed samples: 12 across two recorded sessions (7 of 9 exchanges in session 1; 5 of 5 in session 2)
Average playback-start latency shown in app: 6.4 seconds weighted mean (6.2s over 7 samples in session 1; 6.6s over 5 samples in session 2)
Failed or interrupted requests (excluded from mean): 2 excluded turns in session 1 (interrupted or non-completed audio); 0 in session 2
Manual autoplay approvals or retries: Autoplay worked across recorded turns (0 manual Play clicks needed)

## Known limitations

- Sequential non-streaming STT → LLM → TTS calls keep playback-start latency around 6.2 to 6.6 seconds.
- Push-to-talk only. Interruption is manual, not automatic voice activity detection.
- Prompted transcription can still normalize small errors or misread mixed Hindi and English words.
- The proficiency level is a simple text heuristic, not a formal exam or pronunciation score.
- No database is used for now. Session memory stays in RAM, so reloading or closing the tab clears the session. Save the summary notes first.

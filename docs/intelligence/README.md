# Call intelligence guide (Phase 16)

Open **Call Intelligence** (`/intelligence`).

- **Overview:** eligible / analysed calls, backlog, failures, summary rate, latency, topics, intents, objections, quality (human reviews and AI drafts shown separately). Every number has its definition on the page.
- **Calls:** filter by date, direction, analysis state, category, conversational signal, review, contact; export CSV (permission).
- **Call detail:** transcript (redacted; original only if kept and permitted, audited), AI summary with evidence links (click to highlight the lines; *unverified* items marked), conversational signals (AI-estimated), labels (AI / keyword / human; confirm, reject, add), quality review (AI draft vs your score), corrections history. Analyse / Re-analyse / Re-transcribe / Upload transcript.
- **Search:** keyword or exact phrase over redacted transcripts and summaries.
- **Quality reviews:** queue of AI drafts awaiting a reviewer.
- **Coaching:** suggestions from submitted reviews, with minimum cohort protection.
- **Scorecards / Categories / Settings:** criteria, weights, threshold; taxonomy with keywords; AI on/off and model, transcription, redaction rules, keep originals, retention, minimum cohort.

**Needs on the server:** `ANTHROPIC_API_KEY` for summaries/labels/AI drafts; `DEEPGRAM_API_KEY` + transcription enabled + Phase 15 recording for human-call transcripts. Without them, calls get keyword labels and the page says why.

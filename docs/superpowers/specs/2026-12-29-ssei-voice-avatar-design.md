# Design Doc: SSEI Landing Page & Interactive Voice AI Avatar

**Date:** 2026-12-29
**Status:** Draft (awaiting approval)

## 1. Intent & Why
Prospective students and visitors landing on an SSEI-inspired starting page (`https://ssei.co.in` — Sanjay Saraf Educational Institute) should be able to click a prominent interactive bot button and immediately **talk** via their microphone to learn about SSEI (courses, exams, faculty, admissions) from a lifelike talking avatar.

## 2. Goals, Non-Goals, and Anti-Goals
- **Goals:**
  - Clean, responsive SSEI-inspired starting/landing page (hero, key offerings/courses overview, and a prominent floating/hero **"Talk to SSEI"** voice-agent trigger).
  - Voice-first UX: one click to grant mic permission and start speaking—no text-chat-first flow.
  - Real-time lip-synced facial animations and expressions powered by **Simli**.
  - Existing **Sarvam AI** calling agent / Knowledge Base + Sarvam STT & TTS powering the conversation.
- **Non-Goals:**
  - Full pixel-for-pixel clone of every subpage on `ssei.co.in`.
  - Building a custom RAG pipeline or vector database (reusing the existing Sarvam Knowledge Base).
  - Text-chat history, user authentication, or payment/enrollment checkout.
- **Anti-Goals:**
  - High latency (>2s dead air) between user finishing speaking and avatar responding.
  - Exposing Sarvam or Simli API keys in client-side browser code.

## 3. Approaches Considered
1. **Sarvam-Native Pipeline + Simli (Chosen):** Browser mic (`AudioWorklet` 16kHz PCM) → Backend WebSocket/API → Sarvam STT + Sarvam KB/Agent + Sarvam TTS → Simli WebRTC/WebSocket for lip-sync video. Chosen because the user already has a working, accurate Sarvam calling agent & KB.
2. **Hybrid (Sarvam STT/TTS + Custom RAG + Simli):** Unnecessary complexity since Sarvam's KB already meets accuracy requirements.
3. **Managed Realtime (LiveKit Agents + Simli):** Adds extra infrastructure without clear benefit over a direct lightweight backend bridge.

## 4. Tech Stack & Architecture
- **Frontend:** Next.js (App Router, TypeScript, Tailwind CSS)
  - Landing page inspired by `ssei.co.in` (brand header, hero section, course highlights, CTA).
  - Voice Avatar Modal/Widget:
    - **Mic Capture & Resampler:** `AudioWorklet` capturing microphone input and resampling to **16kHz mono PCM** (Int16).
    - **Simli Client:** Connects via WebRTC to render the talking avatar video/audio stream.
    - **State Indicators:** Listening / Thinking / Speaking states + Mute & End Call controls.
- **Backend (Next.js API Routes / Lightweight Node or Python WebSocket Server):**
  - Keeps `SARVAM_API_KEY` and `SIMLI_API_KEY` / `SIMLI_FACE_ID` strictly server-side.
  - Bridges browser audio stream → Sarvam STT → Sarvam Agent/KB → Sarvam TTS → audio chunks piped to Simli.
  - Issues short-lived Simli session tokens to the frontend.

## 5. Key Technical Considerations
- **Audio Format Alignment:** Browser mic sample rate (often 44.1kHz or 48kHz) must be resampled to 16kHz PCM for Sarvam STT, and Sarvam TTS output must match Simli's expected PCM format (typically 16kHz Int16).
- **Turn-Taking / VAD:** Simple silence detection (or Sarvam's endpointing) so the user doesn't have to press-to-talk.
- **Environment Variables:** `.env.local` for `SARVAM_API_KEY`, `SIMLI_API_KEY`, `SIMLI_FACE_ID`, and Sarvam agent/KB identifiers.

## 6. Open / Left to Implementation
- Exact visual styling and copy for the SSEI starting page.
- Wiring the exact Sarvam agent/KB endpoint and Simli face ID once the user provides credentials/IDs in `.env.local`.

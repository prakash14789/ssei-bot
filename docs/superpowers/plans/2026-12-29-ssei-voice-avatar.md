# SSEI Landing Page & Voice AI Avatar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an SSEI-inspired starting page (`ssei.co.in`) with a one-click interactive voice AI avatar powered by Simli (lip-sync/expressions) and Sarvam AI (STT, Knowledge Base/Agent, TTS).

**Architecture:** Next.js App Router (TypeScript + Tailwind CSS) frontend with an `AudioWorklet` mic resampler (44.1/48kHz → 16kHz mono Int16 PCM) and Simli WebRTC client, backed by Next.js API routes that keep `SARVAM_API_KEY` and `SIMLI_API_KEY` server-side.

**Tech Stack:** Next.js 15, React 19, TypeScript, Tailwind CSS, `simli-client`, Web Audio API (`AudioWorklet`), Sarvam AI REST/WebSocket APIs.

**Spec:** `docs/superpowers/specs/2026-12-29-ssei-voice-avatar-design.md`

## Global Constraints
- `SARVAM_API_KEY`, `SIMLI_API_KEY`, `SIMLI_FACE_ID` must never be exposed to client-side code; all secrets live in `.env.local`.
- Voice-first UX: clicking "Talk to SSEI" immediately requests mic access and starts the voice session (no text-chat-first flow).
- Mic audio must be resampled to 16kHz mono Int16 PCM before sending to Sarvam STT.

## Review Focus
- Mic permission denied or unavailable: show clear, actionable UI error instead of crashing.
- Missing `.env.local` keys: API routes return structured 500 JSON with clear missing-key message, and UI displays a friendly setup notice.
- AudioWorklet resampling accuracy: handle arbitrary browser `sampleRate` (e.g., 44100Hz, 48000Hz) down to 16000Hz Int16 PCM.
- Clean teardown on "End Call" or modal close: stop all MediaStream tracks, close AudioContext, and disconnect Simli WebRTC.
- Responsive layout: works cleanly on both desktop and mobile viewports.

---

### Task 1: Scaffold Next.js App & Environment Template
**Files:**
- Create: `package.json`, `tsconfig.json`, `next.config.ts`, `tailwind.config.ts`, `.env.example`, `src/app/layout.tsx`, `src/app/globals.css`

- [ ] **Step 1:** Initialize Next.js (App Router, TypeScript, Tailwind CSS, ESLint) in `/Users/prakash/Documents/test ssei`.
- [ ] **Step 2:** Install `simli-client` and `lucide-react` for clean UI icons.
- [ ] **Step 3:** Create `.env.example` with `SARVAM_API_KEY`, `SARVAM_AGENT_URL`, `SIMLI_API_KEY`, `SIMLI_FACE_ID`.
- [ ] **Step 4:** Verify `npm run build` succeeds.

### Task 2: AudioWorklet 16kHz PCM Resampler
**Files:**
- Create: `public/audio-processor.js`
- Create: `src/lib/audio.ts`

- [ ] **Step 1:** Write `public/audio-processor.js` (`AudioWorkletProcessor` that buffers Float32 input, downsamples from `sampleRate` to 16000Hz, converts to Int16 PCM, and posts `ArrayBuffer` chunks).
- [ ] **Step 2:** Write `src/lib/audio.ts` helper to start/stop mic capture, load the worklet, and emit Int16 PCM chunks + audio level for UI feedback.

### Task 3: Server-Side API Routes (Simli Session & Sarvam Voice/KB Bridge)
**Files:**
- Create: `src/app/api/simli/token/route.ts`
- Create: `src/app/api/sarvam/converse/route.ts`

- [ ] **Step 1:** Implement `POST /api/simli/token` to request a Simli session token using `SIMLI_API_KEY` and `SIMLI_FACE_ID` (with clear error if env vars are missing).
- [ ] **Step 2:** Implement `POST /api/sarvam/converse` to accept 16kHz PCM/WAV audio, call Sarvam STT (`saarika:v2`), query the Sarvam Agent/KB, and synthesize speech via Sarvam TTS (`bulbul:v2`) returning 16kHz PCM audio + transcript text.

### Task 4: SSEI-Inspired Landing Page & Interactive Voice Avatar Modal
**Files:**
- Create: `src/components/VoiceAvatarModal.tsx`
- Create: `src/app/page.tsx`

- [ ] **Step 1:** Build `VoiceAvatarModal.tsx` integrating `SimliClient` (WebRTC video/audio), `src/lib/audio.ts` mic capture, simple VAD/push-or-auto-send turn-taking, Listening/Thinking/Speaking state indicators, Mute, and End Call.
- [ ] **Step 2:** Build `src/app/page.tsx` inspired by `ssei.co.in` (Sanjay Saraf Educational Institute branding, hero section, flagship courses like CFA/FRM/CA/Finance, why SSEI, and a prominent **"Talk to SSEI AI"** hero CTA + floating action button).
- [ ] **Step 3:** Run `npm run build` and `npm run lint` to verify zero TypeScript or build errors.

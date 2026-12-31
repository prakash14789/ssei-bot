# Design Spec: SSEI Professor AI (LangChain + LangGraph + LangSmith + Simli + Sarvam STT/TTS)

**Date:** 2026-12-31
**Status:** Implementing

## Overview
- **Frontend:** Next.js App Router (`src/app/page.tsx`) + Simli WebRTC talking avatar (`src/components/VoiceAvatarModal.tsx`) with persistent per-user `thread_id`.
- **Backend (`backend/`):** Python 3.12 FastAPI + LangChain + LangGraph + LangSmith (`@traceable` on every stage).
- **Voice Audio:** Browser `AudioWorklet` (44.1/48kHz → 16kHz PCM) → `@traceable` backend `resample_pcm16_audio` → `@traceable` Sarvam STT (`saaras:v4`) → LangGraph Professor Pipeline → `@traceable` Sarvam TTS (`bulbul:v3` @ 16kHz) → `@traceable` `tts_resampler_check` → Simli `SimliAudioPacer` (6,000-byte paced frames).
- **Individual `@traceable` RAG Modules:**
  - **Ingestion:** `kb_document_loader` → `kb_text_splitter` → `kb_vector_embeddings` → `kb_vectorstore_ingestion` (Chroma).
  - **Forward-Connected Query Pipeline:** `extract_customer_info` → `query_embeddings` → `vector_retriever` → `context_reranker` → `professor_llm` (Gemini Paid LLM + bound tools) ↔ `send_whatsapp_link` / `save_customer_contact` → `output_and_persist`.
- **Persistence:**
  - LangGraph `AsyncSqliteSaver` checkpoints keyed by `thread_id`.
  - SQLite `customers` table (`thread_id`, `name`, `mobile`, `timing`, `queries`) and `conversations` table (`thread_id`, `role`, `transcript`, `created_at`).

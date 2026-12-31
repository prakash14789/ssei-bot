"use client";

import React, { useEffect, useRef, useState } from "react";
import { SimliClient, LogLevel } from "simli-client";
import {
  Mic,
  MicOff,
  PhoneOff,
  Loader2,
  Volume2,
  AlertCircle,
  RefreshCw,
  MessageSquarePlus,
  UserCheck,
  Send,
} from "lucide-react";
import {
  ContinuousPcmResampler,
  MicCapture,
  SimliAudioPacer,
  base64ToUint8,
} from "@/lib/audio";

type CallState = "connecting" | "listening" | "thinking" | "speaking" | "error";

interface VoiceAvatarModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface CustomerMemory {
  name?: string;
  mobile?: string;
  timing?: string;
}

const THREAD_STORAGE_KEY = "ssei_professor_thread_id";

function getOrCreateThreadId(): string {
  if (typeof window === "undefined") return "default";
  const existing = window.localStorage.getItem(THREAD_STORAGE_KEY);
  if (existing) return existing;
  const created =
    typeof crypto !== "undefined" && crypto.randomUUID
      ? crypto.randomUUID()
      : `thread_${Date.now()}`;
  window.localStorage.setItem(THREAD_STORAGE_KEY, created);
  return created;
}

export default function VoiceAvatarModal({ isOpen, onClose }: VoiceAvatarModalProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const micRingRef = useRef<HTMLSpanElement | null>(null);
  const simliRef = useRef<SimliClient | null>(null);
  const micRef = useRef<MicCapture | null>(null);
  const pacerRef = useRef<SimliAudioPacer | null>(null);

  const [threadId, setThreadId] = useState<string>("");
  const [callState, setCallState] = useState<CallState>("connecting");
  const [isMuted, setIsMuted] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [sessionNonce, setSessionNonce] = useState(0);
  const [customer, setCustomer] = useState<CustomerMemory>({});
  const [whatsappBanner, setWhatsappBanner] = useState<string | null>(null);
  const [lastCaption, setLastCaption] = useState<string>(
    "Connecting to Prof. SSEI..."
  );

  useEffect(() => {
    if (!isOpen) return;

    const activeThreadId = getOrCreateThreadId();
    setThreadId(activeThreadId);

    let cancelled = false;
    const resampler = new ContinuousPcmResampler(16000);
    const pacer = new SimliAudioPacer((frame) => {
      simliRef.current?.sendAudioData(frame);
    });
    pacerRef.current = pacer;

    async function initSession() {
      setCallState("connecting");
      setErrorMsg(null);
      setWhatsappBanner(null);
      setLastCaption("Connecting to Prof. SSEI...");

      try {
        // 1. Load existing thread memory/transcript & Simli session token in parallel
        const [simliRes, threadRes] = await Promise.all([
          fetch("/api/simli/token", { method: "POST" }),
          fetch(`/api/professor/thread?thread_id=${encodeURIComponent(activeThreadId)}`),
        ]);

        const simliData = (await simliRes.json()) as {
          session_token?: string;
          error?: string;
        };

        if (!simliRes.ok || !simliData.session_token) {
          throw new Error(simliData.error || "Failed to initialize Simli session.");
        }

        if (threadRes.ok) {
          const threadData = (await threadRes.json()) as {
            customer?: CustomerMemory;
            conversations?: Array<{ role: string; transcript: string }>;
          };
          if (threadData.customer) {
            setCustomer(threadData.customer);
          }
          const lastMsg = threadData.conversations?.at(-1);
          if (lastMsg?.transcript) {
            setLastCaption(lastMsg.transcript);
          }
        }

        if (cancelled || !videoRef.current || !audioRef.current) return;

        // 2. Start Simli v3 LiveKit WebRTC avatar
        const simli = new SimliClient(
          simliData.session_token,
          videoRef.current,
          audioRef.current,
          null,
          LogLevel.ERROR,
          "livekit"
        );

        simli.on("error", (detail) => {
          if (!cancelled) {
            pacer.clear();
            setErrorMsg(`Simli error: ${detail}`);
            setCallState("error");
          }
        });

        simli.on("stop", () => {
          if (!cancelled) {
            pacer.clear();
            setErrorMsg("Avatar stream ended. Click Reconnect to continue.");
            setCallState("error");
          }
        });

        simli.on("speaking", () => {
          if (!cancelled) {
            micRef.current?.setPaused(true);
            setCallState("speaking");
          }
        });

        simli.on("silent", () => {
          if (!cancelled) {
            micRef.current?.setPaused(false);
            setCallState((prev) => (prev === "speaking" ? "listening" : prev));
          }
        });

        simliRef.current = simli;
        await simli.start();

        if (cancelled) {
          await simli.stop();
          return;
        }

        simli.sendAudioData(new Uint8Array(6000));

        // 3. Start 16kHz mic capture & turn-based LangGraph Professor pipeline
        const mic = new MicCapture();
        micRef.current = mic;

        await mic.start({
          onLevel: (rms) => {
            if (micRingRef.current) {
              const scale = 1 + Math.min(1, rms * 8) * 0.28;
              micRingRef.current.style.transform = `scale(${scale})`;
            }
          },
          onError: (msg) => {
            setErrorMsg(msg);
            setCallState("error");
          },
          onSpeechEnd: async (wavBlob) => {
            if (cancelled) return;
            mic.setPaused(true);
            setCallState("thinking");

            try {
              const form = new FormData();
              form.append("audio", wavBlob, "speech.wav");
              form.append("thread_id", activeThreadId);
              form.append("input_sample_rate", "16000");

              const res = await fetch("/api/professor/turn", {
                method: "POST",
                body: form,
              });

              const data = (await res.json()) as {
                user_transcript?: string;
                reply_text?: string;
                audio_base64?: string;
                sample_rate?: number;
                customer?: CustomerMemory;
                whatsapp_events?: Array<{ summary?: string }>;
                error?: string;
              };

              if (!res.ok) {
                throw new Error(data.error || "Professor turn failed");
              }

              if (data.customer) {
                setCustomer(data.customer);
              }
              if (data.whatsapp_events && data.whatsapp_events.length > 0) {
                setWhatsappBanner("SSEI link queued via WhatsApp tool");
              }
              if (data.reply_text) {
                setLastCaption(data.reply_text);
              }

              if (data.audio_base64 && simliRef.current) {
                setCallState("speaking");
                resampler.reset();
                const rawBytes = base64ToUint8(data.audio_base64);
                const pcm16k = resampler.process(
                  rawBytes,
                  data.sample_rate || 16000
                );
                pacer.enqueue(pcm16k);
                pacer.flushTail();
              } else {
                mic.setPaused(false);
                setCallState("listening");
              }
            } catch (err) {
              const msg =
                err instanceof Error ? err.message : "Conversation turn failed";
              setErrorMsg(msg);
              mic.setPaused(false);
              setCallState("error");
            }
          },
        });

        if (!cancelled) {
          setCallState("listening");
          setLastCaption((prev) =>
            prev.startsWith("Connecting")
              ? "Hello! I'm Prof. SSEI. Ask me about CFA, FRM, CA, or request our website link on WhatsApp."
              : prev
          );
        }
      } catch (err) {
        if (!cancelled) {
          const msg =
            typeof err === "string"
              ? err
              : err instanceof Error
                ? err.message
                : "Could not start voice session.";
          setErrorMsg(msg);
          setCallState("error");
        }
      }
    }

    const timer = setTimeout(() => {
      if (!cancelled) initSession();
    }, 50);

    return () => {
      cancelled = true;
      clearTimeout(timer);
      pacer.stop();
      pacerRef.current = null;
      micRef.current?.stop();
      micRef.current = null;
      simliRef.current?.stop().catch(() => {});
      simliRef.current = null;
    };
  }, [isOpen, sessionNonce]);

  if (!isOpen) return null;

  const toggleMute = () => {
    const next = !isMuted;
    setIsMuted(next);
    micRef.current?.setMuted(next);
    if (next && micRingRef.current) {
      micRingRef.current.style.transform = "scale(1)";
    }
  };

  const handleNewThread = () => {
    if (typeof window !== "undefined") {
      const nextId =
        typeof crypto !== "undefined" && crypto.randomUUID
          ? crypto.randomUUID()
          : `thread_${Date.now()}`;
      window.localStorage.setItem(THREAD_STORAGE_KEY, nextId);
      setThreadId(nextId);
      setCustomer({});
      setWhatsappBanner(null);
      setSessionNonce((n) => n + 1);
    }
  };

  const handleEndCall = () => {
    pacerRef.current?.stop();
    micRef.current?.stop();
    simliRef.current?.stop().catch(() => {});
    onClose();
  };

  const stateLabel: Record<CallState, string> = {
    connecting: "Connecting to Prof. SSEI...",
    listening: isMuted ? "Microphone Muted" : "Listening — Ask Prof. SSEI",
    thinking: "Thinking (RAG + LangGraph)...",
    speaking: "Speaking...",
    error: "Connection Issue",
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 backdrop-blur-sm p-4">
      <div className="relative w-full max-w-md rounded-2xl bg-slate-900 border border-slate-800 shadow-2xl overflow-hidden text-white">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400 animate-pulse" />
            <div>
              <h2 className="text-sm font-semibold tracking-wide">Prof. SSEI AI</h2>
              <p className="text-[11px] text-slate-400">
                LangGraph RAG • Thread {threadId.slice(0, 8)}
              </p>
            </div>
          </div>
          <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-slate-800 text-slate-300">
            {stateLabel[callState]}
          </span>
        </div>

        {/* Status Chips for Customer Memory & WhatsApp */}
        {(customer.name || customer.mobile || whatsappBanner) && (
          <div className="px-5 py-2 bg-slate-950/60 border-b border-slate-800 flex flex-wrap gap-2 text-[11px]">
            {(customer.name || customer.mobile) && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-800 text-slate-200">
                <UserCheck className="w-3 h-3 text-emerald-400" />
                {[customer.name, customer.mobile].filter(Boolean).join(" • ")}
              </span>
            )}
            {whatsappBanner && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                <Send className="w-3 h-3" />
                {whatsappBanner}
              </span>
            )}
          </div>
        )}

        {/* Avatar Video Stage */}
        <div className="relative aspect-square max-h-[380px] w-full bg-slate-950 flex items-center justify-center overflow-hidden">
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className="w-full h-full object-cover object-center"
          />
          <audio ref={audioRef} autoPlay />

          {callState === "connecting" && (
            <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-950/80 gap-3">
              <Loader2 className="w-8 h-8 animate-spin text-amber-400" />
              <p className="text-sm text-slate-300">Starting live avatar...</p>
            </div>
          )}

          {callState === "error" && errorMsg && (
            <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-950/90 p-6 text-center gap-3">
              <AlertCircle className="w-9 h-9 text-rose-400" />
              <p className="text-sm text-rose-200 max-w-sm">{errorMsg}</p>
              <button
                onClick={() => setSessionNonce((n) => n + 1)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-semibold transition cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Reconnect
              </button>
            </div>
          )}
        </div>

        {/* Live Caption */}
        <div className="px-5 py-3 bg-slate-900/90 border-t border-slate-800 min-h-[60px] flex items-center gap-2.5">
          <Volume2 className="w-4 h-4 text-amber-400 shrink-0" />
          <p className="text-xs sm:text-sm text-slate-200 leading-relaxed line-clamp-2">
            {lastCaption}
          </p>
        </div>

        {/* Controls */}
        <div className="flex items-center justify-center gap-4 px-5 py-4 bg-slate-950 border-t border-slate-800">
          <button
            onClick={toggleMute}
            className={`relative flex items-center justify-center w-12 h-12 rounded-full transition cursor-pointer ${
              isMuted
                ? "bg-rose-500/20 text-rose-400 border border-rose-500/40"
                : "bg-slate-800 hover:bg-slate-700 text-white"
            }`}
            title={isMuted ? "Unmute" : "Mute"}
          >
            {isMuted ? <MicOff className="w-5 h-5" /> : <Mic className="w-5 h-5" />}
            {!isMuted && callState === "listening" && (
              <span
                ref={micRingRef}
                className="absolute inset-0 rounded-full border-2 border-emerald-400/60 pointer-events-none transition-transform duration-75"
              />
            )}
          </button>

          <button
            onClick={handleNewThread}
            className="flex items-center gap-1.5 px-4 h-12 rounded-full bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium transition cursor-pointer"
            title="Start a fresh conversation thread"
          >
            <MessageSquarePlus className="w-4 h-4 text-amber-400" />
            New Thread
          </button>

          <button
            onClick={handleEndCall}
            className="flex items-center gap-2 px-5 h-12 rounded-full bg-rose-600 hover:bg-rose-500 text-white text-sm font-medium transition shadow-lg shadow-rose-600/20 cursor-pointer"
          >
            <PhoneOff className="w-4 h-4" />
            End Call
          </button>
        </div>
      </div>
    </div>
  );
}

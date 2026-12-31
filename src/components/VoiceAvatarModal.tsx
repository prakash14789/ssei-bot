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
} from "lucide-react";
import {
  ContinuousPcmResampler,
  MicCapture,
  SimliAudioPacer,
  base64ToUint8,
  uint8ToBase64,
} from "@/lib/audio";

type CallState = "connecting" | "listening" | "speaking" | "error";

interface VoiceAvatarModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface SamvaadServerMsg {
  type?: string;
  audio_base64?: string;
  sample_rate?: number;
  status?: string;
  text?: string;
  role?: "user" | "bot";
  content?: string;
  event_id?: string;
}

export default function VoiceAvatarModal({ isOpen, onClose }: VoiceAvatarModalProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const micRingRef = useRef<HTMLSpanElement | null>(null);
  const simliRef = useRef<SimliClient | null>(null);
  const micRef = useRef<MicCapture | null>(null);
  const sarvamWsRef = useRef<WebSocket | null>(null);
  const pacerRef = useRef<SimliAudioPacer | null>(null);

  const [callState, setCallState] = useState<CallState>("connecting");
  const [isMuted, setIsMuted] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [sessionNonce, setSessionNonce] = useState(0);
  const [lastCaption, setLastCaption] = useState<string>(
    "Connecting you to SSEI's AI Counselor..."
  );

  useEffect(() => {
    if (!isOpen) return;

    let cancelled = false;
    const resampler = new ContinuousPcmResampler(16000);
    const pacer = new SimliAudioPacer((frame) => {
      simliRef.current?.sendAudioData(frame);
    });
    pacerRef.current = pacer;

    async function initSession() {
      setCallState("connecting");
      setErrorMsg(null);
      setLastCaption("Connecting you to SSEI's AI Counselor...");

      try {
        // 1. Fetch Simli session token & Sarvam Samvaad signed WebSocket URL in parallel
        const [simliRes, sarvamRes] = await Promise.all([
          fetch("/api/simli/token", { method: "POST" }),
          fetch("/api/sarvam/session", { method: "POST" }),
        ]);

        const simliData = (await simliRes.json()) as {
          session_token?: string;
          error?: string;
        };
        const sarvamData = (await sarvamRes.json()) as {
          signedUrl?: string;
          error?: string;
        };

        if (!simliRes.ok || !simliData.session_token) {
          throw new Error(simliData.error || "Failed to initialize Simli session.");
        }
        if (!sarvamRes.ok || !sarvamData.signedUrl) {
          throw new Error(sarvamData.error || "Failed to initialize Sarvam agent session.");
        }

        if (cancelled || !videoRef.current || !audioRef.current) return;

        // 2. Start Simli v3 LiveKit WebRTC avatar (default lowest-jitter transport)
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
          if (!cancelled) setCallState("speaking");
        });

        simli.on("silent", () => {
          if (!cancelled) {
            setCallState((prev) => (prev === "speaking" ? "listening" : prev));
          }
        });

        simliRef.current = simli;
        await simli.start();

        if (cancelled) {
          await simli.stop();
          return;
        }

        // Prime Simli with a single 6000-byte silence frame
        simli.sendAudioData(new Uint8Array(6000));

        // 3. Connect directly to your Sarvam Samvaad agent WebSocket
        const ws = new WebSocket(sarvamData.signedUrl);
        sarvamWsRef.current = ws;

        await new Promise<void>((resolve, reject) => {
          const timeout = setTimeout(
            () => reject(new Error("Timed out connecting to Sarvam agent.")),
            10000
          );

          ws.addEventListener("open", () => {
            clearTimeout(timeout);
            ws.send(
              JSON.stringify({
                type: "client.action.interaction_start",
                origin: "client",
                timestamp: Date.now() / 1000,
              })
            );
            resolve();
          });

          ws.addEventListener("error", () => {
            clearTimeout(timeout);
            reject(new Error("WebSocket error connecting to Sarvam agent."));
          });
        });

        if (cancelled) {
          ws.close();
          return;
        }

        ws.addEventListener("message", (evt) => {
          if (cancelled) return;
          try {
            const msg = JSON.parse(String(evt.data)) as SamvaadServerMsg;

            if (msg.type === "server.system.ping") {
              ws.send(
                JSON.stringify({
                  type: "client.system.pong",
                  origin: "client",
                  timestamp: Date.now() / 1000,
                  event_id: msg.event_id,
                })
              );
              return;
            }

            if (msg.type === "server.media.audio_chunk") {
              if (msg.audio_base64) {
                const rawBytes = base64ToUint8(msg.audio_base64);
                const pcm16k = resampler.process(rawBytes, msg.sample_rate || 16000);
                pacer.enqueue(pcm16k);
              }
              if (msg.status === "completed") {
                pacer.flushTail();
                resampler.reset();
              }
              return;
            }

            if (msg.type === "server.event.user_interrupt") {
              pacer.clear();
              resampler.reset();
              simliRef.current?.ClearBuffer();
              setCallState("listening");
              return;
            }

            if (msg.type === "server.event.transcription" && msg.content) {
              setLastCaption(
                msg.role === "user" ? `You: ${msg.content}` : msg.content
              );
            } else if (msg.type === "server.media.text" && msg.text) {
              setLastCaption(msg.text);
            } else if (msg.type === "server.media.text_chunk" && msg.text) {
              setLastCaption((prev) =>
                prev.startsWith("Connecting") || prev.startsWith("Ready")
                  ? msg.text!
                  : prev + msg.text
              );
            } else if (msg.type === "server.action.interaction_end") {
              ws.close();
            }
          } catch {
            // Ignore malformed non-JSON frames
          }
        });

        ws.addEventListener("close", () => {
          if (!cancelled) {
            pacer.flushTail();
            setCallState((prev) => (prev === "error" ? "error" : "listening"));
          }
        });

        // 4. Stream 16kHz PCM mic audio directly (50ms frames, no React re-renders)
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
          onChunk: (pcm16Bytes) => {
            if (ws.readyState !== WebSocket.OPEN) return;
            ws.send(
              JSON.stringify({
                type: "client.media.audio_chunk",
                origin: "client",
                timestamp: Date.now() / 1000,
                audio_base64: uint8ToBase64(pcm16Bytes),
                format: "audio/wav",
                sample_rate: 16000,
              })
            );
          },
        });

        if (!cancelled) {
          setCallState("listening");
          setLastCaption("Ready — ask me anything about SSEI courses or admissions.");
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
      if (sarvamWsRef.current) {
        try {
          if (sarvamWsRef.current.readyState === WebSocket.OPEN) {
            sarvamWsRef.current.send(
              JSON.stringify({
                type: "client.action.interaction_end",
                origin: "client",
                timestamp: Date.now() / 1000,
              })
            );
          }
          sarvamWsRef.current.close();
        } catch {}
        sarvamWsRef.current = null;
      }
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

  const handleEndCall = () => {
    pacerRef.current?.stop();
    micRef.current?.stop();
    if (sarvamWsRef.current) {
      try {
        sarvamWsRef.current.close();
      } catch {}
      sarvamWsRef.current = null;
    }
    simliRef.current?.stop().catch(() => {});
    onClose();
  };

  const stateLabel: Record<CallState, string> = {
    connecting: "Connecting to SSEI AI Counselor...",
    listening: isMuted ? "Microphone Muted" : "Listening — Go ahead and speak",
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
              <h2 className="text-sm font-semibold tracking-wide">SSEI AI Counselor</h2>
              <p className="text-xs text-slate-400">Powered by Simli & Sarvam Agent</p>
            </div>
          </div>
          <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-slate-800 text-slate-300">
            {stateLabel[callState]}
          </span>
        </div>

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
        <div className="flex items-center justify-center gap-5 px-5 py-4 bg-slate-950 border-t border-slate-800">
          <button
            onClick={toggleMute}
            className={`relative flex items-center justify-center w-12 h-12 rounded-full transition ${
              isMuted
                ? "bg-rose-500/20 text-rose-400 border border-rose-500/40"
                : "bg-slate-800 hover:bg-slate-700 text-white"
            }`}
            title={isMuted ? "Unmute" : "Mute"}
          >
            {isMuted ? <MicOff className="w-5 h-5" /> : <Mic className="w-5 h-5" />}
            {!isMuted && (
              <span
                ref={micRingRef}
                className="absolute inset-0 rounded-full border-2 border-emerald-400/60 pointer-events-none transition-transform duration-75"
              />
            )}
          </button>

          <button
            onClick={handleEndCall}
            className="flex items-center gap-2 px-5 h-12 rounded-full bg-rose-600 hover:bg-rose-500 text-white text-sm font-medium transition shadow-lg shadow-rose-600/20"
          >
            <PhoneOff className="w-4 h-4" />
            End Call
          </button>
        </div>
      </div>
    </div>
  );
}

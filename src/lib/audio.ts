export interface MicCaptureCallbacks {
  onChunk?: (pcm16Bytes: Uint8Array) => void;
  onSpeechEnd?: (wavBlob: Blob) => void;
  onLevel?: (rms: number) => void;
  onError?: (message: string) => void;
}

const TARGET_SAMPLE_RATE = 16000;
const SIMLI_CHUNK_BYTES = 6000; // 3000 Int16 samples = 187.5ms at 16kHz mono
const SIMLI_FRAME_MS = 187.5;
const SILENCE_THRESHOLD = 0.015;
const SILENCE_DURATION_MS = 1100;
const MIN_SPEECH_CHUNKS = 4; // ~400ms minimum

export function uint8ToBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const slice = bytes.subarray(i, i + chunkSize);
    binary += String.fromCharCode(...slice);
  }
  return btoa(binary);
}

export function base64ToUint8(base64: string): Uint8Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes;
}

/**
 * Stateful PCM16 resampler that carries boundary samples across chunks so
 * streaming 8kHz/22.05kHz -> 16kHz audio stays smooth without pops or drift.
 */
export class ContinuousPcmResampler {
  private prevSamples: number[] = [];
  private lastRate = 0;
  private readonly targetRate: number;

  constructor(targetRate = TARGET_SAMPLE_RATE) {
    this.targetRate = targetRate;
  }

  reset() {
    this.prevSamples = [];
    this.lastRate = 0;
  }

  process(rawBytes: Uint8Array, fromRate: number): Uint8Array {
    // Strip 44-byte WAV header if present
    let bytes = rawBytes;
    if (bytes.length > 44 && bytes[0] === 0x52 && bytes[1] === 0x49) {
      bytes = bytes.subarray(44);
    }

    // Ensure even byte alignment for Int16 samples
    const evenLength = bytes.length - (bytes.length % 2);
    if (evenLength <= 0) return new Uint8Array(0);
    bytes = bytes.subarray(0, evenLength);

    if (!fromRate || fromRate === this.targetRate) {
      return bytes;
    }

    if (this.lastRate !== fromRate) {
      this.prevSamples = [];
      this.lastRate = fromRate;
    }

    const inputSamples = evenLength / 2;
    const inputView = new DataView(bytes.buffer, bytes.byteOffset, evenLength);

    // Exact 2x upsample (e.g. 8kHz -> 16kHz) using 4-tap Catmull-Rom cubic interpolation
    if (this.targetRate === fromRate * 2) {
      const output = new Uint8Array(inputSamples * 4);
      const outputView = new DataView(output.buffer);
      const getSample = (idx: number): number => {
        if (idx < 0) {
          const histIdx = this.prevSamples.length + idx;
          if (histIdx >= 0) return this.prevSamples[histIdx];
          return inputView.getInt16(0, true);
        }
        if (idx >= inputSamples) {
          return inputView.getInt16((inputSamples - 1) * 2, true);
        }
        return inputView.getInt16(idx * 2, true);
      };

      for (let i = 0; i < inputSamples; i++) {
        const y0 = getSample(i - 2);
        const y1 = getSample(i - 1);
        const y2 = getSample(i);
        const y3 = getSample(i + 1);
        const mid = Math.max(
          -32768,
          Math.min(32767, Math.round((-y0 + 9 * y1 + 9 * y2 - y3) / 16))
        );
        outputView.setInt16(i * 4, mid, true);
        outputView.setInt16(i * 4 + 2, y2, true);
      }

      this.prevSamples = [getSample(inputSamples - 2), getSample(inputSamples - 1)];
      return output;
    }

    // General linear interpolation
    const ratio = fromRate / this.targetRate;
    const outputSamples = Math.max(1, Math.floor(inputSamples / ratio));
    const output = new Uint8Array(outputSamples * 2);
    const outputView = new DataView(output.buffer);

    for (let i = 0; i < outputSamples; i++) {
      const srcPos = i * ratio;
      const idx = Math.floor(srcPos);
      const frac = srcPos - idx;
      const s0 = inputView.getInt16(idx * 2, true);
      const s1 =
        idx + 1 < inputSamples
          ? inputView.getInt16((idx + 1) * 2, true)
          : s0;
      const sample = Math.max(
        -32768,
        Math.min(32767, Math.round(s0 + frac * (s1 - s0)))
      );
      outputView.setInt16(i * 2, sample, true);
    }

    this.prevSamples = [inputView.getInt16((inputSamples - 1) * 2, true)];
    return output;
  }
}

/**
 * Buffers incoming PCM16 bursts and streams exact 6,000-byte frames to Simli
 * at 1x real-time pace (187.5ms per frame) to prevent queue overflows and lip-sync stalls.
 */
export class SimliAudioPacer {
  private queue = new Uint8Array(0);
  private timer: ReturnType<typeof setTimeout> | null = null;
  private nextSendAt = 0;
  private leadUsed = false;
  private stopped = false;
  private shouldFlushTail = false;
  private readonly onFrame: (frame: Uint8Array) => void;
  private readonly chunkBytes: number;
  private readonly frameMs: number;

  constructor(
    onFrame: (frame: Uint8Array) => void,
    chunkBytes = SIMLI_CHUNK_BYTES,
    frameMs = SIMLI_FRAME_MS
  ) {
    this.onFrame = onFrame;
    this.chunkBytes = chunkBytes;
    this.frameMs = frameMs;
  }

  enqueue(pcm16Bytes: Uint8Array) {
    if (this.stopped || pcm16Bytes.length === 0) return;

    this.shouldFlushTail = false;
    const merged = new Uint8Array(this.queue.length + pcm16Bytes.length);
    merged.set(this.queue, 0);
    merged.set(pcm16Bytes, this.queue.length);
    this.queue = merged;

    if (!this.timer && this.queue.length >= this.chunkBytes) {
      this.scheduleDrain();
    }
  }

  /**
   * Marks the current utterance complete and pads any remaining partial tail bytes
   * to a full 6,000-byte frame once earlier frames have drained.
   */
  flushTail() {
    if (this.stopped || this.queue.length === 0) return;
    this.shouldFlushTail = true;
    this.padTailIfReady();

    if (!this.timer && this.queue.length >= this.chunkBytes) {
      this.scheduleDrain();
    }
  }

  clear() {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    this.queue = new Uint8Array(0);
    this.nextSendAt = 0;
    this.leadUsed = false;
    this.shouldFlushTail = false;
  }

  stop() {
    this.stopped = true;
    this.clear();
  }

  private padTailIfReady() {
    if (
      this.shouldFlushTail &&
      this.queue.length > 0 &&
      this.queue.length < this.chunkBytes
    ) {
      const padded = new Uint8Array(this.chunkBytes);
      padded.set(this.queue, 0);
      this.queue = padded;
      this.shouldFlushTail = false;
    }
  }

  private scheduleDrain() {
    const now = performance.now();
    if (this.nextSendAt === 0 || this.nextSendAt < now - this.frameMs * 2) {
      // Start immediately on first frame and keep a ~140ms lead cushion on frame 2
      this.nextSendAt = now;
      this.leadUsed = false;
    }

    const delay = Math.max(0, this.nextSendAt - now);
    this.timer = setTimeout(() => {
      this.timer = null;
      if (this.stopped) return;

      this.padTailIfReady();

      if (this.queue.length >= this.chunkBytes) {
        const frame = this.queue.slice(0, this.chunkBytes);
        this.queue = this.queue.slice(this.chunkBytes);
        this.onFrame(frame);

        if (!this.leadUsed) {
          this.leadUsed = true;
          this.nextSendAt = performance.now() + Math.min(40, this.frameMs * 0.25);
        } else {
          this.nextSendAt += this.frameMs;
        }

        this.padTailIfReady();
        if (this.queue.length >= this.chunkBytes) {
          this.scheduleDrain();
        }
      }
    }, delay);
  }
}

/**
 * Decodes base64 PCM16 (stripping optional 44-byte RIFF/WAV header) and
 * resamples from `fromRate` to `toRate` (default 16000 Hz) for Simli.
 */
export function decodeAndResamplePcm16(
  base64: string,
  fromRate: number,
  toRate = TARGET_SAMPLE_RATE
): Uint8Array {
  const resampler = new ContinuousPcmResampler(toRate);
  return resampler.process(base64ToUint8(base64), fromRate);
}

/**
 * Encodes raw 16kHz mono Int16 PCM chunks into a standard WAV Blob.
 */
export function encodeWavFromInt16(chunks: Int16Array[], sampleRate = TARGET_SAMPLE_RATE): Blob {
  const totalSamples = chunks.reduce((acc, c) => acc + c.length, 0);
  const buffer = new ArrayBuffer(44 + totalSamples * 2);
  const view = new DataView(buffer);

  const writeString = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeString(0, "RIFF");
  view.setUint32(4, 36 + totalSamples * 2, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeString(36, "data");
  view.setUint32(40, totalSamples * 2, true);

  let offset = 44;
  for (const chunk of chunks) {
    for (let i = 0; i < chunk.length; i++) {
      view.setInt16(offset, chunk[i], true);
      offset += 2;
    }
  }

  return new Blob([buffer], { type: "audio/wav" });
}

export class MicCapture {
  private stream: MediaStream | null = null;
  private audioCtx: AudioContext | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private muted = false;
  private paused = false;

  private speechChunks: Int16Array[] = [];
  private isSpeaking = false;
  private lastSpeechTime = 0;

  async start(callbacks: MicCaptureCallbacks): Promise<void> {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err) {
      const msg =
        err instanceof Error && err.name === "NotAllowedError"
          ? "Microphone permission was denied. Please allow mic access in your browser."
          : "Could not access microphone. Please check your audio device.";
      callbacks.onError?.(msg);
      throw new Error(msg);
    }

    this.audioCtx = new AudioContext();
    await this.audioCtx.audioWorklet.addModule("/audio-processor.js");

    const source = this.audioCtx.createMediaStreamSource(this.stream);
    this.workletNode = new AudioWorkletNode(this.audioCtx, "pcm-resampler-processor");

    this.workletNode.port.onmessage = (event) => {
      if (this.paused) return;

      const { pcm, rms } = event.data as { pcm: ArrayBuffer; rms: number };
      const bytes = new Uint8Array(pcm);

      if (this.muted) {
        // Send zeroed silence to keep server VAD stable while muted
        callbacks.onLevel?.(0);
        callbacks.onChunk?.(new Uint8Array(bytes.length));
        return;
      }

      callbacks.onLevel?.(rms);
      callbacks.onChunk?.(bytes);

      if (callbacks.onSpeechEnd) {
        const now = Date.now();
        if (rms > SILENCE_THRESHOLD) {
          this.isSpeaking = true;
          this.lastSpeechTime = now;
          this.speechChunks.push(new Int16Array(pcm));
        } else if (this.isSpeaking) {
          this.speechChunks.push(new Int16Array(pcm));
          if (now - this.lastSpeechTime >= SILENCE_DURATION_MS) {
            const captured = this.speechChunks;
            this.speechChunks = [];
            this.isSpeaking = false;

            if (captured.length >= MIN_SPEECH_CHUNKS) {
              const wavBlob = encodeWavFromInt16(captured, TARGET_SAMPLE_RATE);
              callbacks.onSpeechEnd(wavBlob);
            }
          }
        }
      }
    };

    source.connect(this.workletNode);
    // Keep audio graph alive without routing mic back to speakers
    const zeroGain = this.audioCtx.createGain();
    zeroGain.gain.value = 0;
    this.workletNode.connect(zeroGain);
    zeroGain.connect(this.audioCtx.destination);
  }

  setMuted(muted: boolean) {
    this.muted = muted;
    if (muted) {
      this.speechChunks = [];
      this.isSpeaking = false;
    }
  }

  setPaused(paused: boolean) {
    this.paused = paused;
    if (paused) {
      this.speechChunks = [];
      this.isSpeaking = false;
    }
  }

  stop() {
    this.workletNode?.disconnect();
    this.workletNode = null;
    this.audioCtx?.close().catch(() => {});
    this.audioCtx = null;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.speechChunks = [];
    this.isSpeaking = false;
  }
}

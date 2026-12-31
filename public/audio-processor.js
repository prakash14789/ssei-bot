class PcmResamplerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetSampleRate = 16000;
    this.buffer = [];
    this.chunkSize = 800; // 50ms at 16kHz for lower latency
    this.srcOffset = 0;
    this.prevSample = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;

    const channelData = input[0];
    const ratio = sampleRate / this.targetSampleRate;

    // Phase-continuous linear downsampling across 128-sample Web Audio blocks
    let pos = this.srcOffset;
    while (pos < channelData.length) {
      const idx = Math.floor(pos);
      const frac = pos - idx;
      const s0 = idx < 0 ? this.prevSample : channelData[idx];
      const s1 = idx + 1 < channelData.length ? channelData[idx + 1] : s0;
      this.buffer.push(s0 + frac * (s1 - s0));
      pos += ratio;
    }

    this.srcOffset = pos - channelData.length;
    this.prevSample = channelData[channelData.length - 1] ?? 0;

    while (this.buffer.length >= this.chunkSize) {
      const chunk = this.buffer.splice(0, this.chunkSize);
      const int16 = new Int16Array(chunk.length);
      let sumSquares = 0;

      for (let i = 0; i < chunk.length; i++) {
        const clamped = Math.max(-1, Math.min(1, chunk[i]));
        int16[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
        sumSquares += clamped * clamped;
      }

      const rms = Math.sqrt(sumSquares / chunk.length);
      this.port.postMessage({ pcm: int16.buffer, rms }, [int16.buffer]);
    }

    return true;
  }
}

registerProcessor("pcm-resampler-processor", PcmResamplerProcessor);

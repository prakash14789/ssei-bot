import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { ContinuousPcmResampler, SimliAudioPacer } from "./audio.ts";

describe("ContinuousPcmResampler", () => {
  it("upsamples 8kHz PCM16 chunks to 16kHz continuously using cubic interpolation", () => {
    const resampler = new ContinuousPcmResampler(16000);

    // Chunk 1: linear ramp [0, 1000, 2000, 3000] -> interior cubic midpoint at i=2 is exact 1500
    const c1 = new Uint8Array(8);
    const v1 = new DataView(c1.buffer);
    v1.setInt16(0, 0, true);
    v1.setInt16(2, 1000, true);
    v1.setInt16(4, 2000, true);
    v1.setInt16(6, 3000, true);

    const out1 = resampler.process(c1, 8000);
    assert.equal(out1.length, 16);
    const ov1 = new DataView(out1.buffer);
    assert.equal(ov1.getInt16(6, true), 1000);
    assert.equal(ov1.getInt16(8, true), 1500);
    assert.equal(ov1.getInt16(10, true), 2000);

    // Chunk 2: [4000, 5000] -> boundary cubic midpoint between 3000 and 4000 is exact 3500
    const c2 = new Uint8Array(4);
    const v2 = new DataView(c2.buffer);
    v2.setInt16(0, 4000, true);
    v2.setInt16(2, 5000, true);

    const out2 = resampler.process(c2, 8000);
    assert.equal(out2.length, 8);
    const ov2 = new DataView(out2.buffer);
    assert.equal(ov2.getInt16(0, true), 3500);
    assert.equal(ov2.getInt16(2, true), 4000);
  });

  it("strips 44-byte RIFF WAV headers before resampling", () => {
    const resampler = new ContinuousPcmResampler(16000);
    const wav = new Uint8Array(44 + 4);
    wav[0] = 0x52; // 'R'
    wav[1] = 0x49; // 'I'
    new DataView(wav.buffer).setInt16(44, 400, true);
    new DataView(wav.buffer).setInt16(46, 800, true);

    const out = resampler.process(wav, 16000);
    assert.equal(out.length, 4);
    assert.equal(new DataView(out.buffer, out.byteOffset, out.byteLength).getInt16(0, true), 400);
  });
});

describe("SimliAudioPacer", () => {
  it("paces 6000-byte frames and pads tail on flushTail", async () => {
    const frames: number[] = [];
    const timestamps: number[] = [];
    const pacer = new SimliAudioPacer(
      (frame) => {
        frames.push(frame.length);
        timestamps.push(performance.now());
      },
      6000,
      30
    );

    // Burst 15,000 bytes (2 full frames + 3,000-byte tail)
    pacer.enqueue(new Uint8Array(15000));
    pacer.flushTail();

    await new Promise((r) => setTimeout(r, 150));
    pacer.stop();

    assert.deepEqual(frames, [6000, 6000, 6000]);
    assert.ok(timestamps[2] - timestamps[1] >= 20);
  });

  it("clears queued audio immediately on clear()", async () => {
    const frames: number[] = [];
    const pacer = new SimliAudioPacer(
      (frame) => frames.push(frame.length),
      6000,
      40
    );

    pacer.enqueue(new Uint8Array(24000));
    await new Promise((r) => setTimeout(r, 15));
    pacer.clear();
    await new Promise((r) => setTimeout(r, 120));
    pacer.stop();

    assert.equal(frames.length, 2);
  });
});

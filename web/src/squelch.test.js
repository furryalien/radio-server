// Playback squelch (ADR 0192): static stays silent however loud it is, and a signal is heard.

import { describe, it, expect } from "vitest";
import { PlaybackSquelch } from "./squelch.js";

const FS = 48000;
const FRAME = 960;

// Repeatable noise, so a failure is a real one.
function noise(seconds, amplitude, seed = 1) {
  let a = seed;
  const rand = () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return Float32Array.from({ length: seconds * FS }, () => amplitude * (rand() + rand() + rand() - 1.5));
}

// A voice-like sound: harmonics of a 140 Hz pitch.
const voice = (seconds, amplitude) =>
  Float32Array.from({ length: seconds * FS }, (_, i) => {
    let v = 0;
    for (let h = 1; h <= 18; h++) v += Math.sin((2 * Math.PI * 140 * h * i) / FS) / h;
    return amplitude * v;
  });

// Whether it was playing after each 20 ms frame.
function run(squelch, audio) {
  const out = [];
  for (let i = 0; i + FRAME <= audio.length; i += FRAME) out.push(squelch.push(audio.subarray(i, i + FRAME)));
  return out;
}

describe("PlaybackSquelch", () => {
  it("never opens on static, quiet or loud, at the usual levels", () => {
    for (const level of [1, 3, 9]) {
      for (const loud of [0.01, 0.6]) {
        expect(run(new PlaybackSquelch(level), noise(20, loud))).not.toContain(true);
      }
    }
  });

  it("opens on a voice no louder than the static, before playback reaches it", () => {
    const squelch = new PlaybackSquelch(3);
    run(squelch, noise(3, 0.3));
    expect(run(squelch, voice(1, 0.05)).indexOf(true)).toBeLessThan(7); // 140 ms; playback lags by 150
  });

  it("holds through a pause, which is quiet, but closes fast when static returns", () => {
    const squelch = new PlaybackSquelch(3);
    run(squelch, noise(3, 0.3));
    run(squelch, voice(1, 0.1));
    expect(run(squelch, noise(0.6, 0.004))).not.toContain(false);
    run(squelch, voice(1, 0.1));
    expect(run(squelch, noise(1, 0.3)).lastIndexOf(true)).toBeLessThan(20); // 0.4 s
  });

  it("plays everything when off, and closes on silence", () => {
    expect(run(new PlaybackSquelch(0), noise(1, 0.3))).not.toContain(false);
    const squelch = new PlaybackSquelch(3);
    run(squelch, voice(1, 0.1));
    expect(run(squelch, new Float32Array(2 * FS)).at(-1)).toBe(false);
  });
});

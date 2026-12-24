// Playback squelch (ADR 0192): is this received audio a signal, or the static of an open squelch?
//
// Loudness cannot tell: FM static is often louder than speech. Shape can. Static spreads evenly across
// the voice band, while speech and tones gather their energy at a few pitches. So this measures how
// uneven the band is, in dB: near 0 for static, several dB and up for a signal.
//
// It runs on the audio as it arrives, not on a timer, because browsers slow timers in a background
// tab, and a squelched monitor is exactly the tab someone leaves in the background.

const SIZE = 1024; // 21 ms at 48 kHz, 47 Hz per bin
const FIRST_BIN = 11; // about 500 Hz: above hum and sub-audible tones
const LAST_BIN = 55; // about 2600 Hz: inside what a narrow radio's speaker audio still passes
const AVERAGED = 6; // spectra per decision, 128 ms. One alone is too ragged to judge.
const HANG_BLOCKS = 38; // 0.8 s: stay open across the gaps between words
const STATIC_STEP = 3; // but only a third of that once full static is back: the carrier has gone
const SILENT_RMS = 0.0005;

export const MAX_LEVEL = 9;

// Unevenness needed to open, in dB. Level 0 is off.
export const openAt = (level) => 1.5 + 0.5 * level;

const WINDOW = Float64Array.from({ length: SIZE }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / SIZE));

// In-place radix-2 FFT.
function fft(re, im) {
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) {
      [re[i], re[j]] = [re[j], re[i]];
      [im[i], im[j]] = [im[j], im[i]];
    }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const angle = (-2 * Math.PI) / len;
    for (let k = 0; k < len / 2; k++) {
      const c = Math.cos(angle * k);
      const s = Math.sin(angle * k);
      for (let a = k; a < n; a += len) {
        const b = a + len / 2;
        const tr = re[b] * c - im[b] * s;
        const ti = re[b] * s + im[b] * c;
        re[b] = re[a] - tr;
        im[b] = im[a] - ti;
        re[a] += tr;
        im[a] += ti;
      }
    }
  }
}

export class PlaybackSquelch {
  constructor(level = 0) {
    this.level = level;
    this.clarity = 0; // the latest unevenness, in dB
    this._block = new Float32Array(SIZE);
    this._filled = 0;
    this._spectra = [];
    this._signal = false;
    this._hang = 0;
    this._static = Infinity; // how loud this radio's static is, learned while closed
  }

  get open() {
    return this.level === 0 || this._signal || this._hang > 0;
  }

  // Take received samples (-1 to 1) in chunks of any size. Returns whether to play.
  push(samples) {
    for (let at = 0; at < samples.length; ) {
      const count = Math.min(SIZE - this._filled, samples.length - at);
      this._block.set(samples.subarray(at, at + count), this._filled);
      this._filled += count;
      at += count;
      if (this._filled === SIZE) {
        this._filled = 0;
        this._judge();
      }
    }
    return this.open;
  }

  _judge() {
    const re = new Float64Array(SIZE);
    const im = new Float64Array(SIZE);
    let energy = 0;
    for (let i = 0; i < SIZE; i++) {
      energy += this._block[i] ** 2;
      re[i] = this._block[i] * WINDOW[i];
    }
    const rms = Math.sqrt(energy / SIZE);
    if (rms < SILENT_RMS) {
      this._spectra = []; // the radio's own squelch is closed, or nothing is connected
      this.clarity = 0;
    } else {
      fft(re, im);
      const power = [];
      for (let bin = FIRST_BIN; bin <= LAST_BIN; bin++) power.push(re[bin] ** 2 + im[bin] ** 2 + 1e-12);
      this._spectra.push(power);
      if (this._spectra.length > AVERAGED) this._spectra.shift();
      this.clarity = this._spectra.length < AVERAGED ? 0 : unevenness(this._spectra);
    }
    // Once open, a slightly weaker signal holds it open, so it does not flutter.
    const needed = openAt(this.level) - (this._signal ? 0.5 : 0);
    this._signal = this.clarity >= needed;
    if (this._signal) this._hang = HANG_BLOCKS;
    else if (this._hang > 0) {
      // A carrier quiets an FM receiver, so a talker's pause is quiet; static as loud as before means
      // the transmission is over.
      this._hang = Math.max(0, this._hang - (rms > this._static / 2 ? STATIC_STEP : 1));
    } else if (rms >= SILENT_RMS) {
      this._static = this._static === Infinity ? rms : this._static * 0.95 + rms * 0.05;
    }
  }
}

// Arithmetic over geometric mean of the averaged spectrum, in dB.
function unevenness(spectra) {
  const bins = spectra[0].length;
  let sum = 0;
  let logs = 0;
  for (let b = 0; b < bins; b++) {
    let p = 0;
    for (const spectrum of spectra) p += spectrum[b];
    sum += p;
    logs += Math.log10(p);
  }
  return 10 * (Math.log10(sum / bins) - logs / bins);
}

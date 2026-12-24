// Waterfall of the received audio (ADR 0191): pitch across, time down, brightness for loudness.
//
// It draws what the Monitor is already playing, so it costs the station nothing extra and shows
// nothing until the operator listens. The tap is ahead of squelch, volume and mute, so none changes it.
// This is AUDIO, not radio spectrum: the cable carries the radio's speaker output for one channel.

import { useEffect, useRef } from "react";

export const TOP_HZ = 4000; // an FM voice channel carries nothing useful above about 3 kHz
export const ROWS = 160;
export const ROW_MS = 50; // 160 rows at 50 ms: 8 seconds on screen

// Dark, amber, near-white: rises steadily in lightness, so it also reads without colour.
const STOPS = [
  [0, 14, 11, 8],
  [90, 92, 38, 12],
  [170, 224, 128, 28],
  [255, 255, 246, 214],
];

export const PALETTE = (() => {
  const out = new Uint8ClampedArray(256 * 4);
  for (let level = 0; level < 256; level++) {
    const upper = Math.max(1, STOPS.findIndex(([at]) => at >= level));
    const [a, b] = [STOPS[upper - 1], STOPS[upper]];
    const t = (level - a[0]) / (b[0] - a[0]);
    for (let c = 0; c < 3; c++) out[level * 4 + c] = a[c + 1] + t * (b[c + 1] - a[c + 1]);
    out[level * 4 + 3] = 255;
  }
  return out;
})();

export const binsFor = (analyser) =>
  Math.min(
    analyser.frequencyBinCount,
    Math.round((TOP_HZ * analyser.fftSize) / analyser.context.sampleRate),
  );

// One row of pixels from one spectrum (0-255 per bin).
export function paintRow(pixels, levels) {
  for (let x = 0; x * 4 < pixels.length; x++) {
    pixels.set(PALETTE.subarray(levels[x] * 4, levels[x] * 4 + 4), x * 4);
  }
}

export default function Waterfall({ analyser }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d", { alpha: false });
    if (!analyser || !ctx) return undefined;

    const width = binsFor(analyser);
    canvas.width = width; // also clears what an earlier listen left behind
    canvas.height = ROWS;
    ctx.fillStyle = `rgb(${PALETTE.slice(0, 3).join(",")})`;
    ctx.fillRect(0, 0, width, ROWS);
    const levels = new Uint8Array(analyser.frequencyBinCount);
    const row = ctx.createImageData(width, 1);

    let frame;
    let last = null;
    const draw = (now) => {
      frame = requestAnimationFrame(draw);
      if (last !== null && now - last < ROW_MS) return;
      // Keep the pace even on any refresh rate; after a hidden tab, resume instead of catching up.
      last = last === null || now - last > ROW_MS * 4 ? now : last + ROW_MS;
      analyser.getByteFrequencyData(levels);
      paintRow(row.data, levels);
      ctx.drawImage(canvas, 0, 0, width, ROWS - 1, 0, 1, width, ROWS - 1);
      ctx.putImageData(row, 0, 0);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [analyser]);

  return (
    <div className="card waterfall">
      <h2>Audio waterfall</h2>
      {analyser ? (
        <>
          <canvas
            ref={canvasRef}
            role="img"
            aria-label="Scrolling picture of the received audio: pitch from 0 to 4 kHz across, newest sound at the top"
          />
          <div className="waterfall-axis" aria-hidden="true">
            {[0, 1, 2, 3, 4].map((khz) => (
              <span key={khz} style={{ left: `${khz * 25}%` }}>
                {khz === 4 ? "4 kHz" : khz}
              </span>
            ))}
          </div>
          <p className="muted">
            The sound on this channel over the last {(ROWS * ROW_MS) / 1000} seconds, newest at the top.
            Dark means the radio is sending no sound.
          </p>
        </>
      ) : (
        <p className="muted">Press Listen to see the received audio here.</p>
      )}
    </div>
  );
}

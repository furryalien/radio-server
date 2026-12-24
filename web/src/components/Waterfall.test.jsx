// Waterfall (ADR 0191). The picture must put a tone where its frequency is, keep an even pace on any
// screen, and stop working when nobody is listening.

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import Waterfall, { PALETTE, ROWS, binsFor, paintRow } from "./Waterfall.jsx";

const makeAnalyser = () => ({
  fftSize: 4096,
  frequencyBinCount: 2048,
  context: { sampleRate: 48000 },
  getByteFrequencyData: vi.fn(),
});

describe("the picture", () => {
  it("covers 0 to 4 kHz", () => {
    expect(binsFor(makeAnalyser())).toBe(341);
  });

  it("gets steadily lighter with level", () => {
    const light = (v) => 0.2126 * PALETTE[v * 4] + 0.7152 * PALETTE[v * 4 + 1] + 0.0722 * PALETTE[v * 4 + 2];
    for (let v = 8; v < 256; v += 8) expect(light(v)).toBeGreaterThan(light(v - 8));
  });

  it("paints a tone at its own bin", () => {
    const levels = new Uint8Array(2048);
    levels[85] = 255; // 1 kHz
    const pixels = new Uint8ClampedArray(341 * 4);
    paintRow(pixels, levels);
    expect([...pixels.slice(85 * 4, 85 * 4 + 4)]).toEqual([255, 246, 214, 255]);
    expect([...pixels.slice(84 * 4, 84 * 4 + 4)]).toEqual([14, 11, 8, 255]);
  });
});

describe("Waterfall", () => {
  let tick;
  let ctx;
  beforeEach(() => {
    vi.stubGlobal("requestAnimationFrame", vi.fn((fn) => ((tick = fn), 7)));
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
    ctx = {
      fillRect: vi.fn(),
      drawImage: vi.fn(),
      putImageData: vi.fn(),
      createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }),
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(ctx);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("asks the operator to listen, and does no work until then", () => {
    render(<Waterfall analyser={null} />);
    expect(screen.getByText(/Press Listen/)).toBeInTheDocument();
    expect(requestAnimationFrame).not.toHaveBeenCalled();
  });

  it("adds 20 rows a second on a 60 Hz and a 144 Hz screen, and does not race after a pause", () => {
    for (const hz of [60, 144]) {
      ctx.putImageData.mockClear();
      const { unmount } = render(<Waterfall analyser={makeAnalyser()} />);
      for (let i = 0; i <= hz * 2; i++) tick(1000 + (i * 1000) / hz);
      expect(Math.abs(ctx.putImageData.mock.calls.length - 41)).toBeLessThanOrEqual(1);
      ctx.putImageData.mockClear();
      for (let i = 0; i < 6; i++) tick(60_000 + i);
      expect(ctx.putImageData).toHaveBeenCalledTimes(1);
      unmount();
    }
  });

  it("stops drawing when listening stops", () => {
    const { rerender } = render(<Waterfall analyser={makeAnalyser()} />);
    expect(screen.getByRole("img").height).toBe(ROWS);
    rerender(<Waterfall analyser={null} />);
    expect(cancelAnimationFrame).toHaveBeenCalledWith(7);
  });
});

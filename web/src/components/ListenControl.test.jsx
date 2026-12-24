// The Monitor's playback squelch (ADR 0192), driven through the real hook with a stand-in audio graph.

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import ListenControl from "./ListenControl.jsx";

let gains;
let socket;

beforeEach(() => {
  window.localStorage.clear();
  gains = [];
  const connectable = { connect: vi.fn((next) => next), disconnect: vi.fn() };
  vi.stubGlobal("AudioContext", class {
    currentTime = 0;
    destination = {};
    audioWorklet = { addModule: async () => {} };
    resume = async () => {};
    close = () => {};
  });
  vi.stubGlobal("AudioWorkletNode", class {
    port = { postMessage: vi.fn() };
    connect = connectable.connect;
    disconnect = connectable.disconnect;
  });
  vi.stubGlobal("AnalyserNode", class {});
  vi.stubGlobal("GainNode", class {
    constructor(_ctx, { gain }) {
      this.value = gain;
      this.gain = {
        setTargetAtTime: (v) => (this.value = v),
        setValueAtTime: (v) => (this.value = v),
      };
      this.connect = connectable.connect;
      this.disconnect = connectable.disconnect;
      gains.push(this);
    }
  });
  vi.stubGlobal("WebSocket", class {
    constructor() {
      socket = this;
    }
    close() {}
  });
});
afterEach(() => vi.unstubAllGlobals());

const gate = () => gains[1]; // the volume is made first
const slider = () => screen.getByLabelText("Playback squelch");
const send = (sample) =>
  act(() => {
    for (let f = 0; f < 50; f++) {
      socket.onmessage({ data: Int16Array.from({ length: 960 }, (_, i) => sample(f * 960 + i)).buffer });
    }
  });
const staticNoise = () => (Math.random() - 0.5) * 16000;
const tone = (i) => 6000 * Math.sin((2 * Math.PI * 1000 * i) / 48000);
const listen = () => act(async () => fireEvent.click(screen.getByText("Listen (receive audio)")));

describe("playback squelch", () => {
  it("is off to begin with, so everything plays", async () => {
    render(<ListenControl token="t" />);
    await listen();
    send(staticNoise);
    expect(gate().value).toBe(1);
    expect(screen.getByText("Off")).toBeInTheDocument();
  });

  it("silences static, plays a signal, says which, and lets go at once when turned off", async () => {
    render(<ListenControl token="t" />);
    fireEvent.change(slider(), { target: { value: "3" } });
    await listen();
    send(staticNoise);
    expect(gate().value).toBe(0);
    expect(screen.getByText("Silent: no signal")).toBeInTheDocument();
    send(tone);
    expect(gate().value).toBe(1);
    expect(screen.getByText("Playing")).toBeInTheDocument();
    send(staticNoise);
    expect(gate().value).toBe(0);
    fireEvent.change(slider(), { target: { value: "0" } });
    expect(gate().value).toBe(1);
  });

  it("remembers the level, and ignores a damaged saved one", () => {
    const { unmount } = render(<ListenControl token="t" />);
    fireEvent.change(slider(), { target: { value: "5" } });
    unmount();
    const again = render(<ListenControl token="t" />);
    expect(slider().value).toBe("5");
    again.unmount();
    window.localStorage.setItem("radio.rxSquelch", "junk");
    render(<ListenControl token="t" />);
    expect(slider().value).toBe("0");
  });

  it("does not apply to Mumble, which has no static", async () => {
    window.localStorage.setItem("radio.rxSquelch", "9");
    render(<ListenControl token="t" mumbleMode />);
    expect(screen.queryByLabelText("Playback squelch")).toBeNull();
    await act(async () => fireEvent.click(screen.getByText("Listen to Mumble")));
    send(staticNoise);
    expect(gate().value).toBe(1);
  });
});

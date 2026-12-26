// One-tap well-known frequencies (ADR 0193).

import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import QuickTune, { receiveOnlyChannel } from "./QuickTune.jsx";
import TalkControl from "./TalkControl.jsx";

const WX1 = { name: "WX1", group: "NOAA Weather Radio", frequency: 162_550_000, receive_only: true, notes: "" };
const CALLING = { name: "2 m calling", group: "Amateur", frequency: 146_520_000, receive_only: false, notes: "" };
const LIST = [WX1, CALLING];

const show = (props) =>
  render(<QuickTune client={{}} frequencies={LIST} state={{}} onAuthError={() => {}} {...props} />);

describe("QuickTune", () => {
  it("tunes on a tap, and marks which channels are receive only", async () => {
    const client = { applyFrequency: vi.fn().mockResolvedValue({}) };
    show({ client });
    expect(screen.getByRole("button", { name: /WX1/ })).toHaveTextContent("162.5500 RX");
    expect(screen.getByRole("button", { name: /2 m calling/ })).not.toHaveTextContent("RX");
    fireEvent.click(screen.getByRole("button", { name: /WX1/ }));
    expect(client.applyFrequency).toHaveBeenCalledWith("WX1");
    await waitFor(() => expect(screen.getByRole("button", { name: /WX1/ })).toBeEnabled());
  });

  it("shows a failed tune, the current channel, and nothing without a list", async () => {
    const client = { applyFrequency: vi.fn().mockRejectedValue(new Error("the radio is off")) };
    const { unmount } = show({ client, state: { frequency: 162_550_000 } });
    expect(screen.getByRole("button", { name: /WX1/ })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: /WX1/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("the radio is off");
    unmount();
    expect(show({ frequencies: [] }).container).toBeEmptyDOMElement();
  });

  it("does not offer a retune while transmitting", () => {
    show({ state: { transmitting: true } });
    expect(screen.getByRole("button", { name: /WX1/ })).toBeDisabled();
  });
});

describe("Talk on a receive-only channel", () => {
  it("is found by where the radio would transmit, not where it listens", () => {
    expect(receiveOnlyChannel(LIST, { frequency: 162_550_000 })).toBe(WX1);
    expect(receiveOnlyChannel(LIST, { frequency: 146_520_000, tx_frequency: 162_550_003 })).toBe(WX1);
    expect(receiveOnlyChannel(LIST, { frequency: 146_520_000 })).toBeNull();
    expect(receiveOnlyChannel(LIST, {})).toBeNull();
    const sar = [406_025_000, 406_028_000].map((frequency) => ({ frequency, receive_only: true }));
    expect(receiveOnlyChannel(sar, { frequency: 406_028_000 })).toBe(sar[1]);
  });

  it("is off and says why, but Talk on Mumble is not", () => {
    const talk = (props) => (
      <TalkControl token="t" onAuthError={() => {}} state={{ frequency: 162_550_000 }} receiveOnly={WX1} {...props} />
    );
    const { rerender } = render(talk());
    expect(screen.getByText("Receive only — WX1")).toBeInTheDocument();
    expect(screen.queryByText(/transmits on/)).toBeNull();
    rerender(talk({ mumbleMode: true }));
    expect(screen.queryByText("Receive only — WX1")).toBeNull();
  });
});

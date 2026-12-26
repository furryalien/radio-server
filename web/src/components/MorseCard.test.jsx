// The Morse message and beacon card (ADR 0194).

import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import MorseCard from "./MorseCard.jsx";

const IDLE = { default_text: "AE9S OK", phase: "idle", every_hours: null, next_at: null, last_sent_at: null, problem: null };

const show = async (props = {}, state = IDLE) => {
  const client = {
    morse: vi.fn().mockResolvedValue(state),
    sendMorse: vi.fn().mockResolvedValue({}),
    stopMorse: vi.fn().mockResolvedValue({}),
  };
  const card = (more) => <MorseCard client={client} conn="open" onAuthError={() => {}} {...props} {...more} />;
  const view = render(card());
  await screen.findByRole("heading", { name: "Morse message" });
  return { client, update: (more) => view.rerender(card(more)) };
};

describe("MorseCard", () => {
  it("sends the callsign and OK once unless told otherwise", async () => {
    const { client } = await show();
    expect(screen.getByLabelText("Message")).toHaveValue("AE9S OK");
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(client.sendMorse).toHaveBeenCalledWith({ text: "AE9S OK", every_hours: null, wait_for_clear: true });
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  });

  it("repeats at the hours given, and refuses hours out of range", async () => {
    const { client } = await show();
    fireEvent.click(screen.getByLabelText("Repeat as a beacon"));
    const hours = screen.getByLabelText("Hours between messages");
    fireEvent.change(hours, { target: { value: "0" } });
    expect(screen.getByRole("button", { name: "Start beacon" })).toBeDisabled();
    fireEvent.change(hours, { target: { value: "2.5" } });
    fireEvent.click(screen.getByLabelText("Wait for a quiet channel"));
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "TEST" } });
    fireEvent.click(screen.getByRole("button", { name: "Start beacon" }));
    expect(client.sendMorse).toHaveBeenCalledWith({ text: "TEST", every_hours: 2.5, wait_for_clear: false });
    await waitFor(() => expect(screen.getByRole("button", { name: "Start beacon" })).toBeEnabled());
  });

  it("shows a beacon already running, why a repeat was skipped, and stops it", async () => {
    const { client, update } = await show({}, { ...IDLE, phase: "scheduled", text: "TEST DE AE9S", wait_for_clear: false, every_hours: 3, next_at: 1.8e9, last_sent_at: 1.79e9 });
    expect(screen.getByRole("status")).toHaveTextContent(/Beacon on\. Next: .*Last sent: /);
    expect(screen.getByLabelText("Message")).toBeDisabled();
    expect(screen.getByLabelText("Message")).toHaveValue("TEST DE AE9S");
    expect(screen.getByLabelText("Hours between messages")).toHaveValue(3);
    expect(screen.getByLabelText("Wait for a quiet channel")).not.toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(client.stopMorse).toHaveBeenCalled();
    update({ morse: { ...IDLE, phase: "scheduled", every_hours: 1, next_at: 1.8e9, problem: "the radio was scanning" } });
    expect(screen.getByText("Last repeat not sent: the radio was scanning.")).toBeInTheDocument();
    update({ morse: { ...IDLE, phase: "stopped" } });
    expect(screen.getByRole("button", { name: "Stop" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("does not offer to send on a receive-only channel, or without a callsign", async () => {
    await show({ receiveOnly: { name: "WX1" } });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByText(/Receive only: WX1/)).toBeInTheDocument();
    await show({ client: { morse: () => Promise.resolve({ ...IDLE, default_text: null }) } });
    expect(await screen.findByText(/Set your call sign/)).toBeInTheDocument();
  });
});

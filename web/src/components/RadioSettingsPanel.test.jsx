// RadioSettingsPanel (ADR 0189). Reading costs the radio six seconds of transmit and saving restarts
// it, so the proofs are mostly about what it does NOT do on its own.

import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RadioSettingsPanel from "./RadioSettingsPanel.jsx";

const body = (squelch = 1) => ({
  settings: [
    {
      key: "squelch",
      group: "Receive",
      label: "Squelch",
      description: "How strong a signal must be.",
      value: squelch,
      options: [0, 1, 2, 3].map((n) => ({ value: n, label: String(n) })),
    },
  ],
});

const makeClient = (overrides = {}) => ({
  radioSettings: vi.fn().mockResolvedValue(body()),
  updateRadioSettings: vi.fn().mockResolvedValue(body(3)),
  ...overrides,
});

const read = async () => {
  await userEvent.click(screen.getByRole("button", { name: "Read from radio" }));
  return screen.findByLabelText("Squelch");
};

describe("RadioSettingsPanel", () => {
  it("does not contact the radio until asked", async () => {
    const client = makeClient();
    render(<RadioSettingsPanel client={client} />);
    expect(client.radioSettings).not.toHaveBeenCalled();
    expect(await read()).toHaveValue("1");
    expect(client.radioSettings).toHaveBeenCalledTimes(1);
  });

  it("warns about the restart, sends only what changed, and shows what the radio confirmed", async () => {
    const client = makeClient();
    render(<RadioSettingsPanel client={client} />);
    await userEvent.selectOptions(await read(), "3");
    expect(screen.getByText(/Saving restarts the radio/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save 1 change to radio" }));
    expect(client.updateRadioSettings).toHaveBeenCalledWith({ squelch: 3 });
    expect(await screen.findByRole("status")).toHaveTextContent("confirmed");
    expect(screen.getByLabelText("Squelch")).toHaveValue("3");
  });

  it("setting a value back leaves nothing to save", async () => {
    render(<RadioSettingsPanel client={makeClient()} />);
    const squelch = await read();
    await userEvent.selectOptions(squelch, "3");
    await userEvent.selectOptions(squelch, "1");
    expect(screen.queryByRole("button", { name: /Save/ })).toBeNull();
  });

  it("keeps the edit and shows the reason when a save fails", async () => {
    const client = makeClient({
      updateRadioSettings: vi.fn().mockRejectedValue(new Error("the radio did not answer")),
    });
    render(<RadioSettingsPanel client={client} />);
    await userEvent.selectOptions(await read(), "3");
    await userEvent.click(screen.getByRole("button", { name: /Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("did not answer");
    expect(screen.getByLabelText("Squelch")).toHaveValue("3");
  });

  it("cannot read or save while on the air", async () => {
    const client = makeClient();
    const { rerender } = render(<RadioSettingsPanel client={client} transmitting />);
    expect(screen.getByRole("button", { name: "Read from radio" })).toBeDisabled();
    rerender(<RadioSettingsPanel client={client} />);
    await userEvent.selectOptions(await read(), "3");
    rerender(<RadioSettingsPanel client={client} transmitting />);
    expect(screen.getByRole("button", { name: /Save/ })).toBeDisabled();
  });
});

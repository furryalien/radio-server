// PresetsPanel (ADR 0190): what is typed as "441.825 +" must be stored as the right pair of
// frequencies, and nothing an editor does not show may be lost.

import { describe, it, expect, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import PresetsPanel from "./PresetsPanel.jsx";
import { toHz, toPreset, toRow, usualOffset } from "../channels.js";

const choices = { tx_tone: [88.5, 100, 103.5], mode: ["FM", "NFM"], modulation: ["FM", "AM"], power: ["low", "mid", "high"] };
const HILL = {
  name: "Hill", frequency: 441_825_000, tx_frequency: 446_825_000, tx_tone: 103.5, rx_tone: 100,
  mode: "FM", modulation: "FM", power: null, notes: "Node 1",
};

const makeClient = (presets = [HILL], overrides = {}) => ({
  presetList: vi.fn().mockResolvedValue({ presets, choices }),
  savePresetList: vi.fn(async (list) => ({ presets: list, choices })),
  ...overrides,
});

const type = async (label, text) => {
  const input = screen.getAllByLabelText(label).at(-1);
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
};
const save = () => userEvent.click(screen.getByRole("button", { name: "Save channels" }));

describe("channel conversion", () => {
  it("round-trips a channel exactly, including fields the editor does not show", () => {
    expect(toPreset(toRow(HILL))).toEqual(HILL);
    const odd = { ...HILL, frequency: 145_456_250, tx_frequency: 144_856_250 };
    expect(toPreset(toRow(odd))).toEqual(odd);
  });

  it("lands on whole hertz for every 5 kHz channel", () => {
    for (let hz = 144_000_000; hz < 148_000_000; hz += 5000) expect(toHz((hz / 1e6).toFixed(3))).toBe(hz);
  });

  it("refuses what is not a frequency, and knows the usual offsets", () => {
    for (const bad of ["", "0", "-1", "abc", "1e3", "441,825"]) expect(toHz(bad)).toBeNull();
    expect(["145.75", "223.9", "441.825", "52.5"].map(usualOffset)).toEqual(["0.6", "1.6", "5", ""]);
  });
});

describe("PresetsPanel", () => {
  it("adds a repeater, filling in the usual offset", async () => {
    const client = makeClient([]);
    render(<PresetsPanel client={client} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add channel" }));
    await type("Name", "Tolt");
    await type("Receive (MHz)", "223.96");
    await userEvent.selectOptions(screen.getByLabelText("Shift"), "-1");
    expect(screen.getByLabelText("Offset (MHz)")).toHaveValue("1.6");
    expect(screen.getByText("Transmits on 222.3600 MHz.")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("PL tone sent (Hz)"), "88.5");
    await save();
    expect(client.savePresetList).toHaveBeenCalledWith([
      { name: "Tolt", frequency: 223_960_000, tx_frequency: 222_360_000, tx_tone: 88.5, mode: "FM", power: null, notes: "" },
    ]);
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
  });

  it("keeps an offset the operator typed when the frequency changes", async () => {
    render(<PresetsPanel client={makeClient([{ ...HILL, tx_frequency: 449_825_000 }])} />);
    await screen.findByText("Hill");
    await type("Receive (MHz)", "146.94");
    expect(screen.getByLabelText("Offset (MHz)")).toHaveValue("8.000");
  });

  it("sends nothing while a channel is incomplete, and says what is missing", async () => {
    const client = makeClient([]);
    render(<PresetsPanel client={client} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add channel" }));
    await type("Name", "X");
    expect(screen.queryByRole("alert")).toBeNull();
    await save();
    expect(screen.getByRole("alert")).toHaveTextContent("receive frequency in MHz");
    expect(client.savePresetList).not.toHaveBeenCalled();
  });

  it("keeps the edits when the server refuses them", async () => {
    const client = makeClient([HILL], {
      savePresetList: vi.fn().mockRejectedValue(new Error("name 'hill' collides with 'Hill'")),
    });
    render(<PresetsPanel client={client} />);
    await screen.findByText("Hill");
    await type("Name", "Other");
    await save();
    expect(await screen.findByRole("alert")).toHaveTextContent("collides");
    expect(screen.getByLabelText("Name")).toHaveValue("Other");
  });

  it("removes and reorders, and a parent re-render does not discard edits", async () => {
    const client = makeClient([HILL, { ...HILL, name: "B" }, { ...HILL, name: "C" }]);
    const { rerender } = render(<PresetsPanel client={client} />);
    const channel = async (name) => (await screen.findByText(name)).closest("details");
    await userEvent.click(within(await channel("Hill")).getByRole("button", { name: "Remove channel", hidden: true }));
    await userEvent.click(within(await channel("C")).getByRole("button", { name: "Move up", hidden: true }));
    rerender(<PresetsPanel client={{ ...client }} />);
    await save();
    await waitFor(() => expect(client.savePresetList).toHaveBeenCalled());
    expect(client.savePresetList.mock.calls[0][0].map((p) => p.name)).toEqual(["C", "B"]);
    expect(client.presetList).toHaveBeenCalledTimes(1);
  });
});

// Turning a stored channel into what an operator types, and back (ADR 0190).
//
// The server stores an absolute transmit frequency in Hz. A repeater is written down as "441.825 +",
// so the editor works in MHz with a shift direction, and only this file converts.

// The usual US repeater offsets. Only a starting value: the operator can type over it.
const USUAL_OFFSETS = [
  [144e6, 148e6, "0.6"],
  [222e6, 225e6, "1.6"],
  [420e6, 450e6, "5"],
];

export const usualOffset = (mhz) => {
  const hz = toHz(mhz);
  return USUAL_OFFSETS.find(([low, high]) => hz >= low && hz <= high)?.[2] ?? "";
};

// Whole hertz, or null for anything that is not plainly a positive MHz number.
export function toHz(text) {
  const trimmed = String(text).trim();
  if (!/^(\d+\.?\d{0,6}|\.\d{1,6})$/.test(trimmed)) return null;
  const hz = Math.round(Number(trimmed) * 1e6);
  return hz > 0 ? hz : null;
}

// At least the three decimals a channel is normally written with.
export const toMhz = (hz) => (hz / 1e6).toFixed(6).replace(/0{1,3}$/, "");

let nextId = 0;

export function toRow(preset = {}) {
  const { name = "", frequency, tx_frequency, tx_tone, mode, power, notes, ...rest } = preset;
  const shift = tx_frequency == null ? 0 : Math.sign(tx_frequency - frequency);
  return {
    id: nextId++,
    name,
    rx: frequency == null ? "" : toMhz(frequency),
    shift,
    offset: shift ? toMhz(Math.abs(tx_frequency - frequency)) : "",
    tx_tone: tx_tone ?? null,
    mode: mode ?? "FM",
    power: power ?? null,
    notes: notes ?? "",
    rest, // fields this editor does not show, such as an imported rx_tone, go back untouched
  };
}

// The problem with a row in the operator's words, or null.
export function rowProblem(row) {
  if (!row.name.trim()) return "Give this channel a name.";
  if (toHz(row.rx) == null) return "Enter the receive frequency in MHz, such as 441.825.";
  if (row.shift && toHz(row.offset) == null) return "Enter the offset in MHz, such as 5 or 0.6.";
  if (row.shift < 0 && toHz(row.offset) >= toHz(row.rx)) return "The offset is larger than the frequency.";
  return null;
}

export function toPreset(row) {
  const frequency = toHz(row.rx);
  return {
    ...row.rest,
    name: row.name.trim(),
    frequency,
    tx_frequency: row.shift ? frequency + row.shift * toHz(row.offset) : null,
    tx_tone: row.tx_tone,
    mode: row.mode,
    power: row.power,
    notes: row.notes.trim(),
  };
}

export function rowSummary(row) {
  const shift = row.shift ? `${row.shift > 0 ? "+" : "−"}${row.offset}` : "simplex";
  return [row.rx || "—", shift, row.tx_tone == null ? "no tone" : row.tx_tone.toFixed(1)].join(" · ");
}

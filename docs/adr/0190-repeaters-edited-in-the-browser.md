# ADR 0190 — Repeaters, edited in the browser

Status: Accepted

## Context

Presets already carry a repeater's input frequency and tone (ADR 0133), and the Channels card tunes to
them. Adding one meant editing `radio.toml` by hand in Hz, then restarting.

## Decision

- **`GET` and `PUT /settings/presets`** read and replace the whole list, as the Mumble servers do. The
  same check that runs at startup runs before any write, so a save cannot stop the next start.
- **Live at once.** A preset is only read when it is applied, so a restart would add nothing.
- **`GET` reads the file, not the running list.** A CHIRP import made since startup must be visible, or
  the next whole-list save would delete it.
- **The editor speaks MHz, shift and offset; storage does not change.** The usual US offset is filled in
  (2 m 0.6, 220 MHz 1.6, 70 cm 5) and can be typed over. The resulting transmit frequency is shown.
- **Fields the editor does not show are sent back untouched**, such as an imported `rx_tone`, and an
  entry that keeps its name keeps its TOML comment.
- **`notes`**, free text up to 200 characters, for things like a repeater's linking numbers.
- **The Channels card no longer warns about `modulation` on an FM channel.** A radio that cannot change
  its demodulator is on FM already, so the warning appeared on every tap and meant nothing. An AM
  channel still warns, and the API still reports every skipped field.

## Consequences

An older version refuses to start on a file that contains `notes`. Two browsers editing at once: the last
save wins. A frequency the active radio cannot reach is still refused when tapped, not when saved,
because the list is shared by every backend.

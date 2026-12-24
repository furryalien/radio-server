# ADR 0189 — The radio's own settings, in the browser

Status: Accepted

## Context

The radio's squelch was set to 0. The server heard constant static, and nothing in the web UI could show
why or change it. Those settings live in the radio's memory, which the `eeprom` tuner already reads and
writes (ADR 0188).

## Decision

- **`GET` and `PATCH /radio/settings`**, behind a new `radio_settings` capability, and a **Radio
  settings** card on the Settings screen. The server sends labels and choices, so the client holds no
  table of its own.
- **Classic UV-K5/K6 on F4HWN 4.x only.** Addresses, ranges and fallbacks were read from that firmware's
  source. On a V3 the capability is withdrawn at the first contact; its addresses are not guessed.
- **Read only when asked.** Any memory conversation makes the radio ignore PTT for six seconds, so
  opening the screen must not trigger one.
- **A save restarts the radio.** The firmware loads settings at boot, and its menu writes them all back
  from RAM, so a stored value it has not loaded would be lost at the next menu change. Each write is
  read back before the restart and again after it. Bits that share a byte with a setting are kept.
- **One user of the radio's memory at a time.** Settings, retunes and key-ups take one lock. A live
  key-up during any of the others is refused, since keying late could follow the operator's release. A
  clip waits up to 30 s, because it may be the station ID.

## Left out

- **VOX.** With it on, audio from the server would key the radio by itself, outside every key-up check
  and the transmitter time-out.
- **The transmit band lock.** It decides where the radio may transmit.
- **Dual watch.** Its stored value also names the main VFO, so it can contradict the radio, and a tune
  from the server puts both VFOs on one channel anyway.

## Verified, and not

Tested against a simulated radio and in a browser on the mock backend. The addresses match a memory dump
from a real F4HWN v4.3 radio. **No save has been made to a real radio through this route.**

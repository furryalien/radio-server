# ADR 0194 — A Morse message, and a beacon that repeats it

Status: Accepted

## Context

The operator asked to send a Morse message, by default the call sign and OK, and to repeat it at an
interval in hours. The server could key Morse only as a station ID. A repeating message is also the first
thing here that transmits with nobody at the controls, on whatever channel the radio happens to be on.

## Decision

- **`POST /morse` sends a message; `every_hours` (0.25 to 24) repeats it.** `POST /morse/stop` ends either
  at once. Speed and pitch are those of the CW station ID.
- **Every message identifies.** One without the call sign gets `DE <call sign>` added, and a server with no
  call sign refuses. Characters without a Morse code and messages over a minute are refused before key-up.
- **It transmits as a talker does**, through `TxSession` and the talk slot. So the time-out timer, the
  receive-only channels, the operating log and an instant stop apply unchanged.
- **A repeat never surprises.** It is skipped, with the reason shown, if the radio is no longer on the
  channel the beacon was started on or is scanning. It waits up to ten minutes for two quiet seconds, then
  skips. `wait_for_clear: false` drops the wait for quiet, not the wait for another talker.
- **A beacon lives in memory only.** A restart, a backend switch or Stop ends it.

## Consequences

A message sent by hand does not wait for a quiet channel; the operator is there to listen, as with Talk.
With the radio's own squelch open the server hears a busy channel always, so such a station must turn the
wait off or every repeat is skipped. With `squelch = "off"` the server cannot tell that a channel is busy
and does not wait. A channel changed on the radio's own keypad is not seen.

A beacon that must survive restarts would need to transmit unasked at boot, which this does not do. Whether
an unattended beacon is lawful on a frequency (in the US, 47 CFR 97.203) is left to the operator, and the
card says so.

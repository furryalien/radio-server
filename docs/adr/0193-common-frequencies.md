# ADR 0193 — One-tap common frequencies, and receive-only channels

Status: Accepted

## Context

The operator asked for a button for NOAA Weather Radio and one for each common frequency the radio can
reach. The server had no idea of a frequency it must not transmit on: a tap onto a weather channel would
leave Talk, a due station ID or a network link free to key up there. The radio does not prevent it
either; F4HWN's default band plan transmits on 137-174 MHz.

## Decision

- **A fixed list in the server** (`radio_server/frequencies.py`): the seven NOAA channels, amateur calling
  frequencies, APRS, the ISS downlink, and marine, MURS, FRS and GMRS channels. `GET /frequencies` returns
  those within the active radio's limits. `POST /frequencies/apply` tunes to one the way a preset does.
- **Everything but the amateur calling frequencies is receive-only, and every backend that tunes enforces
  it at key-up.** That covers Talk, clips, station IDs, services and links. It goes by the transmit
  frequency, within 5 kHz, however the radio was tuned there. Un-keying is never refused.
- **After a restart, read where a memory-tuned radio was left.** Its channel outlives the server process,
  so the server reads it at start, and again before the first key-up if the radio was off. It writes
  nothing. As with any read, the radio then will not transmit for about six seconds.

- **Added 2026-12-26: a Beacons group**, at the operator's request: five 406 MHz search-and-rescue channels
  and fourteen federal ones, receive-only. The refusal covers all of 406.0-406.1 MHz, listed or not,
  because a transmission there can look like a distress call.

## Consequences

There is no override, so someone licensed for GMRS cannot use the listed GMRS or FRS channels through
this server. Airband is left out, because the memory tuner cannot select AM. A station ID that falls due
on a receive-only channel is refused; nothing was transmitted there to identify. The server cannot see a
channel chosen on the radio's own keypad after it started, nor where a `setvfo` or `hybrid` radio was
left by a previous run, so the guard does not cover those until the next tune from the server.

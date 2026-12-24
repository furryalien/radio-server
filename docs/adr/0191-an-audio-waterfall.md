# ADR 0191 — An audio waterfall on the Control page

Status: Accepted

## Context

The operator asked for a waterfall. The usual one shows radio spectrum either side of the channel. The
AIOC cable carries only the radio's speaker audio for the tuned channel, and stock-protocol firmware
offers no signal samples, so the server has nothing to draw that from.

## Decision

- **Show the spectrum of the received audio**, 0 to 4 kHz, for the last 8 seconds, and call it an
  **audio waterfall** so it is not taken for a view of the band.
- **Draw it in the browser from the Monitor's own stream.** There is no new endpoint and no server work.
  It runs only while the operator is listening, so it adds no receive demand of its own.
- **Tap ahead of volume and mute**, so the picture does not depend on either.

## Consequences

It is dark while the radio's squelch is closed, because no audio is sent then. It follows the Monitor, so it
shows Mumble or D-STAR audio when the Monitor is on those. A view of the band would need a receiver that
supplies it, such as an SDR, or a UV-K5 on Dock firmware scanning channel by channel.

# ADR 0192 — A playback squelch in the browser

Status: Accepted

## Context

The operator wants the radio's own squelch open, so that nothing weak is hidden, without listening to
static. The server's software gate (ADR 0015) goes by loudness, and FM static is as loud as speech or
louder, so no threshold separates them. The AIOC cable reports no signal strength.

## Decision

- **Judge the shape of the sound, not its loudness.** Static spreads evenly across the voice band; speech
  and tones gather at a few pitches. The measure is the arithmetic over the geometric mean of the
  500-2600 Hz spectrum, averaged over 128 ms. Simulated static scored under 2 dB, or 3.6 with a strong
  bass tilt; recorded speech peaked at 7 to 10.
- **Close quickly on static, slowly on quiet.** A carrier quiets an FM receiver, so a pause in speech is
  quiet and is held for 0.8 s. Static at its learned loudness means the carrier has gone.
- **Do it in the browser**, for the Monitor only. Each listener picks a level (0 is off, the default),
  and nothing the server does with received audio changes.
- **Decide on arrival, play after the jitter buffer.** That 150 ms head start keeps the first syllable
  and needs no added delay.
- **The waterfall stays ahead of it**, so a signal too weak to open the squelch can still be seen.

## Consequences

Very weak speech, about as loud as its static, is partly cut; a lower level or Off hears it. An
unmodulated carrier is silent. With the radio's squelch open the server still sees a busy channel: gated
recording runs on, and a linked network relays the static and holds back its own transmissions. An
operator using those should keep the radio's squelch closed.

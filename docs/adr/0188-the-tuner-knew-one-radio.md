# ADR 0188 — The memory tuner knew one radio, and was documented for all of them

Status: Accepted

## Context

`uvk5_tuner = "eeprom"` writes a channel into a UV-K5's memory and resets onto it. The setup guide
said it "works on any UV-K5". Its addresses came from the V3's firmware, and the bench radio was a V3.
A classic UV-K5 running F4HWN v4.3 keeps everything elsewhere:

| | V3 (F4HWN 5.x) | Classic (F4HWN 4.x) |
|---|---|---|
| Band VFO records | `0x9000` | `0x0C80` |
| Attributes | `0x8000`, 2 bytes each | `0x0D60`, 1 byte each |
| Selected channels | `0xA010`, 16-bit | `0x0E80`, 8-bit |
| First band-VFO number | 1024 | 200 |

The classic layout was read from that firmware's source and confirmed by reading a real radio. The
same read showed the classic 8 KB chip wraps: `0x8000` returned the contents of `0x0000`. F4HWN 4.x
drops writes past `0x2000`, so there the tuner could only fail. Firmware without that check would have
had saved channels overwritten.

## Decision

- **The version the radio reports picks the layout**, on every handshake: F4HWN 4.x or 5.x. Anything
  else raises before any memory is read or written. Stock and egzumer firmware also store transmit
  power differently, so supporting them would need more than addresses.
- **On the classic radio only the band's VFO and the selection change.** A programmed attribute byte is
  kept, because it holds the operator's compander and scan-list settings.
- **350-400 MHz is refused when the radio has it switched off**, because it would receive 433 MHz.

## The tuning step was moving the channel

Both firmwares round a band VFO's frequency and offset to its stored step when they load it. The
tuner always stored 12.5 kHz, whose grid is 6.25 kHz, so 146.520 MHz loaded as 146.51875. The
read-back could not see it: storage was right and the radio was not. The record now carries a step
that holds the channel exactly. Channels that already fit the old grid are stored as before.
**This changes V3 behaviour too**, from its source; it has not been measured on a V3.

## Verified, and not

One real tune was run on a classic UV-K5 (F4HWN v4.3), to 146.520 MHz simplex: 13.8 s, two 16-byte
writes, one reset. The radio came back showing 146.520 on its display, both 2 m VFO records read back exact, and a full memory
comparison showed 9 changed bytes, the same 9 a dry run had predicted. Nothing was transmitted.

Memory is not the synthesiser. The frequency on the air, a repeater offset and tone on this radio, and
the step change on a V3 still need a bench run.

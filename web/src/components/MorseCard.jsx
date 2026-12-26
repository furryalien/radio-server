// Send a Morse message, or repeat it as a beacon (ADR 0194).
//
// The server holds the beacon, so it carries on with this page closed; `morse` events and a read on
// every reconnect keep the card honest.

import { useEffect, useState } from "react";
import { useAction } from "../actions.js";

const time = (s) =>
  new Date(s * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });

export default function MorseCard({ client, morse, conn, transmitting, receiveOnly, onAuthError }) {
  const { run, pending, error } = useAction({ onAuthError });
  const [seed, setSeed] = useState(null);
  const [text, setText] = useState(null); // null: not edited, so the server's default shows
  const [wantRepeat, setRepeat] = useState(false);
  const [wantHours, setHours] = useState("1");
  const [wantWait, setWait] = useState(true);

  useEffect(() => {
    let live = true;
    client
      .morse()
      .then((body) => live && setSeed(body))
      .catch(() => {
        /* non-fatal: an older server has no Morse, and the card stays hidden */
      });
    return () => {
      live = false;
    };
  }, [client, conn]);

  // Whichever was heard last: an event during this connection, or the read that began it.
  const [state, setState] = useState(null);
  useEffect(() => setState(seed), [seed]);
  useEffect(() => {
    if (morse) setState(morse);
  }, [morse]);

  if (!seed) return null;
  if (!seed.default_text) {
    return (
      <div className="card">
        <h2>Morse message</h2>
        <p className="muted">Set your call sign in Settings to send Morse. Every message must carry it.</p>
      </div>
    );
  }

  const sending = state?.phase === "sending";
  const beacon = state?.every_hours != null;
  const active = sending || beacon;
  // While one runs, show what the server is sending, whoever started it.
  const message = (active ? state.text : text) ?? seed.default_text;
  const repeat = active ? beacon : wantRepeat;
  const hours = beacon ? String(state.every_hours) : wantHours;
  const wait = beacon ? state.wait_for_clear : wantWait;
  const every = Number(hours);
  const badHours = repeat && !(every >= 0.25 && every <= 24);

  const send = (e) => {
    e.preventDefault();
    run(() =>
      client.sendMorse({
        text: message,
        every_hours: repeat ? every : null,
        wait_for_clear: wait,
      }),
    );
  };

  return (
    <form className="card morse-card" onSubmit={send}>
      <h2>Morse message</h2>
      <label className="morse-field">
        Message
        <input
          type="text"
          value={message}
          maxLength={200}
          disabled={active}
          autoCapitalize="characters"
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <label className="morse-check">
        <input type="checkbox" checked={repeat} disabled={active} onChange={(e) => setRepeat(e.target.checked)} />
        Repeat as a beacon
      </label>
      {repeat && (
        <>
          <label className="morse-field">
            Hours between messages
            <input
              type="number"
              min="0.25"
              max="24"
              step="0.25"
              value={hours}
              disabled={active}
              aria-invalid={badHours}
              onChange={(e) => setHours(e.target.value)}
            />
          </label>
          <label className="morse-check">
            <input type="checkbox" checked={wait} disabled={active} onChange={(e) => setWait(e.target.checked)} />
            Wait for a quiet channel
          </label>
          <p className="muted">
            Turn the wait off if your radio&apos;s own squelch is open, or every repeat will be skipped. The
            beacon runs until you stop it, even with this page closed, and ends if the server restarts. Many
            countries limit where an unattended beacon may transmit; in the US, use a channel
            from Transmit beacons (US) under Common frequencies.
          </p>
        </>
      )}
      <div className="btn-row">
        <button
          type="submit"
          className="primary"
          disabled={active || pending || transmitting || !!receiveOnly || badHours || !message.trim()}
        >
          {repeat ? "Start beacon" : "Send"}
        </button>
        <button type="button" disabled={!active} onClick={() => client.stopMorse().catch(() => run(client.stopMorse))}>
          Stop
        </button>
      </div>
      {receiveOnly && !active && <p className="muted">Receive only: {receiveOnly.name}. Tune elsewhere to send.</p>}
      {badHours && <p className="muted">Choose from 0.25 to 24 hours.</p>}
      <p className="muted" role="status">
        {describe(state)}
      </p>
      {beacon && state.problem && <div className="notice">Last repeat not sent: {state.problem}.</div>}
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
    </form>
  );
}

function describe(state) {
  if (!state) return "";
  if (state.phase === "sending") return `Sending ${state.text}`;
  const parts = [];
  if (state.every_hours != null) {
    parts.push(
      state.next_at != null
        ? `Beacon on. Next: ${time(state.next_at)}.`
        : "Beacon on. Waiting for the channel.",
    );
  }
  if (state.last_sent_at != null) parts.push(`Last sent: ${time(state.last_sent_at)}.`);
  return parts.join(" ");
}

// One-tap buttons for NOAA Weather Radio and other well-known frequencies (ADR 0193).
//
// The list comes from the server, already limited to what the active radio can reach. Receive-only
// channels are refused by the server at every key-up; here they are only labelled.

import { useAction } from "../actions.js";

const mhz = (hz) => (hz / 1e6).toFixed(4);

// The channel this radio would transmit on, if it is a receive-only one. The server's own check allows
// for the same 5 kHz.
export function receiveOnlyChannel(frequencies, state) {
  const tx = state?.tx_frequency ?? state?.frequency;
  if (tx == null) return null;
  const off = (f) => Math.abs(f.frequency - tx);
  return (
    frequencies.filter((f) => f.receive_only && off(f) < 5000).sort((a, b) => off(a) - off(b))[0] ?? null
  );
}

export default function QuickTune({ client, frequencies, state, onAuthError, onUnsupported }) {
  const { run, pending, error } = useAction({ onAuthError, onUnsupported });
  if (frequencies.length === 0) return null;
  const groups = [...new Set(frequencies.map((f) => f.group))];

  return (
    <div className="card">
      <h2>Common frequencies</h2>
      {groups.map((group) => (
        <div className="quick-group" key={group} role="group" aria-label={group}>
          <h3>{group}</h3>
          <div className="btn-row" style={{ flexWrap: "wrap" }}>
            {frequencies
              .filter((f) => f.group === group)
              .map((f) => {
                const active = state?.frequency === f.frequency && state?.tx_frequency == null;
                return (
                  <button
                    type="button"
                    key={f.name}
                    className={`preset-btn${active ? " active" : ""}`}
                    aria-pressed={active}
                    disabled={pending || state?.transmitting}
                    title={[f.notes, f.receive_only && "Receive only"].filter(Boolean).join(" · ") || undefined}
                    onClick={() => run(() => client.applyFrequency(f.name))}
                  >
                    <span className="preset-name">{f.name}</span>
                    <span className="preset-freq">
                      {mhz(f.frequency)}
                      {f.receive_only && " RX"}
                    </span>
                  </button>
                );
              })}
          </div>
        </div>
      ))}
      <p className="muted">
        RX means receive only: the server will not transmit there. Weather channels differ by area, so
        try each until you hear one.
      </p>
      {pending && (
        <p className="muted" role="status">
          Working… a radio that restarts to change channel takes about 15 seconds.
        </p>
      )}
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

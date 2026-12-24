// The radio's OWN menu settings (ADR 0189): squelch, mic gain and the like, stored in the radio.
// Everything else on this screen edits the server's radio.toml.
//
// Nothing is read until asked. Even a read makes the radio ignore PTT for about six seconds, so
// opening the Settings screen must not cost a transmission. The form is drawn entirely from what the
// server sends, so a setting added there needs no change here.

import { useState } from "react";
import { useAction } from "../actions.js";

export default function RadioSettingsPanel({ client, transmitting = false, onAuthError }) {
  const [settings, setSettings] = useState(null);
  const [edited, setEdited] = useState({}); // key -> new value
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(null); // "read" | "save"
  const { run, pending, error } = useAction({ onAuthError });

  const go = async (kind, call) => {
    setSaved(false);
    setBusy(kind);
    const body = await run(call);
    setBusy(null);
    if (!body) return; // the error is shown, and any edits are kept
    setSettings(body.settings);
    setEdited({});
    setSaved(kind === "save");
  };

  const change = (setting, value) => {
    setSaved(false);
    setEdited((prev) => {
      const next = { ...prev };
      if (value === setting.value) delete next[setting.key];
      else next[setting.key] = value;
      return next;
    });
  };

  const count = Object.keys(edited).length;
  const groups = [...new Set((settings ?? []).map((s) => s.group))];

  return (
    <div className="card radio-settings">
      <h2>Radio settings</h2>
      <p className="muted">
        These are stored in the radio itself. Reading them stops it transmitting for about 6 seconds.
      </p>

      {groups.map((group) => (
        <fieldset key={group} className="radio-settings-group" disabled={pending}>
          <legend>{group}</legend>
          {settings
            .filter((s) => s.group === group)
            .map((s) => (
              <div key={s.key} className="setting-field">
                <div className="setting-head">
                  <label className="setting-label" htmlFor={`radio-${s.key}`}>
                    {s.label}
                  </label>
                  {s.key in edited && <span className="setting-dirty" title="unsaved change" />}
                </div>
                <div className="setting-control">
                  <select
                    id={`radio-${s.key}`}
                    aria-describedby={`radio-${s.key}-help`}
                    value={edited[s.key] ?? s.value}
                    onChange={(e) => change(s, Number(e.target.value))}
                  >
                    {s.options.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
                <p id={`radio-${s.key}-help`} className="setting-desc muted">
                  {s.description}
                </p>
              </div>
            ))}
        </fieldset>
      ))}

      {count > 0 && (
        <p>
          Saving restarts the radio. It takes about 15 seconds, and it can’t receive or transmit
          meanwhile.
        </p>
      )}
      <div className="radio-settings-actions">
        {count > 0 && (
          <>
            <button
              type="button"
              className="primary"
              disabled={pending || transmitting}
              onClick={() => go("save", () => client.updateRadioSettings(edited))}
            >
              {busy === "save"
                ? "Saving and restarting…"
                : `Save ${count} change${count === 1 ? "" : "s"} to radio`}
            </button>
            <button type="button" disabled={pending} onClick={() => setEdited({})}>
              Discard
            </button>
          </>
        )}
        {count === 0 && (
          <button
            type="button"
            disabled={pending || transmitting}
            onClick={() => go("read", () => client.radioSettings())}
          >
            {busy === "read" ? "Reading…" : settings ? "Read again" : "Read from radio"}
          </button>
        )}
      </div>
      {transmitting && <p className="muted">On air: available when the transmission ends.</p>}
      {saved && (
        <div className="notice" role="status">
          Saved. The radio restarted and confirmed the new settings.
        </div>
      )}
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

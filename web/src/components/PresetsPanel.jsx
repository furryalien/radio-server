// The channel editor (ADR 0190): add, change and remove the repeaters the Channels card tunes to.
//
// The [[presets]] list is saved whole, like the Mumble servers, but takes effect at once: a preset is
// only read when it is tapped, so there is nothing to restart. A refused save keeps every edit.

import { useCallback, useEffect, useState } from "react";
import { useAction } from "../actions.js";
import { rowProblem, rowSummary, toHz, toPreset, toRow, usualOffset } from "../channels.js";

function Field({ label, children }) {
  return (
    <label className="mumble-field">
      <span className="mumble-field-label">{label}</span>
      {children}
    </label>
  );
}

function ChannelEditor({ row, choices, problem, open, onToggle, onChange, onRemove, onMoveUp }) {
  const set = (changes) => onChange({ ...row, ...changes });
  const setRx = (rx) => {
    // Follow the band's usual offset until the operator types one of their own.
    const untouched = !row.offset || toHz(row.offset) === toHz(usualOffset(row.rx));
    set({ rx, ...(row.shift && untouched ? { offset: usualOffset(rx) || row.offset } : {}) });
  };
  const setShift = (shift) => set({ shift, offset: shift ? row.offset || usualOffset(row.rx) : "" });
  const tx = row.shift && !rowProblem(row) ? toPreset(row).tx_frequency : null;

  return (
    <details className="channel" open={open} onToggle={(e) => onToggle(e.currentTarget.open)}>
      <summary>
        <span className="channel-name">{row.name || "New channel"}</span>
        <span className="channel-summary muted">{rowSummary(row)}</span>
      </summary>
      <div className="mumble-entry-grid">
        <Field label="Name">
          <input type="text" maxLength={64} value={row.name} onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label="Receive (MHz)">
          <input
            type="text"
            inputMode="decimal"
            placeholder="441.825"
            value={row.rx}
            onChange={(e) => setRx(e.target.value)}
          />
        </Field>
        <Field label="Shift">
          <select value={row.shift} onChange={(e) => setShift(Number(e.target.value))}>
            <option value={0}>Simplex</option>
            <option value={1}>+ (transmit above)</option>
            <option value={-1}>− (transmit below)</option>
          </select>
        </Field>
        {row.shift !== 0 && (
          <Field label="Offset (MHz)">
            <input
              type="text"
              inputMode="decimal"
              value={row.offset}
              onChange={(e) => set({ offset: e.target.value })}
            />
          </Field>
        )}
        <Field label="PL tone sent (Hz)">
          <select
            value={row.tx_tone ?? ""}
            onChange={(e) => set({ tx_tone: e.target.value === "" ? null : Number(e.target.value) })}
          >
            <option value="">None</option>
            {choices.tx_tone.map((tone) => (
              <option key={tone} value={tone}>
                {tone.toFixed(1)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Bandwidth">
          <select value={row.mode} onChange={(e) => set({ mode: e.target.value })}>
            {choices.mode.map((mode) => (
              <option key={mode} value={mode}>
                {mode === "NFM" ? "Narrow (NFM)" : "Wide (FM)"}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Power">
          <select value={row.power ?? ""} onChange={(e) => set({ power: e.target.value || null })}>
            <option value="">Leave as set</option>
            {choices.power.map((level) => (
              <option key={level} value={level}>
                {level[0].toUpperCase() + level.slice(1)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Notes">
          <input type="text" maxLength={200} value={row.notes} onChange={(e) => set({ notes: e.target.value })} />
        </Field>
      </div>
      {tx != null && <p className="muted">Transmits on {(tx / 1e6).toFixed(4)} MHz.</p>}
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      <div className="btn-row">
        {onMoveUp && (
          <button type="button" className="link" onClick={onMoveUp}>
            Move up
          </button>
        )}
        <button type="button" className="link" onClick={onRemove}>
          Remove channel
        </button>
      </div>
    </details>
  );
}

export default function PresetsPanel({ client, onAuthError }) {
  const [rows, setRows] = useState(null);
  const [choices, setChoices] = useState(null);
  const [openIds, setOpenIds] = useState(new Set());
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState(false);
  const [checked, setChecked] = useState(false); // show problems only once a save was tried
  const { run, pending, error } = useAction({ onAuthError });

  const show = (body) => {
    setRows(body.presets.map(toRow));
    setChoices(body.choices);
    setOpenIds(new Set());
    setDirty(false);
    setChecked(false);
  };

  const load = useCallback(
    () =>
      run(async () => {
        show(await client.presetList());
        setSaved(false);
      }),
    [client, run],
  );

  // The client object is rebuilt on every parent render, so key the load on the mount alone: a
  // reload here would throw away what is being typed.
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const edit = (change) => {
    setSaved(false);
    setDirty(true);
    setRows(change);
  };
  const toggle = (id, open) =>
    setOpenIds((prev) => {
      if (prev.has(id) === open) return prev;
      const next = new Set(prev);
      if (open) next.add(id);
      else next.delete(id);
      return next;
    });
  const add = () => {
    const row = toRow();
    edit((prev) => [...prev, row]);
    toggle(row.id, true);
  };
  const moveUp = (index) =>
    edit((prev) => {
      const next = [...prev];
      [next[index - 1], next[index]] = [next[index], next[index - 1]];
      return next;
    });

  const save = () => {
    const bad = rows.filter(rowProblem);
    setChecked(true);
    if (bad.length) {
      bad.forEach((row) => toggle(row.id, true));
      return;
    }
    run(async () => {
      show(await client.savePresetList(rows.map(toPreset)));
      setSaved(true);
    });
  };

  return (
    <details className="settings-group">
      <summary>
        Channels and repeaters
        {rows && (
          <span className="settings-group-count muted">
            {rows.length} channel{rows.length === 1 ? "" : "s"}
          </span>
        )}
      </summary>
      <div className="settings-group-body">
        <p className="muted">
          These appear on the Channels card, ready to tap. They are stored by this server, not in the
          radio’s own memory channels. Changes work as soon as you save.
        </p>
        {rows?.length === 0 && <p className="muted">No channels yet.</p>}
        {rows && (
          <div>
            {rows.map((row, index) => (
              <ChannelEditor
                key={row.id}
                row={row}
                choices={choices}
                problem={checked ? rowProblem(row) : null}
                open={openIds.has(row.id)}
                onToggle={(open) => toggle(row.id, open)}
                onChange={(next) => edit((prev) => prev.map((r) => (r.id === row.id ? next : r)))}
                onRemove={() => edit((prev) => prev.filter((r) => r.id !== row.id))}
                onMoveUp={index > 0 ? () => moveUp(index) : null}
              />
            ))}
          </div>
        )}
        {saved && (
          <div className="notice" role="status">
            Saved. The Channels card is up to date.
          </div>
        )}
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        <div className="btn-row">
          {rows ? (
            <>
              <button type="button" onClick={add} disabled={pending}>
                Add channel
              </button>
              <button type="button" className="primary" onClick={save} disabled={!dirty || pending}>
                {pending ? "Saving…" : "Save channels"}
              </button>
              {dirty && (
                <button type="button" className="link" onClick={load} disabled={pending}>
                  Discard changes
                </button>
              )}
            </>
          ) : (
            <button type="button" onClick={load} disabled={pending}>
              {pending ? "Loading…" : "Try again"}
            </button>
          )}
        </div>
      </div>
    </details>
  );
}

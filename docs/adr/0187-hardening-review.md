# ADR 0187 — A hardening review: limits that hold, files that survive, an API that is not a shell

Status: Accepted

## Context

A review of the whole tree for safety, security and quality. Every finding below was reproduced
against the running code on the mock backend before it was changed. No radio hardware was used.

## What was wrong, and what was decided

### Safety limits could be switched off by a number

`NaN` parses as a float and compares false to everything, so `tx.tot = nan` passed the "must be
positive" check and then never timed out. The same held for `uvk5.tot`, `station.id_interval` and
`controller.session_timeout`. **Every numeric setting now rejects NaN and infinity**, and ports must
be 1–65535.

`POST /transmit` accepted empty bodies, half samples and a 60 MB clip. It now answers **`422`** for
PCM that is not whole samples and **`413`** for a clip longer than the transmitter time-out.

### The LAN token was a shell

`PATCH /settings` could write `server.restart_command`, and `POST /server/restart` runs it. It could
also point `server.web_dir` at any directory, and choose the `dtmf.multimon_bin` executable and the
`logging.path` file. The token is meant to grant the radio, not the host. **Those four keys are now
host-only**: `GET /settings` still shows them, with `"editable": false`, and `PATCH` refuses them.
They are changed in `radio.toml`.

This is a behaviour change: the settings screen can no longer edit them.

### Config files could be lost

`radio.toml` and `radio-secrets.toml` were truncated and rewritten in place, so a full disk or power
cut mid-write lost the station's credentials. They are now written to a temporary file, synced and
renamed over the original, keeping mode, owner and symlink. If the directory is not writable the old
in-place write is used and logged. A lock stops two simultaneous saves from dropping one another.

### Saving any setting declared every radio

`PATCH /settings` carried and wrote the defaults of every backend. Presence is what declares a backend
(ADR 0074), so changing the CW speed on a mock station added `[baofeng]` and `[kv4p]` to `radio.toml`,
offered both as switch targets, and made `GET /radio/backends` answer `500` until a restart, because
`uvk5` has required keys. Only declared backends are now carried and saved. Setting one key of a
backend whose required keys are missing is a `400` naming the missing one; it used to report success
and save nothing. Blocks already written by an earlier save are left alone: delete any you do not use.

### A fresh install did not boot

`radio.toml.example` holds a `[uvk5]` block with its required keys commented out. The block's presence
declared the backend, so startup validated it and stopped with `uvk5.frequency is not set`, even on the
mock backend. An inactive block missing a required key is now treated as not configured, and logged.
The selected backend still fails loud. The cost: a forgotten key in a spare radio's block removes it
from the switch list with a log line, not a refusal to start.

### Credentials

- A non-ASCII bearer token or code raised inside `compare_digest` and returned a `500`. It is a `401`.
- An operator-chosen API token must be at least 16 printable ASCII characters with no spaces.
  Tokens already in use are not re-checked.
- A fixed login code must be ASCII digits; full-width digits were accepted and could never be keyed.
- **Five wrong six-digit codes over the air suspend DTMF logins for 60 seconds.** Without a limit, a
  fixed code (ADR 0083) could be searched by anyone on frequency. The cost is that someone on
  frequency can hold DTMF logins closed. That is accepted: the web UI's login is unaffected.

### The HTTP and WebSocket surface

- Request bodies are read before authentication, so an unauthenticated client could send any amount.
  Bodies are capped at 1 MiB (`/transmit` has its own cap, above).
- Responses carry a Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff` and `no-referrer`;
  JSON is `no-store`. `script-src` must allow `data:` because Vite inlines the audio worklets that way.
- `/docs` and `/redoc` are gone: they loaded scripts from a CDN and were open without a token.
  `GET /openapi.json` remains and needs the token.
- A scan is limited to 10,000 channels, and frequencies must be positive.
- A malformed first message or a text frame on a talk socket closes `1003` instead of raising.

### Threads and the network

- `EventHub.publish` is called from worker threads but wrote to asyncio queues directly. It now
  hands off with `call_soon_threadsafe`.
- The D-STAR client accepted UDP from any address. It now takes packets only from the gateway's.
- The service fetcher read unlimited responses and let `HTTPException` escape. It is capped at 1 MiB.

### Dependencies and tooling

`anyio` and `certifi` move past published advisories, and `npm audit fix` applies the non-breaking
web fixes. The installers and updater use `npm ci`, so a deployment builds what was locked.

## Not fixed

- **`protobuf` 3.20.3** has a published advisory. It arrives with the `mumble` extra.
- **Eight npm advisories** remain, in the build and test tools; they need a breaking major upgrade.
- **The token crosses the LAN in clear text** unless the server is behind TLS (see
  [deployment.md](../deployment.md)).
- **Nothing here was run against a real radio.** The new checks sit above the backends, but the
  D-STAR source filter in particular should be watched on the first live link.

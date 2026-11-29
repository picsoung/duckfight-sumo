# Run a competition through a network outage

Prepare the kit while online. Keep the designated runner platform and container
image unchanged. The kit contains private models and an operator credential;
keep its files with organizers.

## Prepare and download

In Admin → Games & queue → Offline operation, select a published, locked bracket
and choose **Prepare private offline kit**. Finish outstanding game reviews first.
This reserves official execution and downloads `duckfight-offline-access.json`.
Online games cannot run during the handoff; other event administration remains available.

From the simulator repository:

```sh
uv sync --locked --group dev
docker build -f Dockerfile.runner -t duckfight-runner:local .
uv run python -m duckfight.portal_offline download \
  /absolute/private/path/duckfight-offline-access.json --output offline-kit
uv run python -m duckfight.portal_offline status offline-kit
```

Download verifies model parts, complete model hashes and pinned browser assets.
Retry the same command to resume. Finish before disconnecting. Arena assets use
the exporting deploy's immutable URL. If the access file is lost, revoke the
session and prepare another: the server cannot recover its plaintext credential.

The kit includes locked models, field, rules, theme, current bracket decisions and
arena renderer. It is a continuation kit, not a full database/account backup;
earlier online replay bytes are not copied into it.

## Display and run one game

In one terminal:

```sh
uv run python -m duckfight.portal_offline serve offline-kit --port 8010
```

Open `http://127.0.0.1:8010/arena-demo/live.html?game=GAME_ID`. This loopback-only,
read-only display reuses the hosted arena's live/replay renderer, sound, countdown,
cameras and broadcast controls. It exposes neither models nor the credential.

Use `status` to find a ready game and its two entry IDs. In another terminal:

```sh
uv run python -m duckfight.portal_offline run offline-kit GAME_ID
uv run python -m duckfight.portal_offline accept offline-kit
```

Each game uses frozen files, rules, engine and platform. Seeds derive from the
game ID, exported base seed and attempt number. The existing sandboxed CPU runner
produces the physics and replay evidence; its container receives no signing key
or portal credential. Docker is the default. `--trusted-local-process` is for
development with bundled trusted references only.

`accept` records a simulator win and advances the local bracket once. A draw
requires the published tie-break procedure and an explicit recorded outcome:

```sh
uv run python -m duckfight.portal_offline accept offline-kit \
  --winner-entry ENTRY_ID --reason 'How the published tie-break was applied'
```

The native draw remains in the evidence; its bracket resolution is separate.
For failed/interrupted attempts or withdrawing teams:

```sh
uv run python -m duckfight.portal_offline void offline-kit \
  --reason 'Why this attempt is void and must be retried'
uv run python -m duckfight.portal_offline forfeit offline-kit GAME_ID \
  --losing-entry ENTRY_ID --reason 'Why this team is withdrawing'
```

Review a pending attempt before starting another. An interruption never becomes
a loss. A void permits a retry with its next committed seed; forfeits are labeled
administrative. The private journal survives restart. Its hash chain and HMAC
signatures detect altered/reordered decisions. They authenticate the trusted
operator's records; they do not independently attest that physics was executed.

## Synchronize and publish

```sh
uv run python -m duckfight.portal_offline sync offline-kit
```

Sync uploads signed decisions and bounded, checksum-verified replay parts.
Retrying after interruption is safe. Staging does not publish or advance results.

An admin chooses **Load synced decisions for review**, checks pairings, scores,
organizer reasons and replay readiness, then chooses **Import reviewed decisions**.
The server reconciles each decision with the locked bracket in journal order.
Conflicting pairings, models, seeds, platform or evidence are rejected. Duplicate
imports do not advance a game twice.

After every local decision is synchronized and imported, end the session with a
recorded reason. This releases online controls and removes the stale-board notice.
Revocation deliberately rejects remaining unimported results. Retain private kit
files for audit rather than publishing models or credentials.

## Rehearse

From the website repository, with its loopback development harness running:

```sh
node scripts/club-rehearsal.mjs --offline
```

This tests download → native match → signed decision → replay sync → admin import.
The November 26 rehearsal passed using bundled reference walkers with explicit
trusted local execution. Repeat with the actual Docker image and stage platform
before relying on it for participant uploads.

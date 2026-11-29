# Competition portal runner

The standalone simulator remains usable without the portal. This optional worker
connects the existing CPU referee to the organizer's Netlify competition desk.
It validates submitted ONNX models, runs matches/evaluations, streams computed
poses and uploads replay evidence. An admin still confirms official results.

## Prepare the designated machine

```sh
uv sync --locked --group dev
docker build -f Dockerfile.runner -t duckfight-runner:local .
uv run python -m duckfight.portal_worker \
  --portal https://YOUR-PORTAL-HOST \
  --token-file /absolute/private/path/runner-token \
  --runner stage-runner
```

The credential file contains the same random secret as the portal's
`CLUB_WORKER_TOKEN`. Restrict it to its owner. Do not put it in a policy, image,
shared run bundle, shell history or Git. HTTPS is required except on loopback;
redirects are refused so credentials stay on the configured origin.

Announce the platform before submissions open and lock the same platform in the
competition rules. `Linux/arm64` containers and `Darwin/arm64` host processes are
different runtimes; do not assume their physics outcomes are interchangeable.
The image installs the committed dependency lock. Record and use its image digest
for the stage runner after the isolated rehearsal passes.

## Isolation and recovery

The controller alone holds the portal credential. Each policy job runs in a
separate non-root Docker container with no network, a read-only root filesystem
and model inputs, dropped capabilities, bounded CPU/RAM/processes and a temporary
filesystem. The sandbox receives no portal or platform credentials.
On a root-run Linux controller, jobs use UID/GID 10001 and their private input
and output directories are assigned to that user before launch. A regular
controller uses its own unprivileged UID/GID so bind-mounted output stays writable.

The worker verifies every model chunk and the frozen whole-file checksum.
Reports retain a bounded ONNX metadata summary (up to 32 small entries within
16 KiB), with an omitted-entry count when needed. The original uploaded file
and its checksum remain intact; arbitrary training notes cannot overflow status
updates, match manifests or evaluation reports.
External ONNX weights are rejected before ONNX Runtime loading. The authoritative
simulator produces results; training fitness and browser animation never choose
the winner. Replay artifacts are published only after complete checksums pass.

The worker renews a short job lease. After interruption another worker can reclaim
an expired lease with a new attempt token; stale attempts cannot publish results.
Voiding or forfeiting a game revokes its lease. Failed native execution remains a
failed/void attempt and does not automatically become a loss. `--once` exits
unsuccessfully if its job fails, which makes operator rehearsals fail visibly.

`--trusted-local-process` explicitly disables container isolation. Use it only
for development with bundled reference policies. Never use it for untrusted
participant models. Passing that mode does not establish stage readiness.

## Check before opening submissions

Run `uv run pytest tests/test_portal_runner.py`, rebuild the image, then complete
the portal's `scripts/club-rehearsal.mjs` against its loopback development harness.
Repeat on the hosted preview with the actual designated stage platform. Interrupt
a job, verify lease recovery, check the live arena and download the recorded round.
Keep the existing standalone match UI available while the hosted workflow is being
rehearsed. The [offline operator kit](OFFLINE_OPERATION.md) exports locked models,
rules, bracket and arena for an outage, then stages signed decisions for admin
review/import. The lightweight competition-record JSON remains metadata only.

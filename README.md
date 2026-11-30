# DuckFightClub Sumo

Run two Microduck policies in a shared MuJoCo arena, watch them fight live, and
inspect the referee's result. This is the participant kit for
[DuckFightClub](https://duckfight.club/participate).

**Joining the December 1 hackathon?** Start with the
[team guide](docs/HACKATHON.md). It takes you from a ready-made fighter to a
CPU optimization experiment and a submission-ready ONNX. A
[short French brief](docs/CHALLENGE_BRIEF_FR.md) is available for the event.

**Included:** the full local match UI, two official walking policies, the robot
model and collision meshes, crowd, logos, fonts, Three.js, CPU evaluator,
validation tool, and an example that embeds a walker inside an autonomous ONNX
fighter. Running a match needs no GPU, PyTorch, Node.js, accounts, or separate
Microduck checkout. Initial dependency installation needs internet access.

**Training status:** CPU tactical parameter search is available as an experimental
participant example. It tunes five commander parameters through actual bouts,
with the walking network frozen. It is not neural-network fine-tuning or PPO.
A GPU sumo PPO environment and a competitive learned sumo checkpoint are not
included yet. The bundled fighters remain trained walkers with scripted tactics.

## Run your first match

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.
Python 3.12 is required; uv can install it if it is missing.

```bash
git clone --branch v0.2.0 --depth 1 https://github.com/picsoung/duckfight-sumo.git
cd duckfight-sumo
uv sync --locked
uv run duckfight fetch-baselines
uv run duckfight serve
```

Open **http://127.0.0.1:8000** and click **Run exhibition**. The models are copied
from the bundled assets with hash checks; no model download is required. Upload
your own `.onnx` for either corner. Each bout has a 3–2–1 countdown, bell,
live physics, ring-out or timeout verdict, and a saved replay. Camera presets,
slow motion, and fullscreen broadcast view are included.

The exhibition uses a 0.5 m radius, 30 seconds, and seed 2 to encourage contact.
Normal practice opens at a 1 m radius and 30 seconds. These are **practice
settings**, not an announcement of final tournament settings. Change radius,
time, seed or mode in the UI. Final event dimensions, compute limits, submission
deadline and drawn-bracket-match procedure must be announced before policy lock.

## Bring a fighter

- [Rules and scoring](docs/RULES.md)
- [Exact observations, actions and ONNX requirements](docs/POLICY_CONTRACT.md)
- [Local UI, command-line matches and evaluation](docs/TESTING.md)
- [Combine a sumo commander and a walking policy](examples/README.md)
- [Training resources and current gaps](training/README.md)
- [Beginner CPU training tutorial](training/CPU_TUTORIAL.md)
- [Hackathon team guide](docs/HACKATHON.md)
- [Submission checklist and team template](docs/SUBMISSION.md)
- [Asset sources and licenses](THIRD_PARTY.md)

```bash
uv run duckfight validate policies/my-fighter.onnx
uv run duckfight evaluate \
  --a policies/my-fighter.onnx \
  --b policies/velstand.onnx --b-strategy counter \
  --radius 1 --time-limit 30 --seeds 1 2 3 4 5 \
  --output runs/my-evaluation.json
```

Evaluation plays every seed on both starting sides. Use several opponents and
fresh seeds; one attractive replay does not measure strength. Results depend on
platform and pinned dependencies. Official event runs must use one announced
runner platform. Policies and model snapshots are frozen into each saved match.

## Organizer portal integration

The optional [portal runner](docs/PORTAL_RUNNER.md) connects this CPU referee to
the DuckFightClub competition desk for model validation, evaluations, live games
and replay uploads. Local training and the match UI still work without an account.

## Development

```bash
uv sync --locked --group dev
uv run pytest
# Optional, if Node.js is installed:
node --test tests/*.test.mjs
uv build --wheel
```

The wheel includes the model, example walkers and browser assets. Source
versions are pinned in `src/duckfight/assets/manifest.json`. The original
DuckFightClub application code is Apache-2.0; models, brands, fonts and upstream
components keep their separate terms in [THIRD_PARTY.md](THIRD_PARTY.md).

Workshop examples and tutorials are in the source checkout/ZIP. Use the
[v0.2.0 release](https://github.com/picsoung/duckfight-sumo/releases/tag/v0.2.0)
when sharing a fixed kit with a team. Initial dependency installation needs
internet; robot models and browser assets are bundled for local use afterward.

# DuckFightClub: start here

For teams joining **Physical AI Builders Day, Paris, 1 December 2026**.
Build a fighter, watch a match, change its strategy, then try CPU optimization.
The organizer runs the final policies; physical robots are not required.

Use **kit v0.2.0** so teammates have the same code, assets and dependency lock.

- [Download the complete source kit](https://github.com/picsoung/duckfight-sumo/releases/download/v0.2.0/duckfightclub-hackathon-kit-v0.2.0.zip)
- [Download just the starter fighter](https://github.com/picsoung/duckfight-sumo/releases/download/v0.2.0/rookie-starter.onnx)
- [Fiche équipes en français](CHALLENGE_BRIEF_FR.md)
- [Full CPU exercise](../training/CPU_TUTORIAL.md) · [Submission checklist](SUBMISSION.md)

## 1. Install and check your laptop

You need Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and a
browser. The project uses Python **3.12**; uv can install it. No GPU, CUDA,
PyTorch, Node.js or account is needed for local practice. Install dependencies
before arriving: the first setup needs internet. Robot models, walking policies,
fonts and browser assets are already included.

```sh
git clone --branch v0.2.0 --depth 1 https://github.com/picsoung/duckfight-sumo.git
cd duckfight-sumo
uv sync --locked
uv run duckfight fetch-baselines
uv run duckfight validate examples/baselines/rookie-starter.onnx
```

Using the ZIP instead? Extract it and open a terminal in the folder containing
`README.md` and `pyproject.toml`. Start at `uv sync --locked`; Git is not needed
for this route. The commands are single lines and also work in PowerShell.

The check should report `"valid": true`, `"contract": "sumo_v1"`, input
`[1,72]` and output `[1,14]`. The walking policies are copied into `policies/`
from bundled, checksummed files; no Hugging Face account or model download is
needed. Keep this terminal in the repository folder for the remaining commands.

## 2. See a fight before changing anything

```sh
uv run duckfight serve
```

Open **http://127.0.0.1:8000** and choose **Run exhibition**. It uses the two
bundled walkers with fixed tactics. Let the countdown finish and watch the
referee's result. Camera moves, sound and fullscreen are optional controls.

Then upload `examples/baselines/rookie-starter.onnx` into either corner for
your own practice match. It contains both a simple fighting commander and the
pretrained Alpha Walking network. Selecting the file selects its fighting
behavior, so the organizer can start the match immediately.

For the exercises below, use **0.5 m radius and 30-second bouts**, matching the
exhibition. Normal UI practice defaults to a larger 1 m ring: change it when
comparing the same experiment. These are practice settings. The
[competition desk](https://duckfight.club/club/) and organizer announcements
will confirm tournament rules, drawn-match procedure and policy cutoff.

## 3. Make your first change

Leave the arena terminal running. Open a second terminal in the same repository
folder, export a different commander, and validate it:

```sh
uv run python -m examples.make_fighter --walker policies/alpha_walking.onnx --speed 0.4 --turn-gain 2 --turn-limit 0.8 --edge-margin 0.16 --alignment-floor 0 --output policies/my-first-sumo.onnx
uv run duckfight validate policies/my-first-sumo.onnx
```

Upload `policies/my-first-sumo.onnx` into the match UI. Compare it with the
starter and another walking opponent. The editable source is
[`examples/make_fighter.py`](../examples/make_fighter.py); the starter's five
values are in [`rookie-parameters.json`](../examples/baselines/rookie-parameters.json).

| Change | What it affects |
| --- | --- |
| `speed` | Forward movement requested from the walker |
| `turn_gain` / `turn_limit` | How strongly the duck turns toward its target |
| `edge_margin` | When to target the center instead of the opponent |
| `alignment_floor` | How much forward movement remains when poorly aligned |

The ONNX includes the commander, walker and normalization. Your Python code is
not called during a bout. Keep the referee, robot, physics and observation
contract unchanged; make your fighter better inside the participant controller.

## 4. Try the laptop training exercise

This searches five tactical parameters through real MuJoCo bouts. The walking
network stays frozen. It is not neural-network fine-tuning, PPO or self-play,
and a completed search is not proof that the selected fighter is stronger.

```sh
uv run python -m examples.train_fighter --generations 3 --population 8 --workers 2 --train-seeds 1 2 --test-seeds 101 102 103 104 105 --radius 0.5 --time-limit 30 --output runs/my-first-training
```

Allow the command to finish; it prints a progress record after each generation
and a final result with elapsed time. Runtime varies by laptop and bout length.
Use `--workers 1` on a busy machine. Every seed is played from both starting
sides. Training and test seeds must be different. Test results are measured
only after selection and never choose the checkpoint.

Your run contains:

| File | Use |
| --- | --- |
| `initial.onnx` | Starting fighter for this run |
| `best.onnx` | Fighter selected on training results |
| `parameters.json` | Selected commander values |
| `training.json` | Training history, held-out results, actual rules and runtime |

Compare `initial_held_out` and `best_held_out` in `training.json`. Keep losses,
draws, faults and voids visible. The [earlier pilot](../training/PILOT_2026-11-25.md)
completed but did not improve held-out fighting; the exercise is experimental.

## 5. Test another opponent and watch the exported fighter

```sh
uv run duckfight validate runs/my-first-training/best.onnx
uv run duckfight evaluate --a runs/my-first-training/best.onnx --b policies/alpha_walking.onnx --b-strategy pressure --radius 0.5 --time-limit 30 --seeds 201 202 203 --output runs/my-first-training/other-opponent.json
```

Upload `best.onnx` into either corner of the local UI and run a match at the
same radius/time limit. Try the opposite side too. The source, practice seeds
and scores help explain your experiments; official results use the organizer's
designated runtime and rules. A visually impressive replay is not a benchmark.

## 6. Prepare an entry

Keep a copy of a working policy before continuing experiments. Follow the
[submission checklist](SUBMISSION.md): one self-contained ONNX, at most 32 MiB,
plus a short strategy description and testing evidence for the hackathon entry.
The policy upload and the hackathon project entry are separate steps.

No deadline is set by this kit. Check the organizer's confirmed division and
submission instructions. You can finish the local exercise without signing in.

## If something stops you

| Symptom | Next step |
| --- | --- |
| `uv` is not found | Finish the official installation, reopen your terminal and try again. |
| Python version error | Run `uv python install 3.12`, then repeat `uv sync --locked`. |
| `No module named examples` | Open the source/ZIP repository folder, not a wheel-only install or the upstream RL checkout. Use `python -m` as shown. |
| Port 8000 is occupied | Run `uv run duckfight serve --port 8001` and open port 8001 instead. |
| Output already exists | Choose a new file/run name. Exports deliberately preserve existing work. |
| Training is slow | Use one worker or fewer generations/population (minimum population: 4). Keep settings comparable. |
| Most fights draw | That is a valid outcome. Try other opponents and parameter values; keep the actual scores. |
| Training is unavailable on your laptop | Edit/export parameters by hand or use the ready-made starter and focus on tests and strategy. |
| A match is void or a policy faults | Read the error, validate the ONNX and retry a fresh practice run. Do not count a failed simulation as a win. |

Rules: [simulator/referee](RULES.md). Interface: [observations/actions](POLICY_CONTRACT.md).
More experiments: [CPU tutorial](../training/CPU_TUTORIAL.md).

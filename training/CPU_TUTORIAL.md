# Train sumo tactics on a laptop

This experimental exercise trains a small tactical controller through CPU
MuJoCo matches. It uses the cross-entropy method: sample parameters, fight,
keep the better candidates, and sample again around them. The walking network
is already trained and stays frozen. No GPU or PyTorch is required.

The learned values belong to a scripted controller family. This is not PPO,
backpropagation, new walking skills or a trained neural sumo champion. A run
can finish without improving over its starting controller. Check the actual
win/loss/draw results before describing it as stronger.

## 1. Setup and a first fight

From the cloned repository:

```bash
uv sync --locked --group dev
uv run duckfight fetch-baselines
uv run duckfight serve
```

Open http://127.0.0.1:8000 and run an exhibition. Confirm the robots, countdown
and referee work before training. The basic exercise uses a 0.5 m ring radius
and 30-second limit, matching the exhibition dimensions. These remain practice
settings; final competition settings need separate confirmation.

You can also upload the ready-made
[`rookie-starter.onnx`](../examples/baselines/rookie-starter.onnx). It is the
scripted starting controller used below, with its walker included.

## 2. Understand the commander

`examples/make_fighter.py` reads the opponent's relative position and the vector
back to the center. Near the edge, it targets the center. Otherwise, it targets
the opponent. It feeds movement commands into the frozen walker.

| Parameter | What to try |
| --- | --- |
| `speed` | Approach and push faster or more slowly |
| `turn_gain` | React more strongly to a target off to one side |
| `turn_limit` | Cap the requested yaw rate |
| `edge_margin` | Turn back toward the center sooner or later |
| `alignment_floor` | Slow down when the duck is not facing its target |

For example, export a hand-chosen controller first:

```bash
uv run python -m examples.make_fighter \
  --walker policies/alpha_walking.onnx \
  --speed 0.45 --turn-gain 2 --turn-limit 0.8 \
  --edge-margin 0.12 --alignment-floor 0 \
  --output policies/my-first-sumo.onnx
uv run duckfight validate policies/my-first-sumo.onnx
```

Upload that file in the match UI. It uses `sumo_v1` and makes its own tactical
decisions, so the UI's tactics selector is disabled for it. Both the commander
and the walking weights are inside the file; Python is not called during a bout.

## 3. Run CPU parameter search

```bash
uv run python -m examples.train_fighter \
  --generations 3 --population 8 --workers 2 \
  --train-seeds 1 2 --test-seeds 101 102 103 104 105 \
  --radius 0.5 --time-limit 30 \
  --output runs/my-first-training
```

The output directory must not already exist. Choose a new name for each run.
Default assets are bundled, so the training script does not download policies
or need an account. Fewer workers reduce CPU contention. Duration depends on
your computer and how many bouts run to the time limit.

To isolate approach and contact, add `--opponent hold`. This uses the runner's
stationary joint-target baseline instead of a walking opponent. A stationary
posture can still resist pushing and beat the starter; it is not guaranteed to
be easy. Then compare against the default walking opponent.

Each seed is played on both starting sides. Training fitness is win = 1,
draw = 0.5, loss = 0; contact participation breaks equal fitness. Faults and
simulation voids cannot be counted as training successes. These fitness values
do not modify match scoring or the referee's verdict.

The script saves a checkpoint after every generation. After selection, it tests
both the initial and selected policies on the held-out seeds. Those test scores
never select the checkpoint. Keep training and test seed lists disjoint.

## 4. Read the results

Your run contains:

- `initial.onnx`: the starting commander plus walker.
- `best.onnx`: the controller selected on training bouts, plus walker.
- `training.json`: parameters, every candidate's training results, held-out
  results, runtime, policy hashes and actual rule settings.
- `parameters.json`: the selected five values for review or rebuilding a policy.
- `candidates/`: the self-contained candidate policy files.

Compare `initial_held_out` with `best_held_out` in `training.json`. Check draws,
losses and faults as well as wins. Improving training fitness alone is not proof
that the policy learned a better fighting strategy.

## 5. Validate and test a different opponent

```bash
uv run duckfight validate runs/my-first-training/best.onnx
uv run duckfight evaluate \
  --a runs/my-first-training/best.onnx \
  --b policies/alpha_walking.onnx --b-strategy pressure \
  --radius 0.5 --time-limit 30 --seeds 201 202 203 \
  --output runs/my-first-training/other-opponent.json
```

Upload `best.onnx` into either corner of the UI for a visible match. It accepts
`[1,72]` observations and returns `[1,14]` raw joint actions. Walking normalization
and action scale are preserved.

Change the opponent, try another optimizer seed, or extend the commander logic
after the basic exercise works. Keep an independent final test set. Local scores
on different computer architectures are indicative; run the official ranking
on one pinned organizer platform.

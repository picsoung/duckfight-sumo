# Test and watch your policy

From the repository root, install with `uv sync --locked`, then copy the bundled
examples using `uv run duckfight fetch-baselines`.

## Local match UI

```bash
uv run duckfight serve
```

Open http://127.0.0.1:8000. Upload ONNX files for either corner, select the ring
and round limit, and start. Choose Single bout to run one round at a time or
Best of 3 for first-to-two. Each team file supplies its own behavior, either
as an autonomous graph or a walking policy with a [declared tactic](POLICY_CONTRACT.md#inputs).
The match freezes policy bytes; editing the file affects a later match only.

Choose Camera for Wide, Ringside, Overhead, Slow orbit, Follow fight or Director.
Dragging takes manual control. Replay supports pause, scrub and slow motion.
Broadcast view hides settings and requests fullscreen; its camera and Start
controls appear on pointer movement. Sound can be muted. Reduced-motion settings
hold automatic camera paths still. Timeout draws explicitly name the time limit.

## Command-line bout

```bash
uv run duckfight match \
  --a policies/my-fighter.onnx --b policies/velstand.onnx --b-strategy counter \
  --radius 1 --time-limit 30 --seed 2 --wins 1 --max-rounds 1 \
  --output runs/first-bout
```

Add `--realtime --countdown 3` for a paced bout. Output directories must be new.
The app's normal UI stores runs under `runs/` and lists them in Fight record.

## Evaluate across seeds and sides

```bash
uv run duckfight evaluate \
  --a policies/my-fighter.onnx \
  --b policies/velstand.onnx --b-strategy counter \
  --radius 1 --time-limit 30 --seeds 1 2 3 4 5 \
  --output runs/benchmark.json
```

Each seed runs twice with sides swapped. Reports include wins, draws, voids,
fault reasons, contact, durations, hashes and runtime/platform information.
Repeat with Alpha/Pressure and fresh seeds. During training, use different seeds
for checkpoint selection and final measurement. Local cross-platform results
are indicative; a fixed official runner must decide tournament results.

`match.json` records the referee decisions and rules; `round-N.npz` stores
actions/poses and `scene.mjb` preserves the compiled model. Browser replays
render saved physics; they do not run a second simulation or choose a winner.

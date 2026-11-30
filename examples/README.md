# A sumo commander and walker in one ONNX file

This example takes an existing 61-input walking policy and prepends a scripted
commander. It reads the opponent and boundary observations, turns toward its
target and requests a forward velocity. Close to the edge it targets the center.
Both stages and the walker's weights/normalizer are in the exported file.

```bash
uv sync --locked --group dev
uv run duckfight fetch-baselines
uv run python examples/make_fighter.py \
  --walker policies/alpha_walking.onnx --output policies/my-fighter.onnx
uv run duckfight validate policies/my-fighter.onnx
uv run duckfight serve
```

Upload `policies/my-fighter.onnx` for one corner. It is recognized as autonomous
`sumo_v1`; the exported graph contains the commander that controls its movement.
The output still consists of 14 raw joint actions and the walker's action scale
is preserved. No Python commander is called at match time.

The default strategy is deliberately simple and **not learned or claimed competitive**.
For a ready-made autonomous upload, use
[`baselines/rookie-starter.onnx`](baselines/rookie-starter.onnx), with provenance
and rebuild instructions in [its README](baselines/README.md).
The composer also accepts speed, turn gain, turn limit, edge margin and alignment
floor. `--alignment-floor 0` reduces forward speed when the duck is not facing its
target; the default of 1 preserves the original example. Existing output files
are never overwritten.

To fit these parameters through CPU simulation, follow the
[CPU training tutorial](../training/CPU_TUTORIAL.md). This is evolutionary policy
search over the scripted controller family; the walking network stays frozen.
It does not train new locomotion weights or a neural sumo actor.

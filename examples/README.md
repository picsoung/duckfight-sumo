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
`sumo_v1`; app tactics are disabled because the commander is inside the graph.
The output still consists of 14 raw joint actions and the walker's action scale
is preserved. No Python commander is called at match time.

The strategy is deliberately simple and **not learned or claimed competitive**.
Replace it with a learned commander in a future training recipe, or train the
whole actor; export all required stages, then compare outputs and evaluate it.
The script refuses to overwrite an existing output file.

# Rookie starter

Upload `rookie-starter.onnx` into either corner of the local match UI. This is
a basic scripted sumo commander with the pretrained Alpha Walking network
embedded. It is an editable starting point, not a trained sumo champion.

It accepts `[1,72]` and returns `[1,14]` under `sumo_v1`. No additional model,
Python process or network access is needed during a match.

Rebuild it to a new filename from the repository root:

```bash
uv sync --locked --group dev
uv run python -m examples.make_fighter \
  --walker src/duckfight/assets/baselines/alpha_walking.onnx \
  --speed 0.45 --turn-gain 2 --turn-limit 0.8 \
  --edge-margin 0.12 --alignment-floor 0 \
  --output policies/rookie-rebuilt.onnx
uv run duckfight validate policies/rookie-rebuilt.onnx
```

The embedded walker comes from `pollen-robotics/microduck-policies`, revision
`236d1835b03ac7b45d962efbf2fe3a6940206112`, declared Apache-2.0. Preserve the
[asset attribution](../../THIRD_PARTY.md). Its source SHA-256 is
`e36332d383997d51401897734cd3e79cf5038406feddb18b4d57ecfb141daa6c`.
The composed starter SHA-256 is
`3e5bbe562c54a2a191c090f9e5af6ee816cce5b3f291d261777ae994f9e38733`.

[rookie-parameters.json](rookie-parameters.json) records the five commander
values. [manifest.json](manifest.json) records the policy contract and both
policy/walker fingerprints; the test suite checks the packaged starter and
rebuilds it from those values. The default composer keeps its original settings,
so use the explicit values above to reproduce this particular starter.

See the [CPU tutorial](../../training/CPU_TUTORIAL.md) and
[first pilot results](../../training/PILOT_2026-11-25.md).

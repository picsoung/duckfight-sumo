# Working on a DuckFightClub fighter

Read `README.md`, `docs/RULES.md`, `docs/POLICY_CONTRACT.md` and
`training/README.md` before changing a controller. The CPU runner is the referee;
training rewards and browser animation do not decide winners.

Use `uv sync --locked --group dev`. Test with `uv run pytest`; use
`node --test tests/*.test.mjs` for browser logic when Node is available. Models
and example walkers are already bundled. Preserve their hashes and notices.

For a participant policy, change code in `examples/` or add your own package.
Do not change the referee, robot, physics or observation contract to improve a
score. Export one self-contained ONNX accepting [1,72] and returning [1,14],
including normalization and any embedded walker. Set
`duckfight_contract=sumo_v1`. Validate with `duckfight validate`, then evaluate
several opponents over multiple seeds and both starting sides.

The kit has a scripted combined-graph example, not a GPU sumo trainer or learned
sumo baseline. Keep that distinction clear in documentation and results. Final
event settings are not frozen; use explicit matching practice settings when
reporting comparisons. Do not commit participant uploads or private run history.

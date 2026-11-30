# Policy interface

Submit a **single self-contained `.onnx` file**, at most **32 MiB** through the
local upload UI. One float32 input, one float32 output, batch size 1. The runner
supports feed-forward actors; additional recurrent-state inputs are unsupported.
It uses ONNX Runtime 1.24.4 on CPU. The uploaded file must load on this runtime;
custom operator libraries, participant Python packages, external weights, network
services and CUDA-only inference are not a supported submission bundle.

Training dependencies stay in the training environment. Include all required
normalization and preprocessing in the graph. A sumo commander that calls a
walking policy must export both together; importing a walker from Python during
training does not automatically bundle it. See the runnable combined-graph example.

## Inputs

`locomotion_v1`: `[1,61]`. A team submitting a walking policy chooses its
movement commands by setting the ONNX metadata field `duckfight_tactic` to
`pressure`, `counter`, `chase`, `retreat`, or `idle` (hold position).
The arena reads that declaration and generates the movement command each step.
For example, to enter an existing self-contained walker with Counter:

```python
import onnx

model = onnx.load("walker.onnx")
metadata = {item.key: item.value for item in model.metadata_props}
metadata["duckfight_tactic"] = "counter"
onnx.helper.set_model_props(model, metadata)
onnx.save(model, "team-counter.onnx")
```

Submit the resulting file. Changing the tactic creates a different version of
the policy. An undeclared team walker needs a new export before entering a
match. The two bundled practice opponents have fixed exhibition roles.

`sumo_v1`: `[1,72]`, with custom metadata `duckfight_contract=sumo_v1`. The actor
chooses its own actions and needs no tactic declaration. The simulator zeros
indices 48–60. These observations describe the simulated arena.

| Indices | Values | Units and convention |
| --- | --- | --- |
| 0–2 | Base angular velocity | rad/s, IMU/body frame |
| 3–5 | Projected gravity | world down `[0,0,-1]` expressed in trunk frame |
| 6–19 | Joint positions minus HOME | radians, joint order below |
| 20–33 | Joint velocity | rad/s, previous control step |
| 34–47 | Previous raw actor action | each robot has independent history; initially zero |
| 48–50 | Commanded planar velocity and yaw rate | vx, vy in m/s; yaw in rad/s; zero for sumo_v1 |
| 51–54 | Head pose command | zero in this simulator |
| 55–60 | Body pose command | zero in this simulator |
| 61–62 | Opponent minus own XY | metres, own yaw frame |
| 63–64 | Opponent minus own planar velocity | m/s, own yaw frame |
| 65–66 | sin/cos of relative opponent yaw | unitless |
| 67–68 | Vector to ring center | metres, own yaw frame |
| 69 | Radius minus own distance from center | metres; negative outside |
| 70 | Fraction of time remaining | 1 at start, 0 at limit |
| 71 | Opponent trunk up-axis dot world up | 1 upright, −1 inverted |

## Outputs

Return `[1,14]` finite float32 raw joint actions. The runner applies
`target = HOME + action * action_scale` exactly once, then BAM drives the servos.
Do not return world forces or root positions. HOME is exported in
`events/policy-contract.json` and implemented in `duckfight.config`.

Joint order:

```text
left_hip_yaw, left_hip_roll, left_hip_pitch, left_knee, left_ankle,
neck_pitch, head_pitch, head_yaw, head_roll,
right_hip_yaw, right_hip_roll, right_hip_pitch, right_knee, right_ankle
```

Metadata may specify `joint_names`, `default_joint_pos`, `observation_names` and
`action_scale`. Joint names/order and HOME must match the model. Scale defaults
to 1 and must be finite, positive and at most 5. Use the export tool's metadata;
do not silently bake the scale into the graph and apply it a second time.

## Runtime checks

`duckfight validate --team FILE.onnx` checks that the file supplies everything
needed for a team match. The general `duckfight validate FILE.onnx` check also
supports untagged walkers used as training baselines. Both check loading, contract, metadata and a finite
test inference. Then use the actual evaluator to exercise observations in physics.
The present implementation has a 200 ms per-call inference termination guard.
That is a fault guard, **not a guarantee of 50 Hz real time**: both actors and
physics must finish within the shared 20 ms control interval to sustain 1×.
The final event compute budget and hardware still need to be announced.

Use trusted policies in the local console. The separate
[competition desk](https://duckfight.club/club/) provides team submissions and
organizer-controlled games when a division is open. Its
[isolated runner](PORTAL_RUNNER.md) is optional for local practice.

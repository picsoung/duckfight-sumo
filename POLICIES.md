# Policies for real sumo matches

## Play now

Run `duckfight fetch-baselines`, start the console, and click **Run exhibition**.
Two ONNX models run independently at 50 Hz in one full-contact MuJoCo world.
The tactics send velocity commands into each model's learned gait. No external
pushes, root-position scripts or predetermined winner are used.

| Fighter | Model | Tactics |
| --- | --- | --- |
| Corner A | Official `alpha_walking.onnx` | Pressure: up to 0.55 m/s forward command, turns toward the opponent. |
| Corner B | Official `velstand.onnx` | Counter: up to 0.25 m/s forward command, turns toward the opponent. |

Both tactics turn toward the centre within 12 cm of the boundary. These values
are requested velocities; the learned gait and physical contact determine the
actual movement. These agents reuse locomotion policies; they are not claimed
to be sumo-trained or proven strong against arbitrary opponents.

The exhibition uses a smaller practice ring to make contact easier to reach.
Its default match seed is 2, selected as a reproducible local ring-out example.
Choose the two policy files, ring size and seed. A timeout is a draw.
Use the evaluation command in [README.md](README.md) to compare on both sides
and inspect every outcome, including draws and faults. Small local samples are
demonstrations rather than an official ranking.

On 2026-11-18, the paired evaluation on this Mac (match seeds 1–6, both sides,
0.5 m radius, 30 s limit) produced three Alpha/Pressure wins, three
Velstand/Counter wins and six draws. All 12 bouts had robot contact; none had a
policy or numerical fault. Seed 2 with Alpha on the first side ended by ring-out
at 8.57 s. These measurements are platform-specific.

## Upload your own fighter

Choose **Upload .onnx** for either corner. Files are validated, versioned and
saved locally; each running match retains frozen policy bytes. Training `.pt`
checkpoints must be exported before upload. Models must have one float32 input
and one `[1,14]` float32 output, using the shared joint order and home pose.

| Contract | Input | How it fights |
| --- | --- | --- |
| `locomotion_v1` | `[1,61]` | The team declares its movement tactic in the ONNX metadata field `duckfight_tactic`. |
| `sumo_v1` | `[1,72]` | The policy observes opponent/boundary state and chooses its own actions. Tactics are ignored. |

A 72-input model must include custom metadata `duckfight_contract=sumo_v1`.
Normalization must be included in the exported graph. Joint velocity uses the
previous control step, and each robot maintains its own previous action.
The full observation table is in [the policy contract](docs/POLICY_CONTRACT.md).

## Train a stronger autonomous policy

The current implementation provides the runtime, upload path and evaluation
loop for an autonomous sumo model. The GPU training recipe remains the next
implementation milestone in [training notes](training/README.md):

1. Adapt Microduck Challenges' two-entity, frozen-opponent training setup and
   reuse Microduck RL's robot/BAM/PPO foundations.
2. Replace tug mechanics/rewards with the circular ring, physical pushing,
   100 ms ring-out grace and the exact 72-input actor observations.
3. Distill a commander-driven walker into the autonomous input contract as an
   initial policy, then fine-tune against frozen exhibition agents.
4. Compare training observations/actuation with the CPU runner and check actor
   versus exported ONNX actions, including the normalizer and action scale.
5. Select checkpoints using held-out seeds, both physical sides and multiple
   opponents in the CPU evaluator. Keep the best evaluated checkpoint.
6. Add a historical opponent pool and snapshot self-play after a baseline works.

Training and match operation use separate environments; spectators and event
operators do not need torch or CUDA. Arena's BAM component and the explicitly
licensed fonts are reused now. The existing simulation has not yet been replaced
by the planned Arena adapter; broader upstream module reuse remains subject to
establishing the applicable repository terms.

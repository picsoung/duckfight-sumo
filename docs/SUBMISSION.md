# Prepare your DuckFightClub entry

Keep a working fighter ready even if you continue experimenting. The organizer
runs your policy; you do not need to bring a physical robot or attend in person.

## Policy checklist

- One self-contained `.onnx`, no larger than **32 MiB**.
- Submit the behavior you want the referee to run. Autonomous sumo policies
  contain their own strategy. If your division accepts 61-input walkers,
  [declare the tactic inside the ONNX](POLICY_CONTRACT.md#inputs).
- For the beginner exercise: float32 `[1,72]` in, float32 `[1,14]` out,
  metadata `duckfight_contract=sumo_v1`.
- Include the walking network, normalization and commander in that same file.
- No Python dependencies, external weights, custom operators, CUDA-only
  inference or network calls during a match.
- Validate it, then run actual physics against several opponents and both sides.
- Keep a copy of the exact submitted file. Later training must not overwrite it.

```sh
uv run duckfight validate --team runs/my-first-training/best.onnx
uv run python -c "from pathlib import Path; import hashlib; p=Path('runs/my-first-training/best.onnx'); print(hashlib.sha256(p.read_bytes()).hexdigest())"
```

Validation should report `"valid": true`, `"input": [1,72]` and
`"output": [1,14]`. The fingerprint identifies the precise file you tested.
Validation alone does not measure fighting strength.

## Where to submit

Use the [competition desk](https://duckfight.club/club/) when the organizer opens
your division: sign in with GitHub, create/join your team, upload the file, wait
for validation and let the captain select that version for the entry. The
organizer confirms entries and runs official games. Check the desk and the
organizer's announcement for the policy cutoff, accepted contracts, final rules
and drawn-match procedure. This kit does not set a submission deadline.

The [hackathon project entry](https://paris.aitinkerers.org/hackathons/h_14jiVuBIOdE)
is separate: share your strategy, work completed during the event and results
there too. If the DuckFightClub division is not open yet, retain your file and
fingerprint and use the organizer's announced handoff channel.

## Copy this team note

```text
Team name:
Team captain / contact:
Policy filename:
Policy SHA-256:
Policy contract: sumo_v1
Walking policy used:

Strategy in 2–3 sentences:
What we changed during the hackathon:

Practice ring radius / bout limit:
Opponent files and tactics:
Training seeds:
Separate test seeds:
Test wins / losses / draws / faults / voids:
Computer / Python / MuJoCo / ONNX Runtime versions:

Source code link (if shared):
Training/evaluation report link (if shared):
```

`parameters.json` and `training.json` are useful supporting material for the
CPU search exercise. Submit the **ONNX** to the policy uploader; do not upload a
ZIP, a `.pt` checkpoint or the entire training directory in its place. Check
reports before sharing them publicly: local paths or team information may be
private. Organizer runtime and rules determine official results; laptop scores
are practice evidence.

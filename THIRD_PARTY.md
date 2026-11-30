# Sources, attribution and asset terms

The original DuckFightClub simulator code is distributed under Apache-2.0
(`LICENSE`). That license does not relicense the following assets.

| Component | Source | Terms / notice |
| --- | --- | --- |
| Physical robot XML and 38 meshes | Pollen Robotics `microduck_rl`, revision `1e79c29c97d8b38aee9eefde77a545860ba7658e` | Upstream README declares hardware design files “Creative Commons BY-SA-NC”; preserve those terms. See model NOTICE. |
| Alpha Walking and Velstand ONNX | `pollen-robotics/microduck-policies`, revision `236d1835b03ac7b45d962efbf2fe3a6940206112` | Hub repository declares Apache-2.0. |
| BAM servo component | `microduck-arena/arena/actuator.py`, retrieved 2026-11-15; upstream BAM revision `62bd8ce12154340be97e06f7f41a0ca8f116d967` | Its explicit Apache-2.0 notice remains in source and `vendor/LICENSE.bam`. |
| Crowd GLB and kinematics | Microduck Arena v0.7.0; simulator assets pinned by Arena to HF revision `10c600e54ea52f239887308387cb8fc458ecb3e4` | Pollen Robotics' model/hardware terms remain applicable. Crowd assembly is local code. |
| Three.js 0.185.1 browser modules | `three` npm package | MIT; license preserved under `static/vendor/three/LICENSE`. Only required modules are included. |
| Anton and DM Sans fonts | Arena v0.7.0 distribution | SIL Open Font License 1.1; OFL files are next to the fonts. |
| DuckFightClub badge | `https://duckfight.club/brand/duckfightclub-badge.png` | Brand artwork retains its owner's rights. |
| PAIR(ED) mark | `https://pairedsummit.org/favicon.svg` | Brand artwork retains its owner's rights. |
| FOST logo | Official `https://joinfost.io/` header asset | Brand artwork retains its owner's rights. |

Robot and baseline file hashes are in `src/duckfight/assets/manifest.json`.
The derived rookie starter embeds the same Apache-2.0 Alpha Walking network
with the original scripted commander. Its provenance, exact parameters and
hashes are in `examples/baselines/README.md` and `manifest.json` there.
No uploaded participant policies, private match history, credentials, team
registration data or sponsor payment code are included in this repository.

Upstream references:

- https://github.com/pollen-robotics/microduck_rl/tree/1e79c29c97d8b38aee9eefde77a545860ba7658e
- https://huggingface.co/pollen-robotics/microduck-policies/tree/236d1835b03ac7b45d962efbf2fe3a6940206112
- https://github.com/pollen-robotics/microduck-arena/tree/69ff0f00a4b88760d8964e39f1d7395ee44cae70

The sumo app is a simulation-only prototype. The repository does not grant
additional rights to trademarks or make a hardware deployment claim.

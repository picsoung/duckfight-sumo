# Training resources and current status

This kit runs and tests policies. The experimental
[CPU training tutorial](CPU_TUTORIAL.md) fits five tactical parameters through
real MuJoCo bouts and exports the selected commander together with its frozen
walker. The optimizer is the cross-entropy method, not neural-network
fine-tuning. It is suitable for exploring parameter search on a laptop; stronger
held-out fighting performance must be measured, not assumed.

The kit does **not yet contain a GPU sumo PPO environment, self-play trainer or
competitive learned sumo checkpoint**. The default commander remains scripted.

The [first laptop pilot](PILOT_2026-11-25.md) completed in 81.5 seconds for a
small search, but did not improve held-out performance. Treat the exercise as
experimental until the complete workshop has been rehearsed on other laptops.

Reuse these upstream foundations at compatible pinned revisions:

- [Microduck RL](https://github.com/pollen-robotics/microduck_rl): mjlab/PPO,
  Microduck configuration, BAM and ONNX export.
- [Microduck Challenges](https://github.com/pollen-robotics/microduck-challenges):
  the tug-of-war learner/frozen-opponent pattern and workshop tooling.
- [Microduck Arena](https://github.com/pollen-robotics/microduck-arena):
  upstream competition examples and authoritative evaluation conventions.

Training through mjlab requires an NVIDIA CUDA GPU or a supported hosted GPU
job. Local CPU testing with this kit does not. No GPU memory/runtime or training
cost estimate has been benchmarked for a DuckFightClub sumo task yet.

The sumo task must implement the exact observations, action scaling, reset and
100 ms continuous ring-out rule in this kit. Remove tug rope/pit mechanics;
falls remain legal. First train against frozen opponents, then consider a pool
of historical policies. Keep a separate test set and verify exported ONNX
actions against the training actor before comparing them in the CPU runner.

The CPU tutorial covers train → export → validate → evaluate for the restricted
commander family. A trainable neural sumo checkpoint remains a separate next
deliverable. An upstream walking `.pt` checkpoint cannot simply be renamed into
a 72-input sumo actor.

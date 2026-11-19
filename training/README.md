# Training resources and current status

This kit runs and tests policies. It does **not yet contain a GPU sumo PPO
environment, self-play trainer or sumo-trained checkpoint**. Avoid treating the
scripted commander example as a learned sumo strategy.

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

The next deliverable is a train → export → validate → evaluate tutorial with
a compatible trainable checkpoint. An upstream walking `.pt` checkpoint cannot
simply be renamed into a 72-input sumo actor.

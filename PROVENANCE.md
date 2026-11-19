# Provenance

See [THIRD_PARTY.md](THIRD_PARTY.md) for upstream sources and separate component
terms, and `src/duckfight/assets/manifest.json` for the bundled model and baseline
SHA-256 hashes. The frozen snapshots used in each match are recorded separately
in that match's artifact directory.

The sumo rules, runner, CLI, API, browser renderer, camera paths, policy contracts,
validation tool and combined-policy example are DuckFightClub code. BAM retains
its upstream notice. Arena/Challenges application modules were not copied.

Bundled models and baselines come from the immutable revisions recorded in the
manifest; they do not require importing the upstream training package. The
visual crowd comes from the unmodified Arena v0.7.0 release; fonts retain OFL
notices and Three.js retains its MIT notice. Brand artwork is not relicensed.

# Sumo rules and practice settings

This document describes the implemented simulator. `events/practice-v1.json`
records the normal UI practice settings. It is not a frozen tournament manifest.
The exhibition is a smaller-ring demonstration. Before competitive submissions
close, organizers must publish final radius, time limit, accepted policy formats,
compute budget, seed procedure and the procedure for a drawn bracket match.

## Ring and starts

- Two identical legged Microducks share one full-contact MuJoCo world.
- Radius is measured from the center to the **outer edge of the yellow line**.
  The pink apron is outside the legal ring. At radius 1 m, the fighting diameter
  is 2 m and the complete visual platform diameter is 2.62 m.
- The physics floor continues outside the boundary. There are no ropes, walls
  or artificial drop. Logos and the audience have no collision geometry.
- Robots face each other and start halfway from the center to the boundary.

## How a round ends

- Ring-out occurs when a robot's **trunk XY origin** stays strictly beyond the
  radius for **100 ms continuously**. Checks occur every 5 ms physics step.
  Returning inside resets the grace timer; the yellow boundary itself is in.
- A foot, head or beak crossing alone is not a ring-out. Falling is legal;
  there is no knockdown elimination or recovery timeout.
- A single ring-out awards the round to the other entrant. Simultaneous
  ring-outs and timeouts are draws. The screen explicitly names timeout draws.
- A policy exception, inference timeout, wrong action shape or non-finite
  action loses the round. If both policies fail on the same step, it is a draw.
- Numerical simulation failure voids the match. There is no winner awarded
  from an earlier partial score after a numerical failure.

## Match formats

**Single bout:** one round, then stop, including on a draw. The operator starts
the next bout manually.

**First to two wins:** sides swap after every round, including draws. Draws do
not score. At most five rounds are played. If neither entrant wins twice, the
match is drawn, even if the partial score is 1:0. The software has no automatic
tournament tie-breaker; organizers must announce a bracket procedure separately.

Before FIGHT, policy motion and the bout clock are disabled. Countdown and
rendering never determine a winner. Policies operate at 50 Hz; MuJoCo and BAM
servo dynamics run at 200 Hz. Both policies observe the same pre-step state.

## Practice vs. event settings

The normal UI starts at 1 m / 30 seconds / single bout. Run exhibition selects
0.5 m / 30 seconds / seed 2. CLI `match` retains its documented 1 m / 45 second /
first-to-two defaults; always pass explicit settings for a comparison. CLI
`evaluate` defaults to the smaller 0.5 m / 30 second practice ring. Match artifacts
record the actual rules. Do not compare scores from different settings as one ranking.

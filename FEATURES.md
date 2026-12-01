# Nervous pedestrians and accidents

Both features are off by default, so the model behaves exactly as before until you switch them on.

## 1. Nervous pedestrians  (Obstacle type = nervous_crossing)
- There is no fixed crossing spot. Pedestrians arrive one at a time anywhere along the kerb(s)
  and wait on the pavement strips drawn above and below the road.
- They are nervous: nobody sets off alone. Starting from whoever has waited longest, the crowd
  is everybody standing within "how close counts as one crowd" (gather_radius) cells of them.
  Once that crowd has at least "crowd needed to feel confident" (group_min) people, it crosses.
- The crowd crosses together as a solid block, side by side: n people take n adjacent cells in
  each lane, centred where the crowd was standing, and the block moves one lane every
  "steps per lane". It ends up on the opposite pavement at the same spot.
- Many crowds can form and cross at the same time, in different places.
- Rule 1 (cells): all n cells in the next lane must be empty.
- Rule 2 (speed, optional tick-box): the fastest vehicle approaching any of those cells must have
  speed < v_max / (lanes still to cross), checked each time the group steps into a lane.
- Patience: whoever has waited "patience" steps goes anyway, with whoever is near them (even
  alone), and stops checking rule 2 (rule 1 still applies).
- "Obstacle type = crossing" (the original independent single pedestrians) is untouched.

## 2. Accidents that clear  (work with every obstacle type)
- NaSch has no natural crashes, so each step a driver is "distracted" with probability
  `distraction` and does not brake. If they were doing >= 2 cells/step and something solid
  (another vehicle, a fixed obstacle, a nervous pedestrian line, an accident cell) is within
  reach, they hit it. Red lights and the original single "crossing" pedestrians are not hit.
- Involved vehicles stop dead (dark red). Pedestrians hit are taken off the road when it clears.
- A blocked zone (orange) forms `accident_reach` cells up/down/left/right of every wreck
  (reach 1 = a plus shape). Cells occupied at that moment get blocked as soon as they are free.
- Drivers see a wreck or its zone ahead, so by default nobody drives into it (pile-up slider 0).
  Raise it to allow pile-ups; a hit then joins the accident and restarts its clock.
- After `accident_duration` steps without new crashes, everything clears and cars drive off.
- Cars blocked by a wreck or its zone change lane with probability 1 (hardcoded) whenever a safe
  gap exists; all other cars still use the normal lane-change probability.
- distraction = 0 means no accidents. Around 0.003 gives a few per 1000 steps; 0.01 gives many
  (dense traffic crashes more).

## Gradual impatience and safety in numbers (nervous pedestrians)
- `gradual_impatience` (default on): the longest-waiting pedestrian at a kerb needs one companion fewer every
  `ped_patience / group_min` steps, and the traffic speed they accept rises linearly to 2x the base limit at the
  deadline. After `ped_patience` steps they still cross anyway (skipping the speed rule), as before.
- `crowd_boost` (default 0.25): every extra person in the crowd raises the accepted traffic speed by this fraction,
  capped at 2.5x (inspired by Faria et al. 2010, who found 1.5-2.5x higher crossing likelihood next to a crosser).
- Accepted speed = tolerance x v_max / lanes_left, tolerance = (1 + wait/patience) x min(1 + boost(n-1), 2.5).
- Both off (`gradual_impatience=False`, `crowd_boost=0`) reproduces the previous behaviour exactly.

## No gridlock on the road (nervous pedestrians)
- `ped_shift` (default 3): a block already on the road looks up to this many cells sideways for a gap in the next lane.
- `ped_squeeze` (default 8): a block that cannot move on for this many steps slips between the stopped vehicles and
  counts as across (`model.squeezed`). Without it, blocks from opposite kerbs could deadlock in the middle lanes and
  sit on the road for ever (60+ pedestrians on a 5-lane road). `ped_squeeze=0` restores the old behaviour exactly.

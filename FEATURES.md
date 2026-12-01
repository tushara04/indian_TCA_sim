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

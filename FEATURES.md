# Obstacles, pedestrians and accidents

Everything here is off by default, so the plain model is the heterogeneous-traffic model of
Mallikarjuna & Rao (2009). Distances are in cells (0.5 m along the road) and sub-lanes (1.4 m
across it); one step is one second. The full explanation, with pictures and measurements, is in
`docs/model_explained.pdf`.

`obstacle_type` chooses what is on the road: `none`, `fixed`, `crossing`, `traffic_light`,
`nervous_crossing`, several joined with `+`, or `all`.

## 1. Fixed obstacle  (`fixed`)
- A run of blocked cells in one sub-lane (`obstacle_lane`, `obstacle_x`, `obstacle_length`).
  The default is 9 cells: 4.5 m long, 1.4 m wide.
- It is there from the start and never moves.

## 2. Single pedestrians  (`crossing`)
- Every `crossing_gap` steps one pedestrian steps onto the road, at a random free cell of the
  crossing stretch, whether or not earlier pedestrians are across yet.
- A pedestrian takes one cell, waits `crossing_dwell` steps in each sub-lane, then moves to the
  next sub-lane if that cell is empty (otherwise tries again next step).
- They never look at the traffic: vehicles have to stop for them.

## 3. Traffic light  (`traffic_light`)
- One stop line across the whole road at `light_x`. It shows yellow for `yellow_duration` steps,
  then red from `red_start_step` for `red_duration` steps, then green for the rest of the run.
- Red: nobody whose front is behind the line may cross it.
- Yellow: a vehicle that can reach the line within this second drives on; every other vehicle
  treats the line as a stopped leader and brakes for it.

## 4. Nervous pedestrians  (`nervous_crossing`)
- Pedestrians arrive one at a time (`ped_arrival` per step per kerb) at a random spot of the
  crossing stretch and wait on the pavement.
- They are nervous: nobody sets off alone. Starting from whoever has waited longest, the crowd
  is everybody standing within `gather_radius` cells of them. Once that crowd has at least
  `group_min` people, it crosses.
- The crowd crosses together as a solid block, side by side: n people take n adjacent cells in
  each sub-lane, centred where the crowd was standing, and the block moves one sub-lane every
  `crossing_dwell` steps.
- Many crowds can form and cross at the same time, in different places and from both kerbs.
- Rule 1 (cells): all n cells in the next sub-lane must be empty.
- Rule 2 (speed, `speed_rule`): the nearest vehicle approaching any of those cells must be slower
  than `tolerance x v_max / (sub-lanes still to cross)`, checked every time the block steps on.
  v_max is the top speed of the fastest vehicle type on the road.
- Patience: whoever has waited `ped_patience` steps goes anyway, with whoever is near them (even
  alone), and stops checking rule 2 (rule 1 still applies).
- Gradual impatience (`gradual_impatience`, default on): the longest-waiting pedestrian needs one
  companion fewer every `ped_patience / group_min` steps, and the traffic speed they accept rises
  linearly to 2x the base limit at the deadline.
- Safety in numbers (`crowd_boost`, default 0.25): every extra person in the crowd raises the
  accepted traffic speed by this fraction, capped at 2.5x (after Faria et al. 2010).
- Accepted speed = tolerance x v_max / sub-lanes left,
  tolerance = (1 + wait / patience) x min(1 + boost x (n - 1), 2.5).
- No gridlock on the road: a block already on the road looks up to `ped_shift` cells sideways for
  a gap in the next sub-lane, and a block that cannot move on for `ped_squeeze` steps slips
  between the stopped vehicles and counts as across (`model.squeezed`).

## 5. Accidents that clear  (work with every obstacle type)
- The driving rules never crash by themselves, so each step a driver is "distracted" with
  probability `distraction` and does not brake. If they were doing at least `crash_speed`
  cells/s and something solid (another vehicle, a fixed obstacle, a nervous crowd, an accident
  cell) is within this step's reach, they hit it. Red lights and single pedestrians are not hit.
- A vehicle that is standing still is hit where it stands. If the vehicle ahead moved on in the
  same step, the distracted driver keeps going too, for the distance they would have covered on
  a free road, and rear-ends it only if that carries them into its new position (`rear_end`,
  default on; `model.rear_end_crashes` counts these). A leader that pulls away fast enough is
  not hit. Switch `rear_end` off to get crashes with stationary things only.
- Involved vehicles stop dead (dark red). Pedestrians hit are taken off the road when it clears.
- A blocked zone (orange) forms round every wreck: `accident_reach` sub-lanes to each side and
  3 cells (1.5 m) per unit of reach in front and behind. Cells occupied at that moment get
  blocked as soon as they are free.
- Drivers see a wreck or its zone ahead, so by default nobody drives into it (`pileup_factor` 0).
  Raise it to allow pile-ups; a hit then joins the accident and restarts its clock.
- After `accident_duration` steps without new crashes, everything clears and the vehicles drive off.
- `distraction = 0` means no accidents.

## 6. Getting round something that will not move  (`forced_shift`, default on)
The paper's rules were written for an open road. Applied to a fixed obstacle or a wreck they
freeze the traffic for ever: a stopped vehicle "matches the speed" of the stationary thing ahead
and never moves again, and a vehicle in a queue can never pull out, because the paper's safety
rule wants a gap behind it larger than the follower's *maximum* speed. So, only for a vehicle
whose way is blocked by a fixed obstacle, a wreck or an accident zone:
- it closes up to the blocker instead of standing still at a distance;
- its lateral shift is a forced one: the gap behind only has to be at least the follower's
  *current* speed;
- if the blocker is part of an accident, it shifts with probability 1 whenever the criteria hold.

`forced_shift=False` gives the paper's rules only. Nothing here changes a run without a fixed
obstacle or an accident.

## What changed when the branches were combined
- Pedestrians (single and nervous) turn up on a stretch of kerb (`ped_zone_x`,
  `ped_zone_length`, default 60 m) instead of anywhere on the road, because on a 1 km road a
  crowd would otherwise almost never form. Set the length to 2000 for "anywhere".
- Distances that used to be counted in car-sized cells are now in 0.5 m cells: `gather_radius`
  10 (5 m), `ped_shift` 6 (3 m), `crossing_dwell` 1 (1.4 m/s walking speed).
- The crash threshold is a parameter (`crash_speed`, default 10 cells/s = 18 km/h); it used to be
  fixed at 2 cells per step.
- The yellow light now does what its comment said: in the `main` branch the check could never
  be true, so yellow was only a colour.
- Several obstacle types can be on at once.
- The dashboard draws the road to scale, so the space-time diagrams are coloured strips, not the
  digit grids of the `main` branch (2000 cells and speeds up to 50 do not fit as digits).

updates as of 9th nov: 
1. for the multi-lane, the primary reference is Rickert et al. 1995
2. rickert's paper does the line change step in parallel and has to handle two cars grabbing the same cell. to avoid this, in my version the cars are processed in random order by checking if the target cell is empty at the moment each one moves. (this is added as a last bit in the step function of nashctraffic class) -- also note that irl, this might not actually be random -- so what actually determines it has to be figured and then accordingly implemented.

1. car with different sizes
2. car with different velocities
3. what is the case we are trying to make and what do we need to plot to make that case
4. check what people have said about the indian traffic


---
changes being made as of 23rd nov: 
1. renamed the "Crossing: steps between crossings" to "Crossing: off-road wait"

after "off-road wait" number of steps a pedestrian comes, waits for "steps per lane" number of steps, moves to a different lane, again waits and moves, until the last lane, and once it goes off-road, after off-road wait number of steps, another pedestrian appears. 

2. but i want multiple pedestrians to be allowed -- and at multiple locations -- and whether another pedestrian appears or not should not depend on whether the current pedestrian has already crossed.

for this, removed crossing_x = 30 variable from the NaSchTraffic.__init__
because that defines the where the obstacle appears

after the changes:
- the pedestrians appear at every off-road wait number of steps regardless of whether a pedestrian has crossed the road or not
- where they appear in the x-axis is picked uniformly at random
- a pedestrian waits for steps per lane number of steps and then tries to cross. if there's a vehicle in that cell, then it tries again in the next step.
- the number of active pedestrians depends on the ratio of crossing time to spawn interval:
minimum time to cross = lanes x crossing_dwell (steps per lane)
so average active pedestrians = minimum time to cross / crossing_gap
crossing_gap is the number of steps before another pedestrian spawns.

so e.g. if dwell=6 and gap=5 for 5 lanes then 5*6 = 30 steps to cross the road. and a new one spawns every 5 step. so 30/5 = 6 pedestrians at any given time

3. the way lane changing works is through the following questions:
- am i blocked in my current lane?
v_want = current speed + 1 (<= max speed), if at least v_want empty cells, no switch.
- which adjacent lanes exist?
this to check if a car is in lane 0 or last lane because then only one choice is available, and for those in the middle, random allocation of a lane
- is the target lane open and safe?
three parameters to verify:
    - is the side cell empty?
    - will the new lane allow for v_want without braking?
    - is there at least general_max_speed empty cells behind so a fast-approaching vehicle isn't cut off?
- do i change the lane?
probability:
    - change_prob = 1.0; decisive/aggressive drives, will change if given the chance
    - change_prob = 0.0; dont change even if an obstacle is present
    - 0.0 < change_prob < 1.0; driver hesitation or reaction delay; on average, wait time = 1/change_prob

4. red light
no behavioral change (like speed up if it's close to red light so that they are not stuck, or drive in yellow light)

---
changes as of 1st dec:
1. new obstacle type "nervous_crossing": pedestrians arrive anywhere along the pavement and wait; once enough of them are standing close together (group_min within gather_radius cells) that crowd crosses together as a block. no fixed crossing spot, many crowds can cross at once (see FEATURES.md)
2. accidents for every obstacle type: a distracted driver may not brake and crashes; the wreck and a plus-shaped zone around it block traffic until it clears. cars blocked by a wreck always change lane if a safe gap exists (probability 1, hardcoded)
3. everything is off by default (distraction = 0), results are identical to before when off
4. requirements.txt: pinned Mesa < 2 (Mesa 3 removed ModularServer and UserSettableParameter)

---
changes as of 2nd dec (heterogeneous-traffic branch):
1. the model follows mallikarjuna & rao (2009): cells of 0.5 m x 1.4 m, 5 sub-lanes, 1 step = 1 s
2. five vehicle types (car, bus, truck, auto, two-wheeler), each a block of cells with its own speed, acceleration and slowdown probabilities (table 2 of the paper)
3. lateral movement uses the paper's incentive and two safety criteria
4. flow and occupancy are measured with the paper's definitions (eqs. 2-4)

---
changes as of 7th dec (combined branch):
1. everything from the three branches is in one model: the heterogeneous engine, plus the traffic light, the single pedestrians, the nervous pedestrians and the accidents (see FEATURES.md)
2. obstacle types can be combined (obstacle_type = "fixed+traffic_light", or "all")
3. new rule (forced_shift): vehicles stuck behind a fixed obstacle or a wreck close up to it and pull out even with a queue behind them. without it a fixed obstacle stops the whole road for ever in the heterogeneous model
4. pedestrians turn up on a stretch of kerb (default 60 m) instead of anywhere on the road
5. docs/model_explained.pdf explains the whole model without code
6. rear-end crashes with moving vehicles (`rear_end`, default on): a distracted driver who does not brake now also runs into a leader that is still moving, if the leader does not pull away far enough in that second. before, only stationary things could be hit.

"""
Master traffic simulation: heterogeneous Indian traffic with obstacles, pedestrians and accidents.

The vehicles and the road follow Mallikarjuna & Rao (2009),
"Cellular Automata Model for Heterogeneous Traffic", J. Adv. Transp. 43(3).

Cell structure (paper, "Cell Size" section):
  - one cell = 0.5 m long x 1.4 m wide
  - a 7 m two-lane one-way road = 5 sub-lanes
  - one time step = 1 second, so speeds are in cells/s
  - every vehicle covers a block of L x W cells (Table 2)

Each time step (= 1 s) runs in this order:
  0. crash sites age (and clear), then the obstacles move
     (traffic light, single pedestrians, nervous pedestrian crowds)
  1. lateral movement  - every vehicle, in random order, may shift one sub-lane
                         sideways using the paper's incentive + safety criteria
  2. longitudinal move - every vehicle updates its speed with Steps 0-3 and
                         then all vehicles move at once (Step 4)
  3. crashes that happened in this step become accident sites
All the vehicle numbers come from Table 2 of the paper.

On top of the paper's model:
  - fixed obstacle, single crossing pedestrians, a traffic light   (obstacle_type)
  - nervous pedestrians who only cross as a crowd                   (obstacle_type)
  - accidents caused by distracted drivers, which block the road and then clear
Everything extra is off by default, so the plain model is the paper's model.
"""

import numpy as np
from mesa import Model, Agent
from mesa.time import SimultaneousActivation
from mesa.datacollection import DataCollector

CELL_LENGTH_M = 0.5
CELL_WIDTH_M = 1.4
STEP_SECONDS = 1.0

# Table 2 of the paper. L, W in cells; speeds in cells/s; accel/decel in cells/s per step.
#   accel: used when speed <= 11, 11 < speed <= 22, speed > 22
#   decel: M = mandatory (used when slowing to match the leader, Step 1),
#          S = stochastic (used in the random slowdown, Step 3)
#   p0: random-slowdown probability for a vehicle that was stopped last step
#   pdec: random-slowdown probability for a moving vehicle
#   sd: synchronization distance = d + k * speed (Kerner et al. 2002)
VEHICLE_TYPES = {
    #            L   W  vmax  p0   pdec   accel (v<=11, 11<v<=22, v>22)  decel (M, S)  SD (d, k)
    "car":   dict(length=9,  width=2, vmax=50, p0=0.3, pdec=0.002, accel=(3, 3, 2), decel=(3, 1), sd=(9, 2)),
    "bus":   dict(length=21, width=2, vmax=40, p0=0.5, pdec=0.002, accel=(2, 1, 1), decel=(3, 1), sd=(21, 2)),
    "truck": dict(length=15, width=2, vmax=40, p0=0.5, pdec=0.002, accel=(2, 1, 1), decel=(3, 1), sd=(15, 5)),
    "auto":  dict(length=6,  width=2, vmax=40, p0=0.4, pdec=0.002, accel=(2, 2, 1), decel=(3, 1), sd=(6, 2)),
    "tw":    dict(length=4,  width=1, vmax=45, p0=0.3, pdec=0.002, accel=(3, 2, 1), decel=(3, 1), sd=(4, 3)),
}

# Traffic mixes used in the paper (shares of vehicles, not of cells).
COMPOSITIONS = {
    "cars only": {"car": 1.0},
    "buses only": {"bus": 1.0},
    "95% car, 5% bus": {"car": 0.95, "bus": 0.05},
    "urban mix (50 car/5 bus/20 auto/25 TW)": {"car": 0.50, "bus": 0.05, "auto": 0.20, "tw": 0.25},
    "Noida field mix (52 car/4 heavy/1 auto/43 TW)": {"car": 0.52, "bus": 0.02, "truck": 0.02,
                                                       "auto": 0.01, "tw": 0.43},
}

# What a road cell can hold. A value >= 0 is the id of the vehicle covering the cell.
EMPTY = -1
OBSTACLE = -2       # fixed obstacle
PEDESTRIAN = -3     # a single crossing pedestrian
RED_LIGHT = -4      # the stop line while the light is red
ACCIDENT = -5       # blocked cell round a crash
CROWD = -6          # one pedestrian of a nervous crowd that is crossing
KIND_NAMES = {OBSTACLE: "fixed", PEDESTRIAN: "crossing", RED_LIGHT: "red_light",
              ACCIDENT: "accident", CROWD: "crowd"}

OBSTACLE_TYPES = ["fixed", "crossing", "traffic_light", "nervous_crossing"]

# The blocked zone round a wreck reaches `accident_reach` sub-lanes sideways and this many
# cells per unit of reach along the road (3 cells = 1.5 m, about one sub-lane width of 1.4 m).
ZONE_CELLS_PER_REACH = 3


class VehicleAgent(Agent):
    """
    A vehicle covering `length` x `width` cells.
    pos = (x, y): x is the FRONT cell, y is the lowest sub-lane it covers.
    It occupies cells x-length+1 .. x (wrapping round the ring) on sub-lanes y .. y+width-1.
    """

    def __init__(self, uid, model, vtype, x, y):
        super().__init__(uid, model)
        spec = VEHICLE_TYPES[vtype]
        self.vtype = vtype
        self.length = spec["length"]
        self.width = spec["width"]
        self.max_speed = spec["vmax"]
        self.p0 = spec["p0"]
        self.pdec = spec["pdec"]
        self.accel_bands = spec["accel"]
        self.decel_mandatory, self.decel_stochastic = spec["decel"]
        self.sd_d, self.sd_k = spec["sd"]
        self.pos = (x, y)
        self.speed = 0
        self.prev_speed = 0             # speed at the end of the previous step
        self._next_pos = None
        self.accident = None            # the Accident this vehicle is stuck in (None = free to drive)
        self.crashed_into = None        # set during a step if the driver failed to stop
        self.overrun = 0                # cells a distracted driver still meant to travel

    @property
    def lanes(self):
        y = self.pos[1]
        return range(y, y + self.width)

    @property
    def rear(self):
        return self.pos[0] - self.length + 1        # may be negative; always used mod road length

    def cells(self):
        """Every (x, y) cell this vehicle covers."""
        w = self.model.width
        return [((self.rear + i) % w, y) for y in self.lanes for i in range(self.length)]

    def acceleration(self, v):
        """Table 2: acceleration depends on vehicle type and current speed."""
        a_low, a_mid, a_high = self.accel_bands
        if v <= 11:
            return a_low
        if v <= 22:
            return a_mid
        return a_high

    def sync_distance(self, v):
        """Eq. (1): synchronization distance = d + k * v."""
        return self.sd_d + self.sd_k * v

    def try_change_lane(self):
        """
        Lateral movement rules, exactly as on p. 330 of the paper:
          incentive:  gap in front < speed + acceleration
          safety 1:   gap in front on the next sub-lane > gap in front
          safety 2:   back gap in the next sub-lane > maximum speed of the
                      vehicle behind in that sub-lane
        If all hold, shift one sub-lane sideways (no forward movement) with
        probability change_prob.
        """
        if self.accident:               # a wrecked vehicle cannot move sideways
            return
        m = self.model
        x, y = self.pos
        v = self.speed
        want = v + self.acceleration(v)

        # incentive
        gap_front = m.gap_ahead(x, self.lanes, want)
        if gap_front >= want:
            return

        # What blocks me may be something that will not move: a fixed obstacle, a wreck or the
        # blocked zone round a wreck. Then this is a forced shift, not an optional one:
        #  - safety 2 only asks that the vehicle behind cannot reach me this step
        #    (its actual speed, not its maximum speed), otherwise nobody in a queue could ever
        #    pull out and the road would stay blocked for ever
        #  - if it is an accident, nobody wants to stay trapped: shift for sure (probability 1)
        p_change = m.change_prob
        forced = False
        if m.fixed or m.accidents:
            things = m.things_ahead(x, self.lanes, gap_front)
            forced = m.forced_shift and any(m.immovable(t) for t in things)
            if any(m.accident_related(t) for t in things):
                p_change = 1.0

        options = [y2 for y2 in (y - 1, y + 1) if 0 <= y2 <= m.lanes - self.width]
        m.random.shuffle(options)

        for y2 in options:
            new_lanes = range(y2, y2 + self.width)
            # the one sub-lane the vehicle moves INTO (a 2-wide vehicle keeps its other sub-lane)
            entering = range(y2, y2 + 1) if y2 < y else range(y2 + self.width - 1, y2 + self.width)
            if not m.footprint_free(x, self.length, entering, self.unique_id):
                continue                                    # the cells beside me are taken
            # safety 1: the new position must have a bigger front gap
            if m.gap_ahead(x, new_lanes, want) <= gap_front:
                continue
            # safety 2: back gap must exceed the follower's maximum speed
            # (forced shift: the follower's actual speed is enough)
            back_gap, follower = m.scan_behind(self.rear, entering, m.max_vmax + 1)
            if follower is not None:
                if forced:
                    if back_gap < follower.speed:
                        continue
                elif back_gap <= follower.max_speed:
                    continue
            if self.random.random() < p_change:
                m.clear(self)
                self.pos = (x, y2)
                m.stamp(self)
                m.lane_changes += 1
                return

    def step(self):
        """Longitudinal update, Steps 0-3 of the paper (Step 4 is advance())."""
        x, y = self.pos
        if self.accident:               # stuck in a crash: stay exactly where we are
            self.speed = 0
            self._next_pos = self.pos
            return

        m = self.model
        v = self.prev_speed

        # Step 0: randomization parameter from the previous speed
        p = self.p0 if v == 0 else self.pdec

        # Step 1: synchronization
        a = self.acceleration(v)
        sd = self.sync_distance(v)
        v_free = min(v + a, self.max_speed)                 # what I would do on an empty road
        gap, lead_speed = m.scan_ahead(x, self.lanes, sd + 1)

        # Traffic light: the stop line counts as a stopped leader when it is nearer than
        # whatever else is ahead. Red: always. Yellow: only if I cannot reach the line within
        # this step (a vehicle that can clear it in this second drives on).
        at_light = False
        if m.light_state != "green":
            to_line = (m.light_x - x) % m.width             # 0 = my front is already on the line
            if 1 <= to_line <= gap and (m.light_state == "red" or to_line > v_free):
                gap, lead_speed, at_light = to_line - 1, 0, True

        # A distracted driver does not brake. If something solid is within reach and they
        # were moving at speed, they drive right up to it: that is a crash. Drivers can see
        # a wreck or its blocked zone, so those are hit far less often (pileup_factor).
        if (m.distraction > 0 and not at_light and gap < v_free
                and self.prev_speed >= m.crash_speed):
            things = m.things_ahead(x, self.lanes, gap)
            target = next((t for t in things if m.crashable(t)), None)
            if target is not None:
                p_crash = m.distraction
                if any(m.accident_related(t) for t in things):
                    p_crash *= m.pileup_factor
                if p_crash > 0 and self.random.random() < p_crash:
                    self.crashed_into = target
                    self.overrun = v_free - gap             # how much further they meant to go
                    self.speed = gap                        # drives right up to it and stops there
                    self._next_pos = ((x + gap) % m.width, y)
                    return

        if gap > sd:
            v = v_free                                      # free road: accelerate
        elif v < lead_speed:
            v = v_free                                      # slower than the leader: accelerate
        elif v > lead_speed:
            v = max(v - self.decel_mandatory, 0)            # faster than the leader: decelerate
        elif (v == 0 and gap > 0 and m.forced_shift and (m.fixed or m.accidents)
              and any(m.immovable(t) for t in m.things_ahead(x, self.lanes, gap))):
            # Stopped short of something that will never drive off (fixed obstacle, wreck,
            # accident zone). The paper's rule would keep me here for ever, matching its
            # speed of 0, so instead I close up to it (and can then shift round it).
            v = v_free
        # (same speed as the leader: keep it)

        # Step 2: deceleration (no collisions)
        v = min(v, gap)

        # Step 3: randomization
        if self.random.random() < p:
            if self.prev_speed == 0:                        # p was p0
                v = max(v - self.decel_stochastic, 0)
            else:                                           # p was pdec
                v = max(v - 1, 0)

        self.speed = v
        # Step 4 (repositioning) is computed here and carried out in advance()
        self._next_pos = ((x + v) % m.width, y)

    def advance(self):
        self.model.clear(self)
        self.pos = self._next_pos
        self.model.stamp(self)
        if self.crashed_into is not None:
            # do not build the accident yet: other vehicles are still moving this step
            self.model.pending_crashes.append((self, self.crashed_into))
            self.crashed_into = None


class Accident:
    """One crash site. The vehicles (and pedestrian crowds) involved are stuck, and the cells
    next to them are blocked, until the timer runs out. Then everything clears."""

    def __init__(self, model):
        self.model = model
        self.vehicles = []
        self.groups = []
        self.zone = {}               # (x, y) -> True once the cell is blocked, False while it waits to be free
        self.timer = model.accident_duration

    def involved_cells(self):
        cells = []
        for v in self.vehicles:
            cells += v.cells()
        for g in self.groups:
            cells += g.cells_now()
        return cells

    def refresh_zone(self):
        """Blocked area = `accident_reach` sub-lanes to each side of every involved cell, and
        the same distance in metres (3 cells per sub-lane) in front of and behind it."""
        m = self.model
        involved = set(self.involved_cells())
        for (x, y) in involved:
            for d in range(1, m.accident_reach + 1):
                for y2 in (y + d, y - d):
                    if 0 <= y2 < m.lanes and (x, y2) not in involved:
                        self.zone.setdefault((x, y2), False)
            for d in range(1, m.accident_reach * ZONE_CELLS_PER_REACH + 1):
                for x2 in ((x + d) % m.width, (x - d) % m.width):
                    if (x2, y) not in involved:
                        self.zone.setdefault((x2, y), False)

    def fill(self):
        """Block every zone cell that is empty right now (the others get blocked when freed)."""
        m = self.model
        for (x, y), placed in self.zone.items():
            if not placed and m.occ[y, x] == EMPTY:
                m.occ[y, x] = ACCIDENT
                m.owner[(x, y)] = self
                self.zone[(x, y)] = True

    def update(self):
        """Called once per step. Returns False when the accident has just cleared."""
        self.timer -= 1
        if self.timer <= 0:
            self.clear()
            return False
        self.fill()
        return True

    def clear(self):
        m = self.model
        for (x, y), placed in self.zone.items():
            if placed:
                m.occ[y, x] = EMPTY
                del m.owner[(x, y)]
        for v in self.vehicles:
            v.accident = None                        # free to drive off again (speed is 0)
        for g in self.groups:
            g.accident = None
            g.remove(hit=True)                       # pedestrians involved are taken off the road
        self.zone = {}


class PedGroup:
    """Pedestrians who decided to cross together. They cross side by side as a block: a group of
    n takes up n adjacent cells (x0 ... x0 + n - 1) in whichever sub-lane it is in."""

    def __init__(self, model, n, kerb, desperate, x0):
        self.model = model
        self.n = n
        self.kerb = kerb                             # 0 = starts at sub-lane 0, 1 = starts at the last sub-lane
        self.dir = 1 if kerb == 0 else -1
        self.start = 0 if kerb == 0 else model.lanes - 1
        self.x0 = x0 % model.width                   # leftmost cell of the group
        self.desperate = desperate                   # ran out of patience: will not check traffic speed
        self.lane = None                             # None = still on the kerb
        self.timer = 0
        self.accident = None
        self.stuck = 0                               # steps in a row it has been unable to step on
        self.tolerance = 1.0                         # multiplies the speed limit of rule 2 (grows with impatience and crowd size)

    def xs(self):
        return [(self.x0 + i) % self.model.width for i in range(self.n)]

    def cells_now(self):
        return [] if self.lane is None else [(x, self.lane) for x in self.xs()]

    def lift(self):
        """Take the group off the cells it stands on."""
        m = self.model
        for (x, y) in self.cells_now():
            m.occ[y, x] = EMPTY
            del m.owner[(x, y)]

    def remove(self, hit):
        m = self.model
        self.lift()
        self.lane = None
        if self in m.groups:
            m.groups.remove(self)
        if hit:
            m.peds_hit += self.n
        else:
            m.peds_crossed += self.n
            m.groups_crossed += 1


class NaSchTraffic(Model):
    def __init__(self, height=5, width=2000, vehicle_quantity=150,
                 composition="urban mix (50 car/5 bus/20 auto/25 TW)",
                 change_prob=1.0,
                 # "none", one of OBSTACLE_TYPES, several joined with "+", or "all"
                 obstacle_type="none",
                 # --- fixed obstacle ---
                 obstacle_lane=0, obstacle_x=250, obstacle_length=9,
                 # --- where pedestrians (single or nervous) turn up: a stretch of kerb ---
                 ped_zone_x=1250,     # middle of the stretch (cell)
                 ped_zone_length=120,  # its length in cells (120 = 60 m; the road length = anywhere)
                 # --- single pedestrians (obstacle_type "crossing") ---
                 crossing_from="lane 0",
                 crossing_dwell=1,    # steps a pedestrian needs per sub-lane (1.4 m): 1 = 1.4 m/s
                 crossing_gap=15,     # steps between two pedestrians setting off
                 # --- traffic light (one red phase) ---
                 light_x=1750, red_start_step=40, red_duration=20, yellow_duration=3,
                 # --- nervous pedestrians (obstacle_type "nervous_crossing") ---
                 nervous_from="both",  # which kerb(s) pedestrians gather at: "lane 0", "last lane", "both"
                 ped_arrival=0.08,    # chance per step that one more pedestrian reaches a kerb
                 gather_radius=10,    # pedestrians within this many cells of each other count as one crowd
                 group_min=3,         # a crowd this big feels confident enough to cross
                 ped_patience=80,     # steps after which waiting pedestrians cross anyway (and
                                      #   stop checking traffic speed, because they are fed up)
                 speed_rule=True,     # only step out if the nearest approaching vehicle is slow
                 group_cap=8,         # biggest crowd that crosses as one block
                 ped_squeeze=8,       # a block on the road that cannot move on for this many steps slips between the
                                      #   stopped vehicles and is across (0 = off: blocks wait for as long as it takes)
                 ped_shift=6,         # on the road, a block looks up to this many cells sideways for a gap (only if ped_squeeze > 0)
                 gradual_impatience=True,  # the longer the first pedestrian has waited, the smaller the crowd they
                                      #   need and the faster the traffic they will accept (False = hard deadline only)
                 crowd_boost=0.25,    # each extra pedestrian in the crowd raises the accepted traffic speed by this
                                      #   fraction (0 = off); capped at 2.5x, after Faria et al. (1.5-2.5x)
                 # --- accidents (work with every obstacle type) ---
                 distraction=0.0,     # chance per step that a driver does not brake
                 crash_speed=10,      # a distracted driver only crashes if they were doing at least this (cells/s; 10 = 18 km/h)
                 rear_end=True,       # a distracted driver can also run into a leader that is still moving
                 accident_duration=60,  # steps until a crash site clears
                 accident_reach=1,    # blocked sub-lanes to each side of a wreck (and 3 cells per unit along the road)
                 pileup_factor=0.0,   # 0 = nobody drives into a visible wreck; 1 = same chance as anything
                 # --- vehicles stuck behind something that will not move ---
                 forced_shift=True,   # close up to it and pull out even with a queue behind
                                      #   (False = the paper's rules only: the road then stays blocked)
                 max_steps=300,
                 seed=None):
        super().__init__(seed=seed)
        self.height = height
        self.lanes = height                 # number of 1.4 m sub-lanes
        self.width = width                  # road length in 0.5 m cells
        self.change_prob = change_prob
        self.composition = composition
        self.max_steps = max_steps
        self.forced_shift = forced_shift
        self.lane_changes = 0
        self.schedule = SimultaneousActivation(self)

        # occ[y, x] = id of the vehicle in that cell, EMPTY, or one of the obstacle codes
        self.occ = np.full((height, width), EMPTY, dtype=np.int32)
        # owner[(x, y)] = the Accident or PedGroup an ACCIDENT / CROWD cell belongs to
        self.owner = {}

        self.average_speed = 0.0
        self.averages = []
        self.flow = 0.0
        self.occupancy = 0.0
        self.flows = []
        self.occupancies = []
        self.space_time = []

        # which obstacles are switched on
        self.obstacle_type = obstacle_type
        if obstacle_type == "all":
            self.active = set(OBSTACLE_TYPES)
        else:
            self.active = set(obstacle_type.split("+")) & set(OBSTACLE_TYPES)

        # fixed obstacle
        self.fixed = None                   # (x, sub-lane, length)
        if "fixed" in self.active:
            lane = min(obstacle_lane, self.lanes - 1)
            length = min(obstacle_length, width - 1)
            for i in range(length):
                self.occ[lane, (obstacle_x + i) % width] = OBSTACLE
            self.fixed = (obstacle_x % width, lane, length)

        # stretch of kerb where pedestrians turn up
        self.ped_zone_length = max(1, min(ped_zone_length, width))
        self.ped_zone_start = (ped_zone_x - self.ped_zone_length // 2) % width

        # single pedestrians
        self.crossing_obs = []              # the pedestrians on the road right now
        self.crossing_from = crossing_from
        self.crossing_dwell = crossing_dwell
        self.crossing_gap = crossing_gap
        self.crossing_timer = crossing_gap  # steps until the first one appears
        self.singles_crossed = 0

        # traffic light (one yellow + red phase)
        self.light_x = min(light_x, width - 1)
        self.red_start_step = red_start_step
        self.red_duration = red_duration
        self.yellow_duration = yellow_duration
        self.light_state = "green"

        # nervous pedestrians
        self.ped_arrival = ped_arrival
        self.gather_radius = gather_radius
        self.group_min = group_min
        self.ped_patience = ped_patience
        self.speed_rule = speed_rule
        self.group_cap = group_cap
        self.ped_squeeze = ped_squeeze
        self.ped_shift = ped_shift
        self.squeezed = 0               # pedestrians who slipped through stopped traffic
        self.gradual_impatience = gradual_impatience
        self.crowd_boost = crowd_boost
        self.kerbs = {"lane 0": [0], "last lane": [1]}.get(nervous_from, [0, 1])   # "both" -> [0, 1]
        self.waiting = [[], []]         # [x, arrival step] of pedestrians waiting at kerb 0 and kerb 1
        self.groups = []                # the crowds crossing right now (any number, anywhere)
        self.peds_crossed = 0           # pedestrians who got across
        self.groups_crossed = 0         # ...in this many crowds
        self.peds_hit = 0               # pedestrians involved in a crash
        self.group_sizes = []           # size of every crowd at the moment it set off

        # accidents
        self.distraction = distraction
        self.crash_speed = crash_speed
        self.rear_end = rear_end
        self.rear_end_crashes = 0       # crashes into a vehicle that was still moving
        self.accident_duration = accident_duration
        self.accident_reach = accident_reach
        self.pileup_factor = pileup_factor
        self.accidents = []             # crash sites that are active right now
        self.pending_crashes = []
        self.collisions = 0

        self.datacollector = DataCollector(
            model_reporters={"Average_Speed": "average_speed",
                             "Lane_Changes": "lane_changes",
                             "Flow": "flow",
                             "Occupancy": "occupancy",
                             "Collisions": "collisions",
                             "Rear_End_Crashes": "rear_end_crashes",
                             "Active_Accidents": lambda m: len(m.accidents),
                             "Peds_Waiting": lambda m: m.waiting_now(),
                             "Peds_Crossed": "peds_crossed",
                             "Peds_Hit": "peds_hit"},
            agent_reporters={"Type": lambda a: a.vtype,
                             "PosX": lambda a: a.pos[0],
                             "Lane": lambda a: a.pos[1],
                             "Speed": lambda a: a.speed},
        )

        self._place_vehicles(vehicle_quantity)
        self.max_vmax = max((a.max_speed for a in self.schedule.agents), default=1)
        self._measure()

        self.running = True
        self.datacollector.collect(self)

    # ---------- setup ----------
    def _place_vehicles(self, quantity):
        """Draw vehicle types from the composition and drop each at a random free spot."""
        mix = COMPOSITIONS[self.composition]
        types = list(mix)
        probs = np.array([mix[t] for t in types], dtype=float)
        probs /= probs.sum()
        rng = np.random.default_rng(self.random.randrange(2 ** 32))
        drawn = list(rng.choice(types, size=quantity, p=probs))
        # place long vehicles first so they still find room on a crowded road
        drawn.sort(key=lambda t: -VEHICLE_TYPES[t]["length"] * VEHICLE_TYPES[t]["width"])

        uid = 0
        for vtype in drawn:
            spec = VEHICLE_TYPES[vtype]
            for _ in range(300):        # attempts before giving up on this vehicle
                x = self.random.randrange(self.width)
                y = self.random.randrange(self.lanes - spec["width"] + 1)
                if self.footprint_free(x, spec["length"], range(y, y + spec["width"])):
                    agent = VehicleAgent(uid, self, vtype, x, y)
                    self.stamp(agent)
                    self.schedule.add(agent)
                    uid += 1
                    break
        self.vehicle_quantity = uid     # how many actually fitted
        self.requested_quantity = quantity

    # ---------- occupancy helpers ----------
    def _cols(self, start, n):
        return (start + np.arange(n)) % self.width

    def stamp(self, a):
        self.occ[a.pos[1]:a.pos[1] + a.width, self._cols(a.rear, a.length)] = a.unique_id

    def clear(self, a):
        self.occ[a.pos[1]:a.pos[1] + a.width, self._cols(a.rear, a.length)] = EMPTY

    def footprint_free(self, x, length, lanes, ignore_id=EMPTY):
        block = self.occ[lanes.start:lanes.stop, self._cols(x - length + 1, length)]
        return bool(np.all((block == EMPTY) | (block == ignore_id)))

    def gap_ahead(self, x, lanes, limit):
        """Empty cells in front of column x, counting a column as free only if every sub-lane in `lanes` is free."""
        if limit <= 0:
            return 0
        block = self.occ[lanes.start:lanes.stop, self._cols(x + 1, limit)]
        free = np.all(block == EMPTY, axis=0)
        return limit if free.all() else int(np.argmin(free))

    def scan_ahead(self, x, lanes, limit):
        """
        Look up to `limit` cells in front of column x on the sub-lanes in `lanes`.
        Returns (gap, leader_speed):
          gap          = empty cells before the first blocked column (limit if none)
          leader_speed = previous-step speed of whatever blocks it: 0 for an obstacle,
                         the slowest vehicle if several share that column, None if nothing
        """
        block = self.occ[lanes.start:lanes.stop, self._cols(x + 1, limit)]
        blocked = np.any(block != EMPTY, axis=0)
        if not blocked.any():
            return limit, None
        gap = int(np.argmax(blocked))
        column = block[:, gap]
        if np.any(column < EMPTY):
            return gap, 0
        return gap, min(self.schedule._agents[int(i)].prev_speed for i in column if i >= 0)

    def scan_behind(self, rear, lanes, limit):
        """
        Look up to `limit` cells behind column `rear` on the sub-lanes in `lanes`.
        Returns (gap, follower): follower is the nearest vehicle behind, or None
        if there is none in range (an obstacle behind counts as none: it never moves).
        """
        block = self.occ[lanes.start:lanes.stop, (rear - 1 - np.arange(limit)) % self.width]
        blocked = np.any(block != EMPTY, axis=0)
        if not blocked.any():
            return limit, None
        gap = int(np.argmax(blocked))
        ids = [int(i) for i in block[:, gap] if i >= 0]
        return gap, (self.schedule._agents[ids[0]] if ids else None)

    def things_ahead(self, x, lanes, gap):
        """Whatever sits in the first blocked column, `gap` empty cells in front of column x.
        Each thing is (kind, object): ("vehicle", agent), ("crowd", PedGroup),
        ("accident", Accident), ("fixed", None), ("crossing", None) or ("red_light", None)."""
        col = (x + 1 + gap) % self.width
        things = []
        for y in lanes:
            code = int(self.occ[y, col])
            if code == EMPTY:
                continue
            if code >= 0:
                thing = ("vehicle", self.schedule._agents[code])
            else:
                thing = (KIND_NAMES[code], self.owner.get((col, y)))
            if thing not in things:
                things.append(thing)
        return things

    def crashable(self, thing):
        """Things a distracted driver can really hit: other vehicles, fixed obstacles, accident
        cells and nervous pedestrians. (Not red lights, and not the single pedestrians of the
        plain "crossing" obstacle.)"""
        return thing[0] in ("vehicle", "fixed", "accident", "crowd")

    def accident_related(self, thing):
        """A wreck, a blocked cell round a wreck, or a crowd caught in a crash."""
        kind, obj = thing
        return kind == "accident" or (kind in ("vehicle", "crowd") and obj.accident is not None)

    def immovable(self, thing):
        """Something that will not get out of the way by itself: a fixed obstacle, or anything
        that is part of an accident. (Pedestrians and the red light go away on their own.)"""
        return thing[0] == "fixed" or self.accident_related(thing)

    def active_obstacles(self):
        """Everything on the road that is not a vehicle, as (x, sub-lane, length, kind).
        Used by the plots."""
        out = []
        if self.fixed:
            out.append((self.fixed[0], self.fixed[1], self.fixed[2], "fixed"))
        ys, xs = np.nonzero(self.occ < OBSTACLE)
        for x, y in zip(xs, ys):
            out.append((int(x), int(y), 1, KIND_NAMES[int(self.occ[y, x])]))
        return out

    # ---------- traffic light ----------
    def update_light(self):
        t = self.schedule.steps + 1
        yellow_start = max(1, self.red_start_step - self.yellow_duration)
        red_end = self.red_start_step + self.red_duration

        if yellow_start <= t < self.red_start_step:
            self.light_state = "yellow"
        elif self.red_start_step <= t < red_end:
            self.light_state = "red"
            # the stop line is drawn on the road wherever no vehicle is standing on it
            col = self.occ[:, self.light_x]
            col[col == EMPTY] = RED_LIGHT
        elif self.light_state != "green":
            self.light_state = "green"
            col = self.occ[:, self.light_x]
            col[col == RED_LIGHT] = EMPTY

    # ---------- single pedestrians ----------
    def zone_cells(self):
        return [(self.ped_zone_start + i) % self.width for i in range(self.ped_zone_length)]

    def update_crossing(self):
        # 1. every pedestrian on the road moves on by itself
        remaining = []
        for p in self.crossing_obs:
            p["timer"] -= 1
            if p["timer"] > 0:
                remaining.append(p)
                continue
            nxt = p["lane"] + p["dir"]
            if nxt < 0 or nxt >= self.lanes:       # finished crossing the whole road
                self.occ[p["lane"], p["x"]] = EMPTY
                self.singles_crossed += 1
            elif self.occ[nxt, p["x"]] == EMPTY:
                self.occ[p["lane"], p["x"]] = EMPTY
                self.occ[nxt, p["x"]] = PEDESTRIAN
                p["lane"] = nxt
                p["timer"] = self.crossing_dwell
                remaining.append(p)
            else:
                remaining.append(p)                # something is in the next cell; retry next step
        self.crossing_obs = remaining

        # 2. a new pedestrian sets off every crossing_gap steps, whether or not the others are across
        self.crossing_timer -= 1
        if self.crossing_timer <= 0:
            start = 0 if self.crossing_from == "lane 0" else self.lanes - 1
            direction = 1 if start == 0 else -1
            free_xs = [x for x in self.zone_cells() if self.occ[start, x] == EMPTY]
            if free_xs:
                cx = self.random.choice(free_xs)
                self.occ[start, cx] = PEDESTRIAN
                self.crossing_obs.append({"x": cx, "lane": start, "dir": direction,
                                          "timer": self.crossing_dwell})
                self.crossing_timer = self.crossing_gap

    # ---------- nervous pedestrians ----------
    def waiting_now(self):
        return len(self.waiting[0]) + len(self.waiting[1])

    def approach_speed(self, x0, lane):
        """Speed of the nearest vehicle coming towards cell x0 in this sub-lane, looking back
        as far as the fastest vehicle travels in 2 s. 0 if there is none or it is not moving."""
        back = self.occ[lane, (x0 - 1 - np.arange(2 * self.max_vmax)) % self.width]
        hit = np.nonzero(back != EMPTY)[0]
        if len(hit) == 0:
            return 0
        code = int(back[hit[0]])
        return self.schedule._agents[code].speed if code >= 0 else 0

    def try_enter(self, g, lane):
        """Can crowd g step into `lane` right now? If yes, move it there."""
        # Already on the road? Then the block may also slide a few cells sideways to find a gap.
        shifts = [0]
        if self.ped_squeeze > 0 and g.lane is not None:
            for s in range(1, self.ped_shift + 1):
                shifts += [s, -s]
        chosen = None
        for s in shifts:
            xs = [(x + s) % self.width for x in g.xs()]
            # rule 1: the whole crowd needs free cells side by side in that sub-lane
            if not all(self.occ[lane, x] == EMPTY for x in xs):
                continue
            # rule 2: the nearest approaching vehicle must be slow enough. The more sub-lanes still
            # to cross, the slower it must be:  speed < tolerance * v_max / (sub-lanes left to cross).
            # Nobody checks this once they are desperate (patience ran out).
            if self.speed_rule and not g.desperate:
                lanes_left = (self.lanes - lane) if g.dir == 1 else (lane + 1)
                fastest = max(self.approach_speed(x, lane) for x in xs)
                if fastest >= g.tolerance * self.max_vmax / lanes_left:
                    continue
            chosen = (s, xs)
            break
        if chosen is None:
            return False
        g.lift()                                     # leave the sub-lane they were in
        g.x0 = (g.x0 + chosen[0]) % self.width
        g.lane = lane
        for x in chosen[1]:                          # take the new one
            self.occ[lane, x] = CROWD
            self.owner[(x, lane)] = g
        g.timer = self.crossing_dwell
        return True

    def offset(self, x, anchor):
        """Signed distance from anchor to x round the ring, in cells."""
        return ((x - anchor + self.width // 2) % self.width) - self.width // 2

    def update_pedestrians(self):
        steps = self.schedule.steps
        # 1. pedestrians keep turning up somewhere along the kerb(s) and wait
        for kerb in self.kerbs:
            if self.random.random() < self.ped_arrival and len(self.waiting[kerb]) < self.ped_zone_length:
                x = (self.ped_zone_start + self.random.randrange(self.ped_zone_length)) % self.width
                self.waiting[kerb].append([x, steps])

        # 2. crowds that are already crossing move along (each one on its own)
        for g in list(self.groups):
            if g.accident:                           # caught in a crash, frozen until it clears
                continue
            g.timer -= 1
            if g.timer > 0:
                continue
            nxt = g.lane + g.dir
            if nxt < 0 or nxt >= self.lanes:         # made it across
                g.remove(hit=False)
            elif self.try_enter(g, nxt):
                g.stuck = 0
            elif self.ped_squeeze > 0:               # could not move on: after a while they slip between the
                g.stuck += 1                         # stopped vehicles instead of standing there for ever
                if g.stuck >= self.ped_squeeze:
                    self.squeezed += g.n
                    g.remove(hit=False)

        # 3. has a crowd gathered somewhere that feels confident (or lost patience)?
        #    Whoever has waited longest is looked at first; their crowd is everybody within
        #    gather_radius cells of them.
        for kerb in self.kerbs:
            for p in sorted(self.waiting[kerb], key=lambda q: q[1]):
                if p not in self.waiting[kerb]:      # already left with an earlier crowd
                    continue
                crowd = sorted((q for q in self.waiting[kerb]
                                if abs(self.offset(q[0], p[0])) <= self.gather_radius),
                               key=lambda q: (abs(self.offset(q[0], p[0])), q[1]))[:self.group_cap]
                n = len(crowd)
                wait = steps - p[1]
                desperate = wait >= self.ped_patience
                need = self.group_min
                tol = 1.0
                if self.gradual_impatience:
                    # every ped_patience/group_min steps of waiting, one fewer companion is needed,
                    # and the traffic speed they will accept grows linearly up to 2x at the deadline
                    need = max(1, self.group_min - int(wait * self.group_min / self.ped_patience))
                    tol += wait / self.ped_patience
                if self.crowd_boost > 0:
                    tol *= min(1 + self.crowd_boost * (n - 1), 2.5)    # safety in numbers
                if n >= need or desperate:
                    # they cross side by side as a block, centred on where the crowd was standing
                    centre = (p[0] + round(sum(self.offset(q[0], p[0]) for q in crowd) / n)) % self.width
                    g = PedGroup(self, n, kerb, desperate, centre - n // 2)
                    g.tolerance = tol
                    if self.try_enter(g, g.start):
                        self.groups.append(g)
                        for q in crowd:
                            self.waiting[kerb].remove(q)
                        self.group_sizes.append(n)

    # ---------- accidents ----------
    def chase(self, veh):
        """The vehicle a distracted driver was closing in on has driven on. The driver did not
        brake, so they carry on for the rest of the distance they meant to cover this second.
        If that takes them into the back of a vehicle (which has already made its own move),
        they stop against it and that vehicle is returned as the one they hit; otherwise None.
        A red line, a pedestrian or a crash site in the way is seen and not hit."""
        x, y = veh.pos
        gap, _ = self.scan_ahead(x, veh.lanes, veh.overrun + 1)
        if self.light_state == "red":
            to_line = (self.light_x - x) % self.width
            if 1 <= to_line <= gap + 1:
                gap = to_line - 1                    # never pushed over a red stop line
                hit = None
            else:
                hit = True
        else:
            hit = True
        if gap >= veh.overrun:                       # the leader got away: no contact
            gap, hit = veh.overrun, None
        things = self.things_ahead(x, veh.lanes, gap) if hit else []
        target = None
        if things and all(t[0] == "vehicle" and t[1].accident is None for t in things):
            target = things[0]
        if gap > 0:                                  # roll forward to where they end up
            self.clear(veh)
            veh.pos = ((x + gap) % self.width, y)
            self.stamp(veh)
            veh.speed += gap
        return target

    def register_crash(self, veh, target):
        kind, obj = target
        acc, group = None, None
        if kind == "vehicle":
            acc = obj.accident                       # already wrecked? then this is a pile-up
        elif kind == "accident":
            acc = obj                                # drove into an existing crash site
        elif kind == "crowd":
            group = obj
            acc = group.accident
        if acc is None:
            acc = Accident(self)
            self.accidents.append(acc)
        for v in (veh, obj):
            if isinstance(v, VehicleAgent) and v.accident is None:
                v.accident = acc
                v.speed = 0                          # wrecked: no longer moving
                acc.vehicles.append(v)
        if group is not None and group.accident is None:
            group.accident = acc
            acc.groups.append(group)
        acc.timer = self.accident_duration           # a new crash restarts the clock
        acc.refresh_zone()
        acc.fill()
        self.collisions += 1

    # ---------- measurement ----------
    def _measure(self):
        """
        Paper's definitions (eqs. 2-4) applied to the whole road for one step,
        treating every occupied cell as a unit vehicle:
          occupancy = occupied cells / road cells
          flow      = sum(cells x speed) / road cells   -> cells/s per sub-lane
        """
        n = self.schedule.get_agent_count()
        road_cells = self.width * self.lanes
        cells = sum(a.length * a.width for a in self.schedule.agents)
        moved = sum(a.length * a.width * a.speed for a in self.schedule.agents)
        self.average_speed = sum(a.speed for a in self.schedule.agents) / n if n else 0.0
        self.occupancy = cells / road_cells
        self.flow = moved / road_cells

    # ---------- one time step (= 1 s) ----------
    def step(self):
        if self.schedule.steps == self.max_steps:
            self.running = False

        # 0. crash sites age (and clear), then obstacles move, so vehicles react this same step
        for a in list(self.accidents):
            if not a.update():
                self.accidents.remove(a)
        if "traffic_light" in self.active:
            self.update_light()
        if "crossing" in self.active:
            self.update_crossing()
        if "nervous_crossing" in self.active:
            self.update_pedestrians()

        # remember every vehicle's speed from the previous step
        # (Step 0 and the leader's speed in Step 1 both use it)
        for a in self.schedule.agents:
            a.prev_speed = a.speed

        # 1. lateral shifts
        self.lane_changes = 0
        if self.lanes > 1:
            cars = list(self.schedule.agents)
            self.random.shuffle(cars)
            for car in cars:
                car.try_change_lane()

        # 2. longitudinal update (Steps 0-3 for all, then Step 4 for all)
        self.pending_crashes = []
        self.schedule.step()

        # 3. now that everybody has moved, build the accident sites. A driver only really hit
        #    something if it is still there: a vehicle that drove off was never struck.
        #    If the vehicle ahead did move, the distracted driver keeps going as well and
        #    rear-ends it only if they would overrun its new position (rear_end).
        for veh, target in self.pending_crashes:
            if veh.accident is not None:             # struck by somebody else a moment ago
                continue
            if target[0] == "vehicle" and target[1].speed > 0:
                target = self.chase(veh) if self.rear_end else None
                if target is None:
                    continue
                self.rear_end_crashes += 1
            self.register_crash(veh, target)

        self._measure()
        self.averages.append(self.average_speed)
        self.flows.append(self.flow)
        self.occupancies.append(self.occupancy)
        self.datacollector.collect(self)

        # 4. photo of the road: vehicles = 1, everything else on the road = 0.5 (grey)
        frame = np.where(self.occ >= 0, 1.0, 0.0)
        frame[self.occ < EMPTY] = 0.5
        self.space_time.append(frame)

"""
Heterogeneous traffic CA on the cell structure of Mallikarjuna & Rao (2009),
"Cellular Automata Model for Heterogeneous Traffic", J. Adv. Transp. 43(3).

Cell structure (paper, "Cell Size" section):
  - one cell = 0.5 m long x 1.4 m wide
  - a 7 m two-lane one-way road = 5 sub-lanes
  - one time step = 1 second, so speeds are in cells/s
  - every vehicle covers a block of L x W cells (Table 2)

Each time step (= 1 s) has two parts (paper, "Vehicle Updating Procedure"):
  1. lateral movement  - every vehicle, in random order, may shift one sub-lane
                         sideways using the paper's incentive + safety criteria
  2. longitudinal move - every vehicle updates its speed with Steps 0-3 and
                         then all vehicles move at once (Step 4)
All the numbers come from Table 2.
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

EMPTY = -1
OBSTACLE = -2


class Obstacle:
    """A blocked cell (or run of cells). Not a Mesa agent: it never moves by itself."""

    def __init__(self, x, y, kind, length=1):
        self.pos = (x, y)
        self.kind = kind            # "fixed" or "crossing"
        self.length = length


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

    @property
    def lanes(self):
        y = self.pos[1]
        return range(y, y + self.width)

    @property
    def rear(self):
        return self.pos[0] - self.length + 1        # may be negative; always used mod road length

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
        m = self.model
        x, y = self.pos
        v = self.speed
        want = v + self.acceleration(v)

        # incentive
        gap_front = m.gap_ahead(x, self.lanes, want)
        if gap_front >= want:
            return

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
            back_gap, follower = m.scan_behind(self.rear, entering, m.max_vmax + 1)
            if follower is not None and back_gap <= follower.max_speed:
                continue
            if self.random.random() < m.change_prob:
                m.clear(self)
                self.pos = (x, y2)
                m.stamp(self)
                m.lane_changes += 1
                return

    def step(self):
        """Longitudinal update, Steps 0-3 of the paper (Step 4 is advance())."""
        x, y = self.pos
        v = self.prev_speed

        # Step 0: randomization parameter from the previous speed
        p = self.p0 if v == 0 else self.pdec

        # Step 1: synchronization
        a = self.acceleration(v)
        sd = self.sync_distance(v)
        gap, lead_speed = self.model.scan_ahead(x, self.lanes, sd + 1)
        if gap > sd:
            v = min(v + a, self.max_speed)                  # free road: accelerate
        elif v < lead_speed:
            v = min(v + a, self.max_speed)                  # slower than the leader: accelerate
        elif v > lead_speed:
            v = max(v - self.decel_mandatory, 0)            # faster than the leader: decelerate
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
        self._next_pos = ((x + v) % self.model.width, y)

    def advance(self):
        self.model.clear(self)
        self.pos = self._next_pos
        self.model.stamp(self)


class NaSchTraffic(Model):
    def __init__(self, height=5, width=2000, vehicle_quantity=150,
                 composition="urban mix (50 car/5 bus/20 auto/25 TW)",
                 change_prob=1.0,
                 obstacle_type="none",
                 obstacle_lane=0, obstacle_x=1000, obstacle_length=9,
                 crossing_from="lane 0", crossing_x=1000,
                 crossing_dwell=2, crossing_gap=15,
                 seed=None):
        super().__init__(seed=seed)
        self.height = height
        self.lanes = height                 # number of 1.4 m sub-lanes
        self.width = width                  # road length in 0.5 m cells
        self.change_prob = change_prob
        self.composition = composition
        self.lane_changes = 0
        self.schedule = SimultaneousActivation(self)

        # occ[y, x] = id of the vehicle in that cell, EMPTY, or OBSTACLE
        self.occ = np.full((height, width), EMPTY, dtype=np.int32)

        self.average_speed = 0.0
        self.averages = []
        self.flow = 0.0
        self.occupancy = 0.0
        self.flows = []
        self.occupancies = []
        self.space_time = []

        # obstacles
        self.obstacle_type = obstacle_type
        self.obstacles = []             # fixed obstacle
        self.crossing_obs = None        # the moving obstacle
        self.crossing_lane = None       # None = currently off the road
        self.crossing_from = crossing_from
        self.crossing_x = min(crossing_x, width - 1)
        self.crossing_dwell = crossing_dwell
        self.crossing_gap = crossing_gap
        self.crossing_timer = crossing_gap   # steps until the first appearance

        if obstacle_type == "fixed":
            lane = min(obstacle_lane, self.lanes - 1)
            length = min(obstacle_length, width - 1)
            for i in range(length):
                self.occ[lane, (obstacle_x + i) % width] = OBSTACLE
            self.obstacles.append(Obstacle(obstacle_x % width, lane, "fixed", length))
        elif obstacle_type == "crossing":
            self.crossing_obs = Obstacle(self.crossing_x, None, "crossing")

        self.datacollector = DataCollector(
            model_reporters={"Average_Speed": "average_speed",
                             "Lane_Changes": "lane_changes",
                             "Flow": "flow",
                             "Occupancy": "occupancy"},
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
        if np.any(column == OBSTACLE):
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

    def active_obstacles(self):
        """Obstacles currently on the road (used by the plots)."""
        if self.obstacle_type == "fixed":
            return self.obstacles
        if self.obstacle_type == "crossing" and self.crossing_lane is not None:
            return [self.crossing_obs]
        return []

    def update_crossing(self):
        obs = self.crossing_obs
        cx = self.crossing_x
        start = 0 if self.crossing_from == "lane 0" else self.lanes - 1
        direction = 1 if start == 0 else -1

        self.crossing_timer -= 1

        if self.crossing_lane is None:             # waiting off-road
            if self.crossing_timer <= 0 and self.occ[start, cx] == EMPTY:
                self.occ[start, cx] = OBSTACLE
                obs.pos = (cx, start)
                self.crossing_lane = start
                self.crossing_timer = self.crossing_dwell
            return

        if self.crossing_timer > 0:                # still dwelling in this sub-lane
            return

        nxt = self.crossing_lane + direction
        if nxt < 0 or nxt >= self.lanes:           # crossed the whole road
            self.occ[self.crossing_lane, cx] = EMPTY
            obs.pos = (cx, None)
            self.crossing_lane = None
            self.crossing_timer = self.crossing_gap
        elif self.occ[nxt, cx] == EMPTY:
            self.occ[self.crossing_lane, cx] = EMPTY
            self.occ[nxt, cx] = OBSTACLE
            obs.pos = (cx, nxt)
            self.crossing_lane = nxt
            self.crossing_timer = self.crossing_dwell
        # else: a vehicle is in the next cell, so wait and retry next step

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
        if self.schedule.steps == 300:
            self.running = False

        # 0. obstacle moves first so vehicles react to it this same step
        if self.obstacle_type == "crossing":
            self.update_crossing()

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
        self.schedule.step()
        self._measure()
        self.averages.append(self.average_speed)
        self.flows.append(self.flow)
        self.occupancies.append(self.occupancy)
        self.datacollector.collect(self)

        # 3. photo of the road: vehicles = 1, obstacles = 0.5 (grey)
        frame = np.where(self.occ >= 0, 1.0, 0.0)
        frame[self.occ == OBSTACLE] = 0.5
        self.space_time.append(frame)

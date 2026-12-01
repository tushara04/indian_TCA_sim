'''from mesa import Model, Agent
from mesa.time import SimultaneousActivation
from mesa.space import SingleGrid
from mesa.datacollection import DataCollector
import numpy as np


class VehicleAgent(Agent):
    """
    Vehicle agent
    """

    def __init__(self, pos, model, max_speed, slow_prob):
        """
        Create a new vehicle agent.
        Args:
           pos: Agent initial position in x, y.
           model: The model the agent is associated with.
           max_speed: The maximum number of cells an agent can move in a single step
        """
        super().__init__(pos, model)
        self.pos = pos
        self.speed = 0
        self.max_speed = max_speed
        self._next_pos = None
        self.slow_prob = slow_prob
        self.space_time = []

    def step(self):
        """
        Calculates the next position of the agent based on several factors:
        - Current Speed
        - Max Speed
        - Proximity of agent ahead of it
        - Random chance of deceleration
        """
        # STEP 1: ACCELERATION
        if self.speed < self.max_speed:
            self.speed += 1

        # STEP 2: DECELERATION
        distance_to_next = 0
        (x, y) = self.pos
        for distance in range(self.max_speed):
            distance += 1
            test_x = x + distance
            test_pos = self.model.grid.torus_adj((test_x, y))
            if self.model.grid.is_cell_empty(test_pos):
                distance_to_next += 1
                if distance_to_next == self.speed:
                    break
            else:
                break
        self.speed = distance_to_next

        # STEP 3: RANDOMISATION
        if self.random.random() < self.slow_prob and self.speed > 0:
            self.speed -= 1

        # STEP 4: MOVEMENT
        self._next_pos = self.pos
        (x, y) = self._next_pos
        x += self.speed
        self._next_pos = self.model.grid.torus_adj((x, y))

        self.model.total_speed = self.model.total_speed + self.speed


    def advance(self):
        """
        Moves the agent to its next position.
        """
        self.model.grid.move_agent(self, self._next_pos)

    def try_change_lane(self):
        m = self.model
        x, y = self.pos
        v_want = min(self.speed + 1, self.max_speed)
    
        # motivation: am I actually blocked?
        if m.gap_ahead(x, y, v_want) >= v_want:
            return
    
        options = [l for l in (y - 1, y + 1) if 0 <= l < m.lanes]
        m.random.shuffle(options)
    
        for y2 in options:
            if not m.grid.is_cell_empty((x, y2)):
                continue                                    # side cell is taken
            if m.gap_ahead(x, y2, v_want) < v_want:
                continue                                    # no improvement there
            if m.gap_behind(x, y2, m.general_max_speed) < m.general_max_speed:
                continue                                    # unsafe for follower
            if self.random.random() < m.change_prob:
                m.grid.move_agent(self, (x, y2))
                m.lane_changes += 1
                return


class NaSchTraffic(Model):
    """
    Model class for the Nagel and Schreckenberg traffic model.
    """

    def __init__(self, height=2, width=60, vehicle_quantity=5, general_max_speed=4, slow_prob=0.3, change_prob=1.0, seed=None):
        

        super().__init__(seed=seed)
        self.height = height
        self.lanes = height
        self.width = width
        self.vehicle_quantity = min(vehicle_quantity, width*height)
        self.change_prob = change_prob
        self.lane_changes = 0
        
        self.general_max_speed = general_max_speed
        self.schedule = SimultaneousActivation(self)
        self.grid = SingleGrid(width, height, torus=True)
        self.slow_prob = slow_prob

        self.average_speed = 0.0
        self.averages = []
        self.space_time = []
        self.total_speed = 0

        self.datacollector = DataCollector(
            model_reporters={"Average_Speed": "average_speed", "Lane_Changes": "lane_changes",},  # Model-level count of average speed of all agents
            # For testing purposes, agent's individual x position and speed
            agent_reporters={
                "PosX": lambda x: x.pos[0],
                "Speed": lambda x: x.speed,
            },
        )

        # Set up agents
        # We use a grid iterator that returns
        # the coordinates of a cell as well as
        # its contents. (coord_iter)
        cells = list(self.grid.coord_iter())
        self.random.shuffle(cells)
        for vehicle_iter in range(0, self.vehicle_quantity):
            cell = cells[vehicle_iter]
            (content, x, y) = cell
            agent = VehicleAgent((x, y), self, general_max_speed, slow_prob)
            #edited
            #self.grid.position_agent(agent, (x, y))
            self.grid.position_agent(agent, x,y)
            self.schedule.add(agent)

        self.running = True
        self.datacollector.collect(self)

    def gap_ahead(self, x, y, limit):
        gap = 0
        for d in range(1, limit + 1):
            if self.grid.is_cell_empty(self.grid.torus_adj((x + d, y))):
                gap += 1
            else:
                break
        return gap

    def gap_behind(self, x, y, limit):
        gap = 0
        for d in range(1, limit + 1):
            if self.grid.is_cell_empty(self.grid.torus_adj((x - d, y))):
                gap += 1
            else:
                break
        return gap


    def step(self):
        """
        Run one step of the model. Calculate current average speed of all agents.
        """
        if self.schedule.steps == 100:
            self.running = False
        self.total_speed = 0
        # Step all agents, then advance all agents
        self.schedule.step()
        if self.schedule.get_agent_count() > 0:
            self.average_speed = self.total_speed / self.schedule.get_agent_count()
        else:
            self.average_speed = 0
        self.averages.append(self.average_speed)
        # collect data
        self.datacollector.collect(self)

        row = np.zeros(self.width)
        for a in self.schedule.agents:
            row[a.pos[0]] = 1
        self.space_time.append(row)

        self.lane_changes = 0
        if self.lanes > 1:
            cars = list(self.schedule.agents)
            self.random.shuffle(cars)      # random order avoids two cars taking one cell
            for car in cars:
                car.try_change_lane()


'''

import numpy as np
from mesa import Model, Agent
from mesa.time import SimultaneousActivation
from mesa.space import SingleGrid
from mesa.datacollection import DataCollector

# A distracted driver only causes a real crash if they were already moving at least this fast
# (cells/step) at the start of the step. Below that they manage to brake in time.
MIN_CRASH_SPEED = 2


class ObstacleAgent(Agent):
    """A blocked cell. It sits on the grid but is never added to the schedule.
    kind: "fixed", "crossing" (their single pedestrians, or one pedestrian of a nervous group),
          "red_light", or "accident" (a blocked cell round a crash)."""

    def __init__(self, uid, model, kind):
        super().__init__(uid, model)
        self.kind = kind
        self.group = None           # the nervous-pedestrian line this cell belongs to (if any)
        self.accident = None        # the crash this cell belongs to (accident cells only)


class VehicleAgent(Agent):
    def __init__(self, pos, model, max_speed, slow_prob):
        super().__init__(pos, model)
        self.pos = pos
        self.speed = 0
        self.max_speed = max_speed
        self.slow_prob = slow_prob
        self._next_pos = None
        self.accident = None         # the Accident this vehicle is stuck in (None = free to drive)
        self.crashed_into = None     # set during a step if the driver failed to stop

    def try_change_lane(self):
        if self.accident:            # a wrecked vehicle cannot change lane
            return
        m = self.model
        x, y = self.pos
        v_want = min(self.speed + 1, self.max_speed)

        # motivation: am I actually blocked?
        if m.gap_ahead(x, y, v_want) >= v_want:
            return

        # if what blocks me is an accident (a wreck or its blocked zone), nobody wants to stay
        # trapped: change lane for sure whenever a safe gap exists (hardcoded probability 1)
        p_change = 1.0 if m.blocked_by_accident(x, y, self.max_speed) else m.change_prob

        options = [l for l in (y - 1, y + 1) if 0 <= l < m.lanes]
        m.random.shuffle(options)

        for y2 in options:
            if not m.grid.is_cell_empty((x, y2)):
                continue
            if m.gap_ahead(x, y2, v_want) < v_want:
                continue
            if m.gap_behind(x, y2, m.general_max_speed) < m.general_max_speed:
                continue
            if self.random.random() < p_change:
                m.grid.move_agent(self, (x, y2))
                m.lane_changes += 1
                return

    def step(self):
        if self.accident:            # stuck in a crash: stay exactly where we are
            self.speed = 0
            self._next_pos = self.pos
            self.model.pre_move_cars.append((self.pos[0], self.pos[1], 0))
            return

        v_before = self.speed

        # 1. accelerate
        if self.speed < self.max_speed:
            self.speed += 1

        # 2. brake to avoid whatever is ahead (a car, obstacle, or yellow light if stoppable)
        distance_to_next = 0
        (x, y) = self.pos
        yellow_active = (self.model.obstacle_type == "traffic_light"
                         and self.model.light_state == "yellow")
        blocker = None
        for distance in range(self.max_speed):
            distance += 1
            test_pos = self.model.grid.torus_adj((x + distance, y))
            # If approaching a yellow light, stop only if we aren't already too close
            if yellow_active and test_pos[0] == self.model.light_x and distance > self.speed:
                break
            if self.model.grid.is_cell_empty(test_pos):
                distance_to_next += 1
                if distance_to_next == self.speed:
                    break
            else:
                blocker = self.model.grid.get_cell_list_contents([test_pos])[0]
                break

        # NaSch drivers never crash, because they always brake in time. A crash needs a reason,
        # so: with probability `distraction` the driver is not looking this step and does not
        # brake. If something solid is within reach and they were moving at speed, they hit it.
        # Drivers can see a wreck or its blocked zone ahead, so those are far less likely to be
        # hit (pileup_factor, default 0 = never). That stops one crash snowballing into many.
        p = self.model.distraction
        if blocker is not None and getattr(blocker, "accident", None) is not None:
            p *= self.model.pileup_factor
        if (blocker is not None and self.model.crashable(blocker)
                and distance_to_next < self.speed
                and v_before >= MIN_CRASH_SPEED
                and p > 0 and self.random.random() < p):
            self.crashed_into = blocker
            self.speed = distance_to_next            # drives right up to it and stops there
        else:
            self.speed = distance_to_next
            # 3. random slowdown
            if self.random.random() < self.slow_prob and self.speed > 0:
                self.speed -= 1

        # 4. compute (but don't yet make) the move
        self._next_pos = self.model.grid.torus_adj((x + self.speed, y))
        self.model.total_speed += self.speed
        self.model.pre_move_cars.append((x, y, self.speed))

    def advance(self):
        self.model.grid.move_agent(self, self._next_pos)
        if self.crashed_into is not None:
            # do not build the accident yet: other vehicles are still moving this step
            self.model.pending_crashes.append((self, self.crashed_into))
            self.crashed_into = None


class Accident:
    """One crash site. The vehicles (and pedestrian groups) involved are stuck, and the cells
    next to them are blocked, until the timer runs out. Then everything clears."""

    def __init__(self, model):
        self.model = model
        self.vehicles = []
        self.groups = []
        self.zone = {}               # (x, y) -> the blocking ObstacleAgent, or None if not placed yet
        self.timer = model.accident_duration

    def involved_cells(self):
        cells = [v.pos for v in self.vehicles]
        for g in self.groups:
            cells += g.cells_now()
        return cells

    def refresh_zone(self):
        """Blocked area = `accident_reach` cells up, down, left and right of every involved cell."""
        m = self.model
        involved = set(self.involved_cells())
        for (x, y) in involved:
            for d in range(1, m.accident_reach + 1):
                for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d)):
                    y2 = y + dy
                    if not 0 <= y2 < m.lanes:        # the road edge, nothing beyond it
                        continue
                    cell = ((x + dx) % m.width, y2)
                    if cell not in involved and cell not in self.zone:
                        self.zone[cell] = None
        # a cell that has since become part of the crash itself is not a "zone" cell any more
        for cell in involved:
            if self.zone.get(cell, 1) is None:
                del self.zone[cell]

    def fill(self):
        """Put a blocker on every zone cell that is empty right now (others get one when freed)."""
        m = self.model
        for cell, obs in self.zone.items():
            if obs is None and m.grid.is_cell_empty(cell):
                obs = ObstacleAgent("accident_%d_%d_%d" % (id(self), cell[0], cell[1]), m, "accident")
                obs.accident = self
                m.grid.place_agent(obs, cell)
                self.zone[cell] = obs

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
        for obs in self.zone.values():
            if obs is not None:
                m.grid.remove_agent(obs)
        for v in self.vehicles:
            v.accident = None                        # free to drive off again (speed is 0)
        for g in self.groups:
            g.remove(hit=True)                       # pedestrians involved are taken off the road
        self.zone = {}


class PedGroup:
    """Pedestrians who decided to cross together. They cross side by side as a block: a group of
    n takes up n adjacent cells (x0 ... x0 + n - 1) in whichever lane it is in."""

    def __init__(self, model, n, kerb, desperate, x0):
        self.model = model
        self.n = n
        self.kerb = kerb                             # 0 = starts at lane 0, 1 = starts at last lane
        self.dir = 1 if kerb == 0 else -1
        self.start = 0 if kerb == 0 else model.lanes - 1
        self.x0 = x0 % model.width                   # leftmost cell of the group
        self.desperate = desperate                   # ran out of patience: will not check traffic speed
        self.lane = None                             # None = still on the kerb
        self.timer = 0
        self.obs = []                                # the ObstacleAgents currently on the road
        self.accident = None
        self.stuck = 0                               # steps in a row it has been unable to step on
        self.tolerance = 1.0                         # multiplies the speed limit of rule 2 (grows with impatience and crowd size)

    def xs(self):
        return [(self.x0 + i) % self.model.width for i in range(self.n)]

    def cells_now(self):
        return [] if self.lane is None else [(x, self.lane) for x in self.xs()]

    def remove(self, hit):
        m = self.model
        for o in self.obs:
            m.grid.remove_agent(o)
        self.obs = []
        if self in m.groups:
            m.groups.remove(self)
        if hit:
            m.peds_hit += self.n
        else:
            m.peds_crossed += self.n
            m.groups_crossed += 1


class NaSchTraffic(Model):
    def __init__(self, height=2, width=60, vehicle_quantity=5,
                 general_max_speed=4, slow_prob=0.3, change_prob=1.0,
                 obstacle_type="none",
                 obstacle_lane=0, obstacle_x=30, obstacle_length=1,
                 crossing_from="lane 0",
                 crossing_dwell=4, crossing_gap=15,
                 light_x=30, red_start_step=40, red_duration=20,
                 # --- nervous pedestrians (obstacle_type="nervous_crossing") ---
                 nervous_from="both",  # which kerb(s) pedestrians gather at: "lane 0", "last lane", "both"
                 ped_arrival=0.08,    # chance per step that one more pedestrian reaches a kerb
                                      #   (anywhere along it: there is no fixed crossing spot)
                 gather_radius=4,     # pedestrians within this many cells of each other count as one crowd
                 group_min=3,         # a crowd this big feels confident enough to cross
                 ped_patience=80,     # steps after which waiting pedestrians cross anyway (and
                                      #   stop checking traffic speed, because they are fed up)
                 speed_rule=True,     # only step out if the nearest approaching vehicle is slow
                 group_cap=8,         # biggest crowd that can wait at a kerb
                 ped_squeeze=8,       # a block on the road that cannot move on for this many steps slips between the
                                      #   stopped vehicles and is across (0 = off: blocks wait for as long as it takes)
                 ped_shift=3,         # on the road, a block looks up to this many cells sideways for a gap (only if ped_squeeze > 0)
                 gradual_impatience=True,  # the longer the first pedestrian has waited, the smaller the crowd they
                                      #   need and the faster the traffic they will accept (False = hard deadline only)
                 crowd_boost=0.25,    # each extra pedestrian in the crowd raises the accepted traffic speed by this
                                      #   fraction (0 = off); capped at 2.5x, after Faria et al. (1.5-2.5x)
                 # --- accidents (work with every obstacle type) ---
                 distraction=0.0,     # chance per step that a driver does not brake
                 accident_duration=60,  # steps until a crash site clears
                 accident_reach=1,    # blocked cells up/down/left/right of each wrecked vehicle
                 pileup_factor=0.0,   # 0 = nobody drives into a visible wreck; 1 = same chance as anything
                 max_steps=300,
                 seed=None):
        super().__init__(seed=seed)
        self.height = height
        self.lanes = height
        self.width = width
        self.general_max_speed = general_max_speed
        self.slow_prob = slow_prob
        self.change_prob = change_prob
        self.lane_changes = 0
        self.schedule = SimultaneousActivation(self)
        self.grid = SingleGrid(width, height, torus=True)

        self.average_speed = 0.0
        self.averages = []
        self.space_time = []
        self.pre_move_cars = []
        self.total_speed = 0

        # obstacles
        self.obstacle_type = obstacle_type
        self.obstacles = []             # fixed obstacle cells
        self.crossing_obs = []          # active crossing pedestrians
        self.crossing_counter = 0       # unique id counter for pedestrians
        self.crossing_from = crossing_from
        self.crossing_dwell = crossing_dwell
        self.crossing_gap = crossing_gap
        self.crossing_timer = crossing_gap  # can make it a 1 if i want a pedestrian to appear right at the start
        
        # single-event traffic light
        self.light_x = min(light_x, width - 1)
        self.red_start_step = red_start_step
        self.red_duration = red_duration
        self.yellow_duration = 3
        self.light_state = "green"
        self.light_obs = []             # active red-light blockers on grid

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
        self.groups = []                # the groups crossing right now (any number, anywhere)
        self.peds_crossed = 0           # pedestrians who got across
        self.groups_crossed = 0         # ...in this many groups
        self.peds_hit = 0               # pedestrians involved in a crash
        self.group_sizes = []           # size of every group at the moment it set off

        # accidents
        self.distraction = distraction
        self.accident_duration = accident_duration
        self.accident_reach = accident_reach
        self.pileup_factor = pileup_factor
        self.accidents = []             # crash sites that are active right now
        self.pending_crashes = []
        self.collisions = 0
        self.max_steps = max_steps
        if obstacle_type == "fixed":
            lane = min(obstacle_lane, self.lanes - 1)
            for i in range(min(obstacle_length, width - 1)):
                obs = ObstacleAgent("obstacle_%d" % i, self, "fixed")
                self.grid.place_agent(obs, ((obstacle_x + i) % width, lane))
                self.obstacles.append(obs)

        self.datacollector = DataCollector(
            model_reporters={"Average_Speed": "average_speed",
                             "Lane_Changes": "lane_changes",
                             "Collisions": "collisions",
                             "Active_Accidents": lambda m: len(m.accidents)},
            agent_reporters={"PosX": lambda a: a.pos[0],
                             "Speed": lambda a: a.speed},
        )

        # cars go only in cells that are still free
        cells = [(x, y) for x in range(width) for y in range(height)
                 if self.grid.is_cell_empty((x, y))]
        self.vehicle_quantity = min(vehicle_quantity, len(cells))
        self.random.shuffle(cells)
        for i in range(self.vehicle_quantity):
            x, y = cells[i]
            agent = VehicleAgent((x, y), self, general_max_speed, slow_prob)
            self.grid.position_agent(agent, x, y)
            self.schedule.add(agent)

        self.running = True
        self.datacollector.collect(self)

    # helper functions
    def gap_ahead(self, x, y, limit):
        gap = 0
        for d in range(1, limit + 1):
            if self.grid.is_cell_empty(self.grid.torus_adj((x + d, y))):
                gap += 1
            else:
                break
        return gap

    def gap_behind(self, x, y, limit):
        gap = 0
        for d in range(1, limit + 1):
            if self.grid.is_cell_empty(self.grid.torus_adj((x - d, y))):
                gap += 1
            else:
                break
        return gap

    def blocked_by_accident(self, x, y, limit):
        """Is the first thing ahead (within `limit` cells) a wreck or a cell of an accident zone?"""
        for d in range(1, limit + 1):
            cell = self.grid.torus_adj((x + d, y))
            if not self.grid.is_cell_empty(cell):
                a = self.grid.get_cell_list_contents([cell])[0]
                return getattr(a, "accident", None) is not None
        return False

    def crashable(self, thing):
        """Things a distracted driver can really hit: other vehicles, fixed obstacles, accident
        cells and nervous pedestrians. (Not red lights, and not the single pedestrians of the
        plain "crossing" obstacle, which have no group.)"""
        if isinstance(thing, VehicleAgent):
            return True
        return thing.kind == "fixed" or thing.kind == "accident" or thing.group is not None

    def active_obstacles(self):
        """Obstacles currently on the road (used by the plots)."""
        out = []
        if self.obstacle_type == "fixed":
            out += self.obstacles
        elif self.obstacle_type == "crossing":
            out += [p["agent"] for p in self.crossing_obs]
        elif self.obstacle_type == "traffic_light":
            out += self.light_obs
        for g in self.groups:
            out += g.obs
        for a in self.accidents:
            out += [o for o in a.zone.values() if o is not None]
        return out

    def update_light(self):
        t = self.schedule.steps + 1
        yellow_start = max(1, self.red_start_step - self.yellow_duration)
        red_end = self.red_start_step + self.red_duration

        if yellow_start <= t < self.red_start_step:
            self.light_state = "yellow"
        elif self.red_start_step <= t < red_end:
            self.light_state = "red"
            occupied_lanes = {obs.pos[1] for obs in self.light_obs}
            for y in range(self.lanes):
                if y not in occupied_lanes and self.grid.is_cell_empty((self.light_x, y)):
                    obs = ObstacleAgent("light_%d" % y, self, "red_light")
                    self.grid.place_agent(obs, (self.light_x, y))
                    self.light_obs.append(obs)
        else:
            if self.light_state != "green":
                self.light_state = "green"
                for obs in self.light_obs:
                    self.grid.remove_agent(obs)
                self.light_obs = []

    def update_crossing(self):
        # 1. advance all currently crossing pedestrians independently
        remaining = []
        for p in self.crossing_obs:
            p["timer"] -= 1
            if p["timer"] > 0:
                remaining.append(p)
                continue

            nxt = p["lane"] + p["dir"]
            if nxt < 0 or nxt >= self.lanes:       # finished crossing the whole road
                self.grid.remove_agent(p["agent"])
            elif self.grid.is_cell_empty((p["x"], nxt)):
                self.grid.move_agent(p["agent"], (p["x"], nxt))
                p["lane"] = nxt
                p["timer"] = self.crossing_dwell
                remaining.append(p)
            else:
                remaining.append(p)                # blocked by a car; retry next step
        self.crossing_obs = remaining

        # 2. spawn new pedestrians on their own independent timer
        self.crossing_timer -= 1
        if self.crossing_timer <= 0:
            start = 0 if self.crossing_from == "lane 0" else self.lanes - 1
            direction = 1 if start == 0 else -1
            free_xs = [x for x in range(self.width) if self.grid.is_cell_empty((x, start))]
            if free_xs:
                cx = self.random.choice(free_xs)
                obs = ObstacleAgent("crossing_%d" % self.crossing_counter, self, "crossing")
                self.crossing_counter += 1
                self.grid.place_agent(obs, (cx, start))
                self.crossing_obs.append({
                    "agent": obs,
                    "x": cx,
                    "lane": start,
                    "dir": direction,
                    "timer": self.crossing_dwell,
                })
                self.crossing_timer = self.crossing_gap

    def waiting_now(self):
        return len(self.waiting[0]) + len(self.waiting[1])

    # ---------- pedestrians ----------
    def approach_speed(self, x0, lane):
        """Speed of the nearest vehicle coming towards cell x0 in this lane (looking back up to
        2 x max speed cells). 0 if there is none or it is not moving."""
        for d in range(1, 2 * self.general_max_speed + 1):
            cell = self.grid.torus_adj((x0 - d, lane))
            if not self.grid.is_cell_empty(cell):
                a = self.grid.get_cell_list_contents([cell])[0]
                return a.speed if isinstance(a, VehicleAgent) else 0
        return 0

    def try_enter(self, g, lane):
        """Can group g step into `lane` right now? If yes, move it there."""
        # Already on the road? Then the block may also slide a few cells sideways to find a gap.
        shifts = [0]
        if self.ped_squeeze > 0 and g.lane is not None:
            for s in range(1, self.ped_shift + 1):
                shifts += [s, -s]
        chosen = None
        for s in shifts:
            xs = [(x + s) % self.width for x in g.xs()]
            cells = [(x, lane) for x in xs]
            # rule 1: the whole group needs free cells side by side in that lane
            if not all(self.grid.is_cell_empty(c) for c in cells):
                continue
            # rule 2: the nearest approaching vehicle must be slow enough. The more lanes still to
            # cross, the slower it must be:  speed < tolerance * v_max / (lanes left to cross).
            # Nobody checks this once they are desperate (patience ran out).
            if self.speed_rule and not g.desperate:
                lanes_left = (self.lanes - lane) if g.dir == 1 else (lane + 1)
                fastest = max(self.approach_speed(x, lane) for x in xs)
                if fastest >= g.tolerance * self.general_max_speed / lanes_left:
                    continue
            chosen = (s, cells)
            break
        if chosen is None:
            return False
        g.x0 = (g.x0 + chosen[0]) % self.width
        cells = chosen[1]
        for o in g.obs:                              # leave the lane they were in
            self.grid.remove_agent(o)
        g.obs = []
        for c in cells:                              # take the new one
            o = ObstacleAgent("ped_%d_%d_%d" % (id(g), c[0], c[1]), self, "crossing")
            o.group = g
            self.grid.place_agent(o, c)
            g.obs.append(o)
        g.lane = lane
        g.timer = self.crossing_dwell
        return True

    def offset(self, x, anchor):
        """Signed distance from anchor to x round the ring, in cells."""
        return ((x - anchor + self.width // 2) % self.width) - self.width // 2

    def update_pedestrians(self):
        steps = self.schedule.steps
        # 1. pedestrians keep turning up anywhere along the kerb(s) and wait
        for kerb in self.kerbs:
            if self.random.random() < self.ped_arrival and len(self.waiting[kerb]) < self.width:
                self.waiting[kerb].append([self.random.randrange(self.width), steps])

        # 2. groups that are already crossing move along (each one on its own)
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
                if p not in self.waiting[kerb]:      # already left with an earlier group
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
    def register_crash(self, veh, blocker):
        acc, group = None, None
        if isinstance(blocker, VehicleAgent):
            acc = blocker.accident                   # already wrecked? then this is a pile-up
        elif blocker.kind == "accident":
            acc = blocker.accident                   # drove into an existing crash site
        elif blocker.kind == "crossing":
            group = blocker.group
            acc = group.accident
        if acc is None:
            acc = Accident(self)
            self.accidents.append(acc)
        for v in (veh, blocker):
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

    # one time step
    def step(self):
        if self.schedule.steps == self.max_steps:
            self.running = False

        # 0. crash sites age (and clear), then obstacles move, so cars react this same step
        for a in list(self.accidents):
            if not a.update():
                self.accidents.remove(a)
        if self.obstacle_type == "crossing":
            self.update_crossing()
        elif self.obstacle_type == "traffic_light":
            self.update_light()
        elif self.obstacle_type == "nervous_crossing":
            self.update_pedestrians()

        # 1. lane changes
        self.lane_changes = 0
        if self.lanes > 1:
            cars = list(self.schedule.agents)
            self.random.shuffle(cars)
            for car in cars:
                car.try_change_lane()

        # 2. normal NaSch update
        self.total_speed = 0
        self.pre_move_cars = []
        self.pending_crashes = []
        self.schedule.step()

        # now that everybody has moved, build the accident sites. A driver only really hit
        # something if it is still there: a vehicle that drove off was never struck.
        for veh, blocker in self.pending_crashes:
            if isinstance(blocker, VehicleAgent) and blocker.speed > 0:
                continue
            self.register_crash(veh, blocker)

        n = self.schedule.get_agent_count()
        self.average_speed = self.total_speed / n if n > 0 else 0
        self.averages.append(self.average_speed)
        self.datacollector.collect(self)

        # 3. photo of the road: cars = 1, obstacles = 0.5 (grey)
        frame = np.zeros((self.lanes, self.width))
        for a in self.schedule.agents:
            frame[a.pos[1], a.pos[0]] = 1
        for o in self.active_obstacles():
            frame[o.pos[1], o.pos[0]] = 0.5
        self.space_time.append(frame)

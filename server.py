from mesa.visualization.ModularVisualization import ModularServer
from mesa.visualization.modules import TextElement
from mesa.visualization.UserParam import UserSettableParameter

from model import NaSchTraffic, COMPOSITIONS, VEHICLE_TYPES, CELL_LENGTH_M, CELL_WIDTH_M
from custom_modules import (AvgSpeedPlot, SpaceTimePlot, FundamentalPlot, RoadView, ParamFilter,
                            TYPE_COLORS)

SUB_LANES = 5           # 7 m road / 1.4 m cells
ROAD_CELLS = 2000       # 1 km / 0.5 m cells
CANVAS_W = 1000

TYPE_NAMES = {"car": "Car", "bus": "Bus", "truck": "Truck", "auto": "Auto (3-wheeler)", "tw": "Two-wheeler"}


class AgentElement(TextElement):
    """Vehicle count, speed, occupancy, and what the obstacles are doing."""

    def __init__(self):
        pass

    def render(self, model):
        v = model.average_speed
        kmh = v * CELL_LENGTH_M * 3.6
        placed = "Vehicles: %d" % model.vehicle_quantity
        if model.vehicle_quantity < model.requested_quantity:
            placed += " (only %d of %d fitted on the road)" % (model.vehicle_quantity, model.requested_quantity)
        per_km = model.vehicle_quantity / (model.width * CELL_LENGTH_M / 1000)
        text = "%s (%.0f per km) &nbsp; Average speed: %.1f cells/s (%.0f km/h) &nbsp; Occupancy: %.1f%% &nbsp; Flow: %.2f cells/s per sub-lane" % (
            placed, per_km, v, kmh, 100 * model.occupancy, model.flow)
        if "traffic_light" in model.active:
            text += "<br>Traffic light: <b>%s</b>" % model.light_state
        if "crossing" in model.active:
            text += "<br>Single pedestrians on the road: %d &nbsp; crossed: %d" % (
                len(model.crossing_obs), model.singles_crossed)
        if "nervous_crossing" in model.active:
            text += ("<br>Nervous pedestrians waiting: %d &nbsp; crossing: %d &nbsp; crossed: %d (in %d crowds) "
                     "&nbsp; slipped through stopped traffic: %d &nbsp; hit: %d"
                     % (model.waiting_now(), sum(g.n for g in model.groups), model.peds_crossed,
                        model.groups_crossed, model.squeezed, model.peds_hit))
        if model.distraction > 0 or model.collisions:
            text += "<br>Crashes so far: %d (%d into a moving vehicle) &nbsp; active accident sites: %d" % (
                model.collisions, model.rear_end_crashes, len(model.accidents))
        return text


class LegendElement(TextElement):
    """Colour key for vehicle types, with how many of each are on the road."""

    def __init__(self):
        pass

    def render(self, model):
        counts = {}
        for a in model.schedule.agents:
            counts[a.vtype] = counts.get(a.vtype, 0) + 1

        def item(color, label):
            return ('<span style="display:inline-block;width:12px;height:12px;'
                    'background:%s;margin:0 4px 0 12px;vertical-align:middle;"></span>%s' % (color, label))

        parts = ["<b>Legend:</b>"]
        for t, spec in VEHICLE_TYPES.items():
            if t in counts:
                parts.append(item(TYPE_COLORS[t], "%s %dx%d cells (%d)" % (
                    TYPE_NAMES[t], spec["length"], spec["width"], counts[t])))
        parts.append(' &nbsp; <span style="border:2px solid #FF0000;padding:0 4px;">red outline</span> = stopped')
        extra = []
        if model.fixed:
            extra.append(item("#000", "Fixed obstacle"))
        if "traffic_light" in model.active:
            extra.append(item("#D90429", "Red light (stop line)"))
        if "crossing" in model.active:
            extra.append(item("#00838F", "Single pedestrian"))
        if "nervous_crossing" in model.active:
            extra.append(item("#E91E63", "Nervous crowd crossing"))
            extra.append(item("#1E88E5", "Pedestrian waiting on the pavement"))
        if model.distraction > 0 or model.collisions:
            extra.append(item("#7B241C", "Crashed vehicle"))
            extra.append(item("#E67E22", "Blocked zone round a crash"))
        if extra:
            parts.append("<br>" + "".join(extra))
        parts.append("<br><small>1 cell = %.1f m long x %.1f m wide; %d sub-lanes; 1 step = 1 s. "
                     "Sub-lane 0 is at the top; traffic drives left to right.</small>"
                     % (CELL_LENGTH_M, CELL_WIDTH_M, model.lanes))
        return "".join(parts)


# define the elements of the visualisation
road_element = RoadView(w=CANVAS_W, segments=4, lane_px=10, title="Whole road (1 km ring, 4 strips of 250 m)")
zoom_element = RoadView(w=CANVAS_W, segments=1, lane_px=24, span=300, title="Close-up")
agent_element = AgentElement()
legend_element = LegendElement()
speed_chart = AvgSpeedPlot(w=CANVAS_W, h=250)
spacetime_plots = [SpaceTimePlot(lane=l, w=CANVAS_W, h=250) for l in range(SUB_LANES)]
fundamental_plot = FundamentalPlot(w=CANVAS_W, h=320)

# define the parameters of the model
model_params = {
    "height": SUB_LANES,
    "width": ROAD_CELLS,
    "composition": UserSettableParameter("choice", "Traffic composition",
                                         value="urban mix (50 car/5 bus/20 auto/25 TW)",
                                         choices=list(COMPOSITIONS)),
    "vehicle_quantity": UserSettableParameter("slider", "Vehicle quantity", 150, 1, 800, 1),
    "change_prob": UserSettableParameter("slider", "Lateral-shift probability", 1.0, 0.0, 1.0, 0.1),
    "max_steps": UserSettableParameter("slider", "Run length (steps = seconds)", 300, 100, 2000, 100),

    "obstacle_type": UserSettableParameter("choice", "Obstacle type", value="none",
                                           choices=["none", "fixed", "crossing", "traffic_light",
                                                    "nervous_crossing", "all"]),
    # fixed obstacle
    "obstacle_lane": UserSettableParameter("slider", "Fixed: sub-lane", 0, 0, SUB_LANES - 1, 1),
    "obstacle_x": UserSettableParameter("slider", "Fixed: position (cell)", 250, 0, ROAD_CELLS - 1, 10),
    "obstacle_length": UserSettableParameter("slider", "Fixed: length (cells)", 9, 1, 40, 1),
    # traffic light (one red phase)
    "light_x": UserSettableParameter("slider", "Light: position (cell)", 1750, 0, ROAD_CELLS - 1, 10),
    "red_start_step": UserSettableParameter("slider", "Light: red starts at step", 40, 1, 250, 1),
    "red_duration": UserSettableParameter("slider", "Light: red duration (steps)", 20, 1, 100, 1),
    "yellow_duration": UserSettableParameter("slider", "Light: yellow before red (steps)", 3, 0, 10, 1),
    # pedestrians (single and nervous): where they turn up and how fast they walk
    "ped_zone_x": UserSettableParameter("slider", "Pedestrians: middle of the crossing stretch (cell)",
                                        1250, 0, ROAD_CELLS - 1, 10),
    "ped_zone_length": UserSettableParameter("slider", "Pedestrians: length of the stretch (cells; 2000 = anywhere)",
                                             120, 10, ROAD_CELLS, 10),
    "crossing_dwell": UserSettableParameter("slider", "Pedestrians: steps per sub-lane (1 = 1.4 m/s)", 1, 1, 15, 1),
    # single pedestrians
    "crossing_from": UserSettableParameter("choice", "Crossing: starts at", value="lane 0",
                                           choices=["lane 0", "last lane"]),
    "crossing_gap": UserSettableParameter("slider", "Crossing: spawn interval (steps)", 15, 1, 100, 1),
    # nervous pedestrians: wait on the pavement; a crowd that is big enough and close enough crosses together
    "nervous_from": UserSettableParameter("choice", "Nervous: gather at", value="both",
                                          choices=["lane 0", "last lane", "both"]),
    "ped_arrival": UserSettableParameter("slider", "Nervous: arrival rate per kerb (per step)", 0.08, 0.01, 0.6, 0.01),
    "gather_radius": UserSettableParameter("slider", "Nervous: how close (cells) counts as one crowd", 10, 0, 40, 1),
    "group_min": UserSettableParameter("slider", "Nervous: crowd needed to feel confident", 3, 1, 8, 1),
    "ped_patience": UserSettableParameter("slider", "Nervous: patience (steps, then cross anyway)", 80, 10, 400, 10),
    "speed_rule": UserSettableParameter("checkbox", "Nervous: wait for slow traffic (v < vmax / sub-lanes left)", True),
    "gradual_impatience": UserSettableParameter("checkbox", "Nervous: impatience grows (need fewer people, accept faster traffic)", True),
    "crowd_boost": UserSettableParameter("slider", "Nervous: safety in numbers (speed bonus per extra person)", 0.25, 0.0, 0.5, 0.05),
    "ped_squeeze": UserSettableParameter("slider", "Nervous: max steps stuck on the road (0 = no limit)", 8, 0, 40, 1),
    "ped_shift": UserSettableParameter("slider", "Nervous: sidestep to find a gap (cells)", 6, 0, 20, 1),
    # accidents (work with every obstacle type)
    "distraction": UserSettableParameter("slider", "Accidents: driver distraction chance per step", 0.0, 0.0, 0.2, 0.001),
    "crash_speed": UserSettableParameter("slider", "Accidents: slowest speed that still crashes (cells/s)", 10, 1, 30, 1),
    "rear_end": UserSettableParameter("checkbox", "Accidents: can also run into a vehicle that is still moving", True),
    "accident_duration": UserSettableParameter("slider", "Accidents: steps until cleared", 60, 10, 300, 5),
    "accident_reach": UserSettableParameter("slider", "Accidents: blocked sub-lanes beside a wreck", 1, 0, 3, 1),
    "pileup_factor": UserSettableParameter("slider", "Accidents: pile-up chance (0 = drivers see the wreck)", 0.0, 0.0, 1.0, 0.05),
    # vehicles stuck behind something that will not move
    "forced_shift": UserSettableParameter("checkbox", "Forced shift round a fixed obstacle or wreck (off = paper rules only)", True),
}

# instantiate server
server = ModularServer(
    NaSchTraffic,
    [ParamFilter(), road_element, zoom_element, legend_element, agent_element, speed_chart,
     *spacetime_plots, fundamental_plot],
    "Master Traffic Model (heterogeneous traffic, obstacles, pedestrians, accidents)",
    model_params,
)
server.port = 8555

if __name__ == "__main__":
    server.launch()

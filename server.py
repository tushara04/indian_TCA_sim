from mesa.visualization.ModularVisualization import ModularServer
from mesa.visualization.modules import CanvasGrid, TextElement
from mesa.visualization.UserParam import UserSettableParameter

from model import NaSchTraffic, ObstacleAgent
from custom_modules import AvgSpeedPlot, SpaceTimePlot, FundamentalPlot, ParamFilter, KerbStrip

# Define some colours for later use
# Red
STOPPED_COLOR = ["#FF0000", "#FF9999"]
# Orange
SLOW_COLOR = ["#FFAB00", "#FFCB62"]
# Green
FAST_COLOR = ["#2BCB00", "#8EE484"]


class AgentElement(TextElement):
    """
    Display text for the number of agents, density, and average speed.
    """

    def __init__(self):
        pass

    def render(self, model):
        count = model.schedule.get_agent_count()
        density = count / (model.width * model.lanes)
        text_1 = "Number of agents: %d &nbsp;&nbsp;&nbsp;" % count
        text_2 = "Density: %.3f &nbsp;&nbsp;&nbsp;" % density
        text_3 = "Average Speed: %.2f" % model.average_speed
        text_4 = ""
        if model.obstacle_type == "nervous_crossing":
            text_4 += ("<br>Pedestrians waiting: %d &nbsp; crossed: %d (in %d groups) &nbsp; hit: %d"
                       % (model.waiting_now(), model.peds_crossed, model.groups_crossed, model.peds_hit))
        if model.distraction > 0 or model.collisions:
            text_4 += "<br>Crashes so far: %d &nbsp; active accident sites: %d" % (model.collisions, len(model.accidents))
        return text_1 + text_2 + text_3 + text_4
        
class LegendElement(TextElement):
    """Colour legend that updates with the max-speed slider."""

    def __init__(self):
        pass

    def render(self, model):
        half = int(model.general_max_speed / 2)
        vmax = model.general_max_speed

        def item(color, label):
            return (
                '<span style="display:inline-block;width:12px;height:12px;'
                'border-radius:50%%;background:%s;margin:0 4px 0 12px;'
                'vertical-align:middle;"></span>%s' % (color, label)
            )

        slow = "speed 1" if half <= 1 else "speed 1&ndash;%d" % half
        fast = "speed %d" % vmax if half + 1 == vmax else "speed %d&ndash;%d" % (half + 1, vmax)

        return (
            "<b>Legend:</b>"
            + item("#FF0000", "Stopped (speed 0)")
            + item("#FFAB00", "Slow (%s)" % slow)
            + item("#2BCB00", "Fast (%s)" % fast)
            + item("#7B241C", "Crashed vehicle")
            + item("#E67E22", "Accident zone")
            + item("#E91E63", "Nervous pedestrians crossing (as a group)")
            + item("#1E88E5", "Pedestrians waiting (on pavement strip)")
        )

def vehicle_draw(agent):
    if agent is None:
        return
    if isinstance(agent, ObstacleAgent):
        if agent.kind == "fixed":
            color = "#000000"       # black
        elif agent.kind == "red_light":
            color = "#D90429"       # red
        elif agent.kind == "accident":
            color = "#E67E22"       # orange (blocked zone round a crash)
        elif agent.group is not None:
            color = "#E91E63"       # pink (nervous pedestrians crossing as a group)
        else:
            color = "#6A0DAD"       # purple (crossing)
        return {"Shape": "rect", "w": 1, "h": 1, "Filled": "true",
                "Layer": 0, "Color": color}

    portrayal = {"Shape": "circle", "r": 0.5, "Filled": "true", "Layer": 0}
    if agent.accident is not None:
        color = "#7B241C"           # crashed vehicle
    elif agent.speed == 0:
        color = STOPPED_COLOR
    elif agent.speed > int(agent.max_speed / 2):
        color = FAST_COLOR
    else:
        color = SLOW_COLOR
    portrayal["Color"] = color
    return portrayal

LANES = 10
CANVAS_W = 1000

# define the elements of the visualisation
agent_element = AgentElement()
canvas_element = CanvasGrid(vehicle_draw, 60, LANES, CANVAS_W, 20 * LANES)
# Mesa draws lane 0 at the BOTTOM of the canvas, so kerb 0 (lane 0 side) goes below the road
kerb_top = KerbStrip(kerb=1, w=CANVAS_W, h=40)
kerb_bottom = KerbStrip(kerb=0, w=CANVAS_W, h=40)
legend_element = LegendElement()
speed_chart = AvgSpeedPlot(w=CANVAS_W, h=250)
spacetime_plots = [SpaceTimePlot(lane=l, w=CANVAS_W, h=250) for l in range(LANES)]
fundamental_plot = FundamentalPlot(w=CANVAS_W, h=320)
# define the parameters of the model
model_params = {
    "height": LANES,
    "width": 60,
    "vehicle_quantity": UserSettableParameter("slider", "Vehicle Quantity", 10, 1, 60 * LANES - 1, 1),
    "general_max_speed": UserSettableParameter("slider", "Max speed", 4, 1, 6, 1),
    "slow_prob": UserSettableParameter("slider", "Slowdown probability", 0.3, 0.0, 1.0, 0.05),
    "change_prob": UserSettableParameter("slider", "Lane-change probability", 1.0, 0.0, 1.0, 0.1),

    "obstacle_type": UserSettableParameter("choice", "Obstacle type", value="none",
                                           choices=["none", "fixed", "crossing", "traffic_light", "nervous_crossing"]),
    # fixed obstacle
    "obstacle_lane": UserSettableParameter("slider", "Fixed: lane", 0, 0, max(LANES - 1, 1), 1),
    "obstacle_x": UserSettableParameter("slider", "Fixed: position", 30, 0, 59, 1),
    "obstacle_length": UserSettableParameter("slider", "Fixed: length (cells)", 1, 1, 10, 1),
    # crossing obstacle
    "crossing_from": UserSettableParameter("choice", "Crossing: starts at", value="lane 0",
                                           choices=["lane 0", "last lane"]),
    "crossing_dwell": UserSettableParameter("slider", "Crossing: steps per lane", 4, 1, 15, 1),
    "crossing_gap": UserSettableParameter("slider", "Crossing: spawn interval (steps)", 15, 1, 100, 1),
    # nervous pedestrians: wait anywhere on the pavement; a crowd that is big enough and close enough crosses together
    "nervous_from": UserSettableParameter("choice", "Nervous: gather at", value="both",
                                          choices=["lane 0", "last lane", "both"]),
    "ped_arrival": UserSettableParameter("slider", "Nervous: arrival rate per kerb (anywhere along it)", 0.08, 0.01, 0.6, 0.01),
    "gather_radius": UserSettableParameter("slider", "Nervous: how close (cells) counts as one crowd", 4, 0, 15, 1),
    "group_min": UserSettableParameter("slider", "Nervous: crowd needed to feel confident", 3, 1, 8, 1),
    "ped_patience": UserSettableParameter("slider", "Nervous: patience (steps, then cross anyway)", 80, 10, 400, 10),
    "speed_rule": UserSettableParameter("checkbox", "Nervous: wait for slow traffic (v < vmax / lanes left)", True),
    "ped_squeeze": UserSettableParameter("slider", "Nervous: max steps stuck on the road (0 = no limit)", 8, 0, 40, 1),
    "ped_shift": UserSettableParameter("slider", "Nervous: sidestep to find a gap (cells)", 3, 0, 8, 1),
    "gradual_impatience": UserSettableParameter("checkbox", "Nervous: impatience grows (need fewer people, accept faster traffic)", True),
    "crowd_boost": UserSettableParameter("slider", "Nervous: safety in numbers (speed bonus per extra person)", 0.25, 0.0, 0.5, 0.05),
    # traffic light (single event)
    "light_x": UserSettableParameter("slider", "Light: position", 30, 0, 59, 1),
    "red_start_step": UserSettableParameter("slider", "Light: red starts at step", 40, 1, 250, 1),
    "red_duration": UserSettableParameter("slider", "Light: red duration (steps)", 20, 1, 100, 1),
    # accidents (work with every obstacle type)
    "distraction": UserSettableParameter("slider", "Accidents: driver distraction chance per step", 0.0, 0.0, 0.05, 0.001),
    "accident_duration": UserSettableParameter("slider", "Accidents: steps until cleared", 60, 10, 300, 5),
    "accident_reach": UserSettableParameter("slider", "Accidents: blocked cells round a wreck", 1, 0, 3, 1),
    "pileup_factor": UserSettableParameter("slider", "Accidents: pile-up chance (0 = drivers see the wreck)", 0.0, 0.0, 1.0, 0.05),
}

# instantiate server
server = ModularServer(
    NaSchTraffic,
    [ParamFilter(), kerb_top, canvas_element, kerb_bottom, legend_element, agent_element, speed_chart, *spacetime_plots, fundamental_plot],
    "Traffic Model",
    model_params,
)

# set server port
server.port = 8555
# edited
if __name__ == "__main__":
    server.launch()

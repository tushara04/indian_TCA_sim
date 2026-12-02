from mesa.visualization.ModularVisualization import ModularServer
from mesa.visualization.modules import TextElement
from mesa.visualization.UserParam import UserSettableParameter

from model import NaSchTraffic, COMPOSITIONS, VEHICLE_TYPES, CELL_LENGTH_M, CELL_WIDTH_M
from custom_modules import AvgSpeedPlot, SpaceTimePlot, FundamentalPlot, RoadView, TYPE_COLORS

SUB_LANES = 5           # 7 m road / 1.4 m cells
ROAD_CELLS = 2000       # 1 km / 0.5 m cells
CANVAS_W = 1000

TYPE_NAMES = {"car": "Car", "bus": "Bus", "truck": "Truck", "auto": "Auto (3-wheeler)", "tw": "Two-wheeler"}


class AgentElement(TextElement):
    """Vehicle count and average speed."""

    def __init__(self):
        pass

    def render(self, model):
        v = model.average_speed
        kmh = v * CELL_LENGTH_M * 3.6
        placed = "Vehicles: %d" % model.vehicle_quantity
        if model.vehicle_quantity < model.requested_quantity:
            placed += " (only %d of %d fitted on the road)" % (model.vehicle_quantity, model.requested_quantity)
        return "%s &nbsp; Average speed: %.1f cells/s (%.0f km/h) &nbsp; Occupancy: %.1f%%" % (
            placed, v, kmh, 100 * model.occupancy)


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
        parts.append(item("#000", "Obstacle"))
        parts.append(' &nbsp; <span style="border:2px solid #FF0000;padding:0 4px;">red outline</span> = stopped')
        parts.append("<br><small>1 cell = %.1f m long x %.1f m wide; %d sub-lanes; 1 step = 1 s</small>"
                     % (CELL_LENGTH_M, CELL_WIDTH_M, model.lanes))
        return "".join(parts)


# define the elements of the visualisation
road_element = RoadView(w=CANVAS_W, segments=4)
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

    "obstacle_type": UserSettableParameter("choice", "Obstacle type", value="none",
                                           choices=["none", "fixed", "crossing"]),
    # fixed obstacle
    "obstacle_lane": UserSettableParameter("slider", "Fixed: sub-lane", 0, 0, SUB_LANES - 1, 1),
    "obstacle_x": UserSettableParameter("slider", "Fixed: position (cell)", 1000, 0, ROAD_CELLS - 1, 10),
    "obstacle_length": UserSettableParameter("slider", "Fixed: length (cells)", 9, 1, 40, 1),
    # crossing obstacle
    "crossing_from": UserSettableParameter("choice", "Crossing: starts at", value="lane 0",
                                           choices=["lane 0", "last lane"]),
    "crossing_x": UserSettableParameter("slider", "Crossing: position (cell)", 1000, 0, ROAD_CELLS - 1, 10),
    "crossing_dwell": UserSettableParameter("slider", "Crossing: steps per sub-lane", 2, 1, 15, 1),
    "crossing_gap": UserSettableParameter("slider", "Crossing: steps between crossings", 15, 1, 100, 1),
}

# instantiate server
server = ModularServer(
    NaSchTraffic,
    [road_element, legend_element, agent_element, speed_chart, *spacetime_plots, fundamental_plot],
    "Heterogeneous Traffic Model (Mallikarjuna & Rao 2009)",
    model_params,
)
server.port = 8555

if __name__ == "__main__":
    server.launch()

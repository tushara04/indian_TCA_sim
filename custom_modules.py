from mesa.visualization.ModularVisualization import VisualizationElement

# Shared JS helper: draws the box, tick labels, axis labels and title.
HELPER = """
var PL=55, PR=15, PT=25, PB=45;
function drawAxes(ctx, W, H, xlabel, ylabel, title, xr, yr) {
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#000"; ctx.strokeStyle = "#000"; ctx.font = "12px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText(title, W / 2, 14);
  ctx.fillText(xlabel, PL + (W - PL - PR) / 2, H - 6);
  ctx.save(); ctx.translate(14, PT + (H - PT - PB) / 2); ctx.rotate(-Math.PI / 2);
  ctx.fillText(ylabel, 0, 0); ctx.restore();
  ctx.strokeRect(PL, PT, W - PL - PR, H - PT - PB);
  for (var i = 0; i <= 4; i++) {
    var f = i / 4;
    ctx.textAlign = "center";
    ctx.fillText((xr[0] + f * (xr[1] - xr[0])).toFixed(xr[2]), PL + f * (W - PL - PR), H - PB + 15);
    ctx.textAlign = "right";
    ctx.fillText((yr[0] + f * (yr[1] - yr[0])).toFixed(yr[2]), PL - 5, PT + (1 - f) * (H - PT - PB) + 4);
  }
}
function mount(c) {
  var el = document.getElementById("elements");
  if (el) { el.appendChild(c); }
  else {
    document.addEventListener("DOMContentLoaded", function() {
      document.getElementById("elements").appendChild(c);
    });
  }
}
"""

# 1. average speed vs time (replaces ChartModule)
LINE_JS = """
var LineModule = function(W, H) {
  var c = document.createElement("canvas"); c.width = W; c.height = H;
  c.style.border = "1px solid #ccc"; mount(c);
  var ctx = c.getContext("2d"), vals = [];
  var pw = W - PL - PR, ph = H - PT - PB;
  function draw() {
    var ymax = Math.max(1, Math.ceil(Math.max.apply(null, vals.concat([0]))));
    var xmax = Math.max(10, vals.length);
    drawAxes(ctx, W, H, "Time step", "Average speed (cells/step)",
             "Average speed vs time", [0, xmax, 0], [0, ymax, 1]);
    ctx.strokeStyle = "#1f77b4"; ctx.beginPath();
    vals.forEach(function(v, i) {
      var x = PL + i / xmax * pw, y = PT + (1 - v / ymax) * ph;
      if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
    });
    ctx.stroke();
  }
  this.render = function(d) { vals.push(d); draw(); };
  this.reset = function() { vals = []; draw(); };
  draw();
};
"""

# 2. space-time diagram (one per sub-lane; vehicles drawn as their full length)
SPACETIME_JS = """
var SpaceTimeModule = function(W, H, TITLE) {
  var c = document.createElement("canvas"); c.width = W; c.height = H;
  c.style.border = "1px solid #ccc"; mount(c);
  var ctx = c.getContext("2d"), rows = [], tick = 0, N = 2000, VMAX = 50, MAXR = 100;
  var pw = W - PL - PR, ph = H - PT - PB;
  function span(start, len, i, cw, rh) {          // draw [start, start+len) with wrap-around
    start = ((start % N) + N) % N;
    while (len > 0) {
      var run = Math.min(len, N - start);
      ctx.fillRect(PL + start * cw, PT + i * rh, Math.max(1, run * cw), Math.max(1, rh));
      len -= run; start = 0;
    }
  }
  function draw() {
    var t0 = tick - rows.length;
    drawAxes(ctx, W, H, "Position (cell, 0.5 m)", "Time step (s, downwards)",
             TITLE + " (colour = speed)", [0, N, 0], [t0 + MAXR, t0, 0]);
    var cw = pw / N, rh = ph / MAXR;
    rows.forEach(function(row, i) {
      ctx.fillStyle = "#000";
      row.obs.forEach(function(x) { span(x, 1, i, cw, rh); });
      row.veh.forEach(function(v) {             // v = [rear, length, speed]
        ctx.fillStyle = "hsl(" + (120 * v[2] / Math.max(1, VMAX)) + ",90%,42%)";
        span(v[0], v[1], i, cw, rh);
      });
    });
  }
  this.render = function(d) {
    N = d.width; VMAX = d.vmax; tick++;
    rows.push({veh: d.vehicles, obs: d.obstacles});
    if (rows.length > MAXR) rows.shift();
    draw();
  };
  this.reset = function() { rows = []; tick = 0; draw(); };
  draw();
};
"""

# 3. flow vs occupancy (builds up across resets)
FUNDAMENTAL_JS = """
var FundamentalModule = function(W, H) {
  var c = document.createElement("canvas"); c.width = W; c.height = H;
  c.style.border = "1px solid #ccc"; mount(c);
  var ctx = c.getContext("2d"), pts = [], last = null;
  var pw = W - PL - PR, ph = H - PT - PB;
  function dot(p, color) {
    ctx.fillStyle = color; ctx.beginPath();
    ctx.arc(PL + p.occupancy * pw, PT + (1 - p.flow / ymax) * ph, 4, 0, 6.283); ctx.fill();
  }
  var ymax = 1;
  function draw() {
    var m = Math.max.apply(null, pts.map(function(p) { return p.flow; })
                           .concat([last ? last.flow : 0, 0.1]));
    ymax = Math.ceil(m * 12) / 10;
    drawAxes(ctx, W, H, "Occupancy (fraction of road cells covered)", "Flow (cells/s per sub-lane)",
             "Flow vs occupancy (Mallikarjuna & Rao eqs. 2-3)",
             [0, 1, 2], [0, ymax, 2]);
    pts.forEach(function(p) { dot(p, "#1f77b4"); });
    if (last) dot(last, "#d62728");   // red = current run
  }
  this.render = function(d) { last = d; draw(); };
  this.reset = function() {
    if (last && last.t >= 50) pts.push(last);   // keep finished runs
    last = null; draw();
  };
  draw();
};
"""


class AvgSpeedPlot(VisualizationElement):
    package_includes = []
    local_includes = []

    def __init__(self, w=600, h=250):
        self.js_code = HELPER + LINE_JS + "elements.push(new LineModule(%d,%d));" % (w, h)

    def render(self, model):
        return model.average_speed


class SpaceTimePlot(VisualizationElement):
    package_includes = []
    local_includes = []

    def __init__(self, lane=0, w=600, h=300):
        self.lane = lane
        self.js_code = (HELPER + SPACETIME_JS +
            'elements.push(new SpaceTimeModule(%d,%d,"Space-time, sub-lane %d"));' % (w, h, lane))

    def render(self, model):
        return {
            "width": model.width,
            "vmax": model.max_vmax,
            "vehicles": [[int(a.rear), int(a.length), int(a.speed)]
                         for a in model.schedule.agents if self.lane in a.lanes],
            "obstacles": [int(o.pos[0]) + i for o in model.active_obstacles()
                          if o.pos[1] == self.lane for i in range(o.length)],
        }


class FundamentalPlot(VisualizationElement):
    package_includes = []
    local_includes = []

    def __init__(self, w=600, h=300):
        self.js_code = HELPER + FUNDAMENTAL_JS + "elements.push(new FundamentalModule(%d,%d));" % (w, h)

    def render(self, model):
        recent = model.flows[-50:]
        flow = sum(recent) / len(recent) if recent else 0
        return {"occupancy": model.occupancy, "flow": flow, "t": model.schedule.steps}


# 4. bird's-eye road view: the ring is cut into SEG strips stacked top to bottom
ROAD_JS = """
var RoadModule = function(W, SEG) {
  var LANE_PX = 10, GAP = 22, LEFT = 70;
  var c = document.createElement("canvas"); c.width = W; c.height = SEG * (5 * LANE_PX + GAP) + 10;
  c.style.border = "1px solid #ccc"; mount(c);
  var ctx = c.getContext("2d");
  this.render = function(d) {
    var N = d.width, L = d.lanes, segLen = Math.ceil(N / SEG);
    var stripH = L * LANE_PX, cw = (W - LEFT - 10) / segLen;
    c.height = SEG * (stripH + GAP) + 10;
    ctx.clearRect(0, 0, W, c.height);
    ctx.font = "11px sans-serif"; ctx.textAlign = "right";
    for (var s = 0; s < SEG; s++) {               // empty road strips
      var top = 10 + s * (stripH + GAP);
      ctx.fillStyle = "#eee"; ctx.fillRect(LEFT, top, segLen * cw, stripH);
      ctx.strokeStyle = "#fff";
      for (var l = 1; l < L; l++) {
        ctx.beginPath(); ctx.moveTo(LEFT, top + l * LANE_PX); ctx.lineTo(LEFT + segLen * cw, top + l * LANE_PX); ctx.stroke();
      }
      ctx.fillStyle = "#000";
      ctx.fillText((s * segLen * d.cell_m) + "-" + ((s + 1) * segLen * d.cell_m) + " m", LEFT - 6, top + stripH / 2 + 4);
    }
    function span(start, len, y, w, fill, stroke) {   // split at strip edges and wrap
      start = ((start % N) + N) % N;
      while (len > 0) {
        var s = Math.floor(start / segLen), off = start - s * segLen;
        var run = Math.min(len, segLen - off, N - start);
        var x = LEFT + off * cw, top = 10 + s * (stripH + GAP) + y * LANE_PX;
        ctx.fillStyle = fill; ctx.fillRect(x, top + 1, Math.max(1, run * cw), w * LANE_PX - 2);
        if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 1.5;
                      ctx.strokeRect(x, top + 1, Math.max(1, run * cw), w * LANE_PX - 2); ctx.lineWidth = 1; }
        len -= run; start = (start + run) % N;
      }
    }
    d.obstacles.forEach(function(o) { span(o[0], o[2], o[1], 1, "#000", null); });
    d.vehicles.forEach(function(v) {   // [rear, lane, length, width, colour, speed]
      span(v[0], v[2], v[1], v[3], v[4], v[5] === 0 ? "#FF0000" : null);
    });
  };
  this.reset = function() { ctx.clearRect(0, 0, W, c.height); };
};
"""

TYPE_COLORS = {"car": "#1f77b4", "bus": "#ff7f0e", "truck": "#8c564b",
               "auto": "#2ca02c", "tw": "#9467bd"}


class RoadView(VisualizationElement):
    package_includes = []
    local_includes = []

    def __init__(self, w=1000, segments=4):
        self.js_code = HELPER + ROAD_JS + "elements.push(new RoadModule(%d,%d));" % (w, segments)

    def render(self, model):
        from model import CELL_LENGTH_M
        return {
            "width": model.width,
            "lanes": model.lanes,
            "cell_m": CELL_LENGTH_M,
            "vehicles": [[int(a.rear), int(a.pos[1]), a.length, a.width,
                          TYPE_COLORS[a.vtype], int(a.speed)] for a in model.schedule.agents],
            "obstacles": [[int(o.pos[0]), int(o.pos[1]), o.length] for o in model.active_obstacles()],
        }

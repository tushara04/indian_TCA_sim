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
            "obstacles": [x + i for (x, y, length, kind) in model.active_obstacles()
                          if y == self.lane for i in range(length)],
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


# 4. bird's-eye road view. Whole road: the ring is cut into SEG strips stacked top to bottom.
#    Zoomed view: one strip showing SPAN cells round the place where things happen.
#    Sub-lane 0 is drawn at the top, so kerb 0 (the sub-lane 0 side) is the pavement above the road.
ROAD_JS = """
var RoadModule = function(W, SEG, LANE_PX, TITLE) {
  var GAP = 24, LEFT = 78, KERB = 12, TOP = 22;
  var OBS = {fixed: "#000000", crossing: "#00838F", red_light: "#D90429",
             accident: "#E67E22", crowd: "#E91E63"};
  var LAMP = {green: "#2BCB00", yellow: "#FFAB00", red: "#D90429"};
  var c = document.createElement("canvas"); c.width = W; c.height = 60;
  c.style.border = "1px solid #ccc"; mount(c);
  var ctx = c.getContext("2d");
  this.render = function(d) {
    c.style.display = d.hidden ? "none" : "block";
    if (d.hidden) return;
    var N = d.width, L = d.lanes, X0 = d.x0, SPAN = d.span, segLen = Math.ceil(SPAN / SEG);
    var stripH = L * LANE_PX, cw = (W - LEFT - 10) / segLen;
    var kerb = d.kerbs ? KERB : 0, pitch = stripH + 2 * kerb + GAP;
    c.height = TOP + SEG * pitch;
    ctx.clearRect(0, 0, W, c.height);
    ctx.font = "bold 12px sans-serif"; ctx.textAlign = "left"; ctx.fillStyle = "#000";
    ctx.fillText(TITLE + (SEG == 1 ? ": " + (X0 * d.cell_m) + "-" + ((X0 + SPAN) * d.cell_m) + " m" : ""), LEFT, 14);
    ctx.font = "11px sans-serif";
    function roadTop(s) { return TOP + s * pitch + kerb; }
    // pieces(start, len, f): calls f(strip, offset, run) for every part of [start, start+len) on screen
    function pieces(start, len, f) {
      var rel = (((start - X0) % N) + N) % N;
      [rel, rel - N].forEach(function(r) {
        var a = Math.max(r, 0), b = Math.min(r + len, SPAN);
        while (a < b) {
          var s = Math.floor(a / segLen), off = a - s * segLen, run = Math.min(b - a, segLen - off);
          f(s, off, run); a += run;
        }
      });
    }
    function span(start, len, y, w, fill, stroke) {
      pieces(start, len, function(s, off, run) {
        var x = LEFT + off * cw, top = roadTop(s) + y * LANE_PX;
        ctx.fillStyle = fill; ctx.fillRect(x, top + 1, Math.max(1.5, run * cw), w * LANE_PX - 2);
        if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 1.5;
                      ctx.strokeRect(x, top + 1, Math.max(1.5, run * cw), w * LANE_PX - 2); ctx.lineWidth = 1; }
      });
    }
    for (var s = 0; s < SEG; s++) {               // empty road strips
      var top = roadTop(s), len = Math.min(segLen, SPAN - s * segLen);
      ctx.fillStyle = "#eee"; ctx.fillRect(LEFT, top, len * cw, stripH);
      ctx.strokeStyle = "#fff";
      for (var l = 1; l < L; l++) {
        ctx.beginPath(); ctx.moveTo(LEFT, top + l * LANE_PX); ctx.lineTo(LEFT + len * cw, top + l * LANE_PX); ctx.stroke();
      }
      ctx.fillStyle = "#000"; ctx.textAlign = "right";
      var from = (X0 + s * segLen) * d.cell_m, to = (X0 + s * segLen + len) * d.cell_m;
      ctx.fillText(from + "-" + to + " m", LEFT - 6, top + stripH / 2 + 4);
    }
    if (d.kerbs) {                                  // pavement where pedestrians wait
      pieces(d.zone[0], d.zone[1], function(s, off, run) {
        ctx.fillStyle = "#EEE8D5";
        d.kerbs.forEach(function(k) {
          ctx.fillRect(LEFT + off * cw, k == 0 ? roadTop(s) - KERB : roadTop(s) + stripH, run * cw, KERB);
        });
      });
      d.waiting.forEach(function(p) {               // [x, kerb]
        pieces(p[0], 1, function(s, off) {
          var y = p[1] == 0 ? roadTop(s) - KERB / 2 : roadTop(s) + stripH + KERB / 2;
          ctx.fillStyle = "#1E88E5"; ctx.beginPath();
          ctx.arc(LEFT + (off + 0.5) * cw, y, Math.max(2, Math.min(4, cw)), 0, 6.283); ctx.fill();
        });
      });
    }
    d.obstacles.forEach(function(o) { span(o[0], o[2], o[1], 1, OBS[o[3]], null); });
    d.vehicles.forEach(function(v) {   // [rear, lane, length, width, colour, speed, wrecked]
      span(v[0], v[2], v[1], v[3], v[6] ? "#7B241C" : v[4], v[6] ? "#000" : (v[5] === 0 ? "#FF0000" : null));
    });
    if (d.light) {                                  // stop line + lamp
      pieces(d.light[0], 1, function(s, off) {
        var x = LEFT + (off + 0.5) * cw, top = roadTop(s);
        ctx.strokeStyle = LAMP[d.light[1]]; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(x, top - 4); ctx.lineTo(x, top + stripH + 4); ctx.stroke(); ctx.lineWidth = 1;
        ctx.fillStyle = LAMP[d.light[1]]; ctx.beginPath(); ctx.arc(x, top - 8, 5, 0, 6.283); ctx.fill();
        ctx.strokeStyle = "#333"; ctx.beginPath(); ctx.arc(x, top - 8, 5, 0, 6.283); ctx.stroke();
      });
    }
  };
  this.reset = function() { ctx.clearRect(0, 0, W, c.height); };
};
"""

TYPE_COLORS = {"car": "#1f77b4", "bus": "#ff7f0e", "truck": "#8c564b",
               "auto": "#2ca02c", "tw": "#9467bd"}


class RoadView(VisualizationElement):
    """The road seen from above.
    span=None: the whole ring, cut into `segments` strips.
    span=n:    a zoomed strip of n cells centred on where things happen (see focus())."""
    package_includes = []
    local_includes = []

    def __init__(self, w=1000, segments=4, lane_px=10, span=None, title="Whole road"):
        self.span = span
        self.js_code = HELPER + ROAD_JS + 'elements.push(new RoadModule(%d,%d,%d,"%s"));' % (
            w, segments, lane_px, title)

    @staticmethod
    def focus(model):
        """Cell the zoomed view is centred on: an active crash, else the pedestrians,
        else the traffic light, else the fixed obstacle. None = nothing to zoom in on."""
        if model.accidents and model.accidents[0].vehicles:
            return model.accidents[0].vehicles[0].pos[0]
        if "nervous_crossing" in model.active or "crossing" in model.active:
            return model.ped_zone_start + model.ped_zone_length // 2
        if "traffic_light" in model.active:
            return model.light_x
        if model.fixed:
            return model.fixed[0]
        return None

    def render(self, model):
        from model import CELL_LENGTH_M
        x0, span = 0, model.width
        if self.span is not None:
            centre = self.focus(model)
            if centre is None:
                return {"hidden": True}
            span = min(self.span, model.width)
            x0 = (centre - span // 2) % model.width
        peds = "nervous_crossing" in model.active or "crossing" in model.active
        return {
            "width": model.width,
            "lanes": model.lanes,
            "cell_m": CELL_LENGTH_M,
            "x0": int(x0),
            "span": int(span),
            "vehicles": [[int(a.rear), int(a.pos[1]), a.length, a.width,
                          TYPE_COLORS[a.vtype], int(a.speed), 1 if a.accident else 0]
                         for a in model.schedule.agents],
            "obstacles": [list(o) for o in model.active_obstacles()],
            "kerbs": ([0, 1] if "crossing" in model.active else model.kerbs) if peds else None,
            "zone": [int(model.ped_zone_start), int(model.ped_zone_length)],
            "waiting": [[int(p[0]), k] for k in (0, 1) for p in model.waiting[k]],
            "light": [int(model.light_x), model.light_state] if "traffic_light" in model.active else None,
        }


# 5. only show the sliders that belong to the obstacle type that is switched on
PARAM_FILTER_JS = """
(function() {
  var GROUPS = {
    fixed: ["obstacle_lane", "obstacle_x", "obstacle_length"],
    crossing: ["ped_zone_x", "ped_zone_length", "crossing_dwell", "crossing_from", "crossing_gap"],
    traffic_light: ["light_x", "red_start_step", "red_duration", "yellow_duration"],
    nervous_crossing: ["ped_zone_x", "ped_zone_length", "crossing_dwell", "nervous_from", "ped_arrival",
                       "gather_radius", "group_min", "ped_patience", "speed_rule", "gradual_impatience",
                       "crowd_boost", "ped_squeeze", "ped_shift"]
  };
  var ALL_KEYS = [].concat(GROUPS.fixed, GROUPS.crossing, GROUPS.traffic_light, GROUPS.nervous_crossing);
  GROUPS.all = ALL_KEYS;
  var currentMode = "none";

  function findRow(key) {
    var ctrl = (
      document.getElementById(key + "_id") ||
      document.getElementById(key) ||
      document.querySelector('[name="' + key + '"]')
    );
    if (!ctrl) return null;
    return (
      ctrl.closest(".input-group") ||
      ctrl.closest(".form-group") ||
      ctrl.parentElement
    );
  }

  function applyVisibility() {
    var active = GROUPS[currentMode] || [];
    ALL_KEYS.forEach(function(key) {
      var row = findRow(key);
      if (!row) return;
      var show = active.indexOf(key) !== -1;
      row.style.display = show ? "" : "none";
      var prev = row.previousElementSibling;
      if (prev && (prev.tagName === "P" || prev.tagName === "LABEL")) {
        prev.style.display = show ? "" : "none";
      }
    });
  }

  // Intercept Mesa's WebSocket submit_params messages directly
  var origSend = WebSocket.prototype.send;
  WebSocket.prototype.send = function(data) {
    try {
      var msg = JSON.parse(data);
      if (msg && msg.type === "submit_params" && msg.param === "obstacle_type") {
        currentMode = msg.value;
        applyVisibility();
      }
    } catch (e) {}
    return origSend.apply(this, arguments);
  };

  function init() {
    if (!findRow("obstacle_lane")) {
      setTimeout(init, 100);
      return;
    }
    applyVisibility();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
"""


class ParamFilter(VisualizationElement):
    package_includes = []
    local_includes = []

    def __init__(self):
        self.js_code = PARAM_FILTER_JS + "\nelements.push({render: function(){}, reset: function(){}});"

    def render(self, model):
        return None

# Traffic Cellular Automata Simulation in an Indian Context

A cellular-automaton simulation of mixed Indian road traffic, written in Python on the
[Mesa](https://mesa.readthedocs.io) agent-based modelling framework.

This is the **master simulation**: it combines the three lines of work in this repository.

| Came from | What it contributes |
|---|---|
| `heterogeneous-traffic` | The engine: five vehicle types of different sizes and performance on a road of 0.5 m x 1.4 m cells, with the driving and lateral-shift rules of Mallikarjuna & Rao (2009) |
| `main` | A traffic light, many independent crossing pedestrians, and a control panel that only shows the sliders of the chosen obstacle |
| `nervous-pedestrians-accidents` | Pedestrians who only cross as a crowd, and accidents that block the road and then clear |

`docs/model_explained.pdf` explains the whole model without any code: the road, the vehicles,
every rule, every parameter, and what each feature does to the traffic.

## The model in short

- **Road:** a 1 km ring, 7 m wide. One cell is 0.5 m long and 1.4 m wide, so the road is
  2000 cells long and 5 sub-lanes wide. One time step is one second.
- **Vehicles:** cars, buses, trucks, autos (three-wheelers) and two-wheelers. Each covers a block
  of cells and has its own top speed, acceleration, braking and random-slowdown probabilities
  (Table 2 of the paper).
- **Each step:** obstacles move, then every vehicle may shift one sub-lane sideways, then every
  vehicle updates its speed and all move forward at once.
- **Obstacles (optional, any combination):** a fixed obstacle, single crossing pedestrians,
  a traffic light, nervous pedestrian crowds.
- **Accidents (optional):** distracted drivers who fail to brake crash; the wreck and a zone
  round it block the road until the site clears.
- **Measured:** average speed, flow, occupancy, lateral shifts, crashes, pedestrians
  waiting / crossed / hit.

With every extra switched off, the model gives exactly the same results as the
`heterogeneous-traffic` branch for the same seed.

## Installation

You need Git and Python 3.8 or later. Mesa 1.x is required (Mesa 2 and later removed the
visualisation classes used here); `requirements.txt` pins it.

One-time setup:

```
git clone -b combined https://github.com/tushara04/indian_TCA_sim
cd indian_TCA_sim
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## How to run

Interactive dashboard:

```
python server.py
```

The dashboard opens in the browser at [http://127.0.0.1:8555/](http://127.0.0.1:8555/).

1. Choose the traffic mix, the number of vehicles and an obstacle type on the left.
2. Press **Reset**. Changes to any slider or menu only take effect after a Reset.
3. Press **Start** to run, or **Step** to advance one second at a time.

Press `Ctrl+C` in the terminal to stop the server.

On later days only the environment has to be activated again:

```
cd indian_TCA_sim
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python server.py
```

To see accidents, raise the driver distraction slider above 0 and press **Reset**: 0.03 to 0.1
for a demonstration, 0.001 to 0.005 if crashes should be occasional. A distracted driver hits
whatever is standing in the way, or runs into the back of a slower vehicle that is still moving,
so crashes happen on an open road as well as in queues.

From Python (no browser):

```python
from model import NaSchTraffic

m = NaSchTraffic(vehicle_quantity=150, obstacle_type="traffic_light", seed=1)
for _ in range(300):
    m.step()
print(m.average_speed, m.flow, m.occupancy)
```

`obstacle_type` is `"none"`, `"fixed"`, `"crossing"`, `"traffic_light"`, `"nervous_crossing"`,
several joined with `+` (for example `"fixed+traffic_light"`), or `"all"`.
Accidents are switched on with `distraction > 0` and work with every obstacle type.

## Files

* [model.py](model.py): the vehicles, pedestrians, accidents and the model itself (all the rules).
* [server.py](server.py): the browser dashboard and its sliders.
* [custom_modules.py](custom_modules.py): the dashboard's drawings (road view, close-up,
  average speed, space-time diagrams, flow against occupancy).
* [run.py](run.py): launches the dashboard with `mesa runserver`.
* [analysis.ipynb](analysis.ipynb): running the model and parameter sweeps in a notebook.
* [FEATURES.md](FEATURES.md): the obstacles, pedestrians and accidents in detail.
* [docs/model_explained.pdf](docs/model_explained.pdf): the full explanation of the model.
* [docs/figures](docs/figures): the figures used in that document.

## References

* Ch. Mallikarjuna and K. R. Rao, "Cellular automata model for heterogeneous traffic",
  Journal of Advanced Transportation, 43(3), 2009.
* K. Nagel and M. Schreckenberg, "A cellular automaton model for freeway traffic",
  Journal de Physique I, 2(12), 1992.
* M. Rickert, K. Nagel, M. Schreckenberg and A. Latour, "Two lane traffic simulations using
  cellular automata", Physica A, 231(4), 1996.
* B. S. Kerner, S. L. Klenov and D. E. Wolf, "Cellular automata approach to three-phase traffic
  theory", Journal of Physics A, 35(47), 2002 (the synchronization distance).
* J. J. Faria, S. Krause and J. Krause, "Collective behavior in road crossing pedestrians: the
  role of social information", Behavioral Ecology, 21(6), 2010 (safety in numbers).

The original single-lane model this project started from:
[ed-ij/nasch_traffic_model](https://github.com/ed-ij/nasch_traffic_model).

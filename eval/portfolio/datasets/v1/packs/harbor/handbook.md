# Harbor Robotics Studio

Fictional current course material for the benchmark.

## Development command

For the Harbor simulator, run python -m harbor_sim launch --port 8234 from the repository root.

## Configuration

The Harbor simulator reads HARBOR_MAP_DIR; without it, maps are loaded from ./sample-maps relative to the repository root.

## Import format

Harbor waypoints use UTF-8 CSV with columns waypoint_id, x_m and y_m; coordinates are meters in the robot's local frame.

## Health endpoint

The Harbor simulator exposes GET /ready; readiness returns HTTP 200 and a simulator_state value of idle.

## Required tests

Harbor submissions must pass controller and emergency-stop tests with python -m pytest tests/controller tests/stop; a successful video does not replace tests.

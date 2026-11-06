# Cedar Environmental Analytics

Fictional current course material for the benchmark.

## Development command

For the Cedar sample dashboard, run python -m cedar_dashboard start --port 8345 from the repository root.

## Configuration

The Cedar dashboard reads CEDAR_SENSOR_DIR; without it, the default is ./synthetic-sensors relative to the repository root.

## Import format

Cedar sensor data uses UTF-8 CSV with columns sensor_id, measured_at and value; measured_at is UTC and missing values are empty cells.

## Health endpoint

The Cedar dashboard exposes GET /status; readiness returns HTTP 200 with dataset_state loaded and no raw measurements.

## Required tests

Cedar submissions must run parser and missing-data tests using python -m pytest tests/parser tests/missing; screenshots alone do not establish correctness.

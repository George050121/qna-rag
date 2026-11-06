# Aurora Data Systems

Fictional current course material for the benchmark.

## Development command

For the Aurora sample service, run python -m aurora_demo serve --port 8123 from the repository root.

## Configuration

The Aurora sample service reads AURORA_DATA_DIR; if it is unset, it uses ./demo-data relative to the repository root.

## Import format

Aurora imports UTF-8 JSON Lines with required fields record_id, event_time and payload; event_time must be an RFC 3339 timestamp.

## Health endpoint

The Aurora sample service exposes GET /healthz; a ready response is HTTP 200 with status ready, and no database credentials appear in it.

## Required tests

Aurora submissions must pass unit and migration tests using python -m pytest tests/unit tests/migrations; screenshot-only evidence is insufficient.

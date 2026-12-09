# QueueLess contributor guide

- Keep the existing `backend-core`, `frontend-ui`, and `integration-advanced` branches and teammate files intact.
- Read `PROJECT_SPEC.md`, `API_SPEC.md`, and `PROJECT_STATUS.md` before changing shared interfaces.
- Use the Flask app factory in `queueless/__init__.py`. Put HTTP handlers in `routes.py`, SQLite access in `db.py`, and forecast and planning logic in `services/` as those features are built.
- Keep browser code under `queueless/templates/` and `queueless/static/`. Use the documented venue IDs and JSON fields.
- Coordinate API or schema changes with the affected teammates and update the specifications in the same change. Preserve existing databases when evolving the schema.
- Keep prediction and planning deterministic. QueueLess has no external LLM APIs.
- Run `python -m unittest discover -s tests -v` before opening a pull request.

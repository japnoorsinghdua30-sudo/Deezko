import sqlite3
from pathlib import Path

import click
from flask import current_app, g
from flask.cli import with_appcontext


def get_db(*, create=False):
    if "db" not in g:
        path = Path(current_app.config["DATABASE"]).resolve()
        mode = "rwc" if create else "rw"
        connection = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        g.db = connection
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@click.command("init-db")
@with_appcontext
def init_db_command():
    """Create the initial tables and add missing default venues."""
    Path(current_app.config["DATABASE"]).resolve().parent.mkdir(
        parents=True, exist_ok=True
    )
    connection = get_db(create=True)
    with current_app.open_resource("schema.sql", mode="r") as schema:
        connection.executescript(schema.read())
    with current_app.open_resource("advanced_schema.sql", mode="r") as schema:
        connection.executescript("BEGIN;\n" + schema.read() + "\nCOMMIT;")
    click.echo("QueueLess database initialized.")


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)

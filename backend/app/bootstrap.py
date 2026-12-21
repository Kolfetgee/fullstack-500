"""Initialise only a new database. Never auto-upgrade an existing save."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text

from app.core.database import get_engine

HEAD = "20261219_0002"


def bootstrap(folder: Path = Path("/backups")) -> None:
    engine = get_engine()
    url = engine.url
    with engine.connect() as c:
        c.execute(text("SET LOCAL lock_timeout='5s'"))
        c.execute(text("SELECT pg_advisory_xact_lock(5000002)"))
        if c.scalar(text("select to_regclass('alembic_meta.alembic_version') is not null")):
            if c.scalar(text("select version_num from alembic_meta.alembic_version")) == HEAD:
                return
            raise RuntimeError("Existing schema detected. Automatic migration refused.")
        if c.scalar(
            text(
                "select count(*) from pg_tables where schemaname not in ('pg_catalog','information_schema')"
            )
        ):
            raise RuntimeError("Existing database detected. Automatic migration refused.")
        folder.mkdir(parents=True, exist_ok=True)
        args = dict(
            os.environ,
            PGHOST=url.host or "",
            PGDATABASE=url.database or "",
            PGUSER=url.username or "",
            PGPORT=str(url.port or 5432),
        )
        if url.password:
            args["PGPASSWORD"] = url.password
        for revision in ("20261215_0001", HEAD):
            dump = folder / f"before-{revision}-{uuid4().hex}.dump"
            subprocess.run(
                ["pg_dump", "--no-password", "-Fc", "-f", str(dump)], check=True, env=args
            )
            subprocess.run(
                ["pg_restore", "--exit-on-error", "-f", os.devnull, str(dump)], check=True, env=args
            )
            checksum = hashlib.sha256(dump.read_bytes()).hexdigest()
            dump.with_suffix(".sha256").write_text(
                checksum + "  " + dump.name + "\n", encoding="ascii"
            )
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], check=True)
        subprocess.run([sys.executable, "-m", "alembic", "check"], check=True)


if __name__ == "__main__":
    bootstrap()

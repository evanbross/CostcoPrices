# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-sonnet-5-5 | 2026-12-22
"""One-time copy of every row from the SQLite database into an empty, migrated Postgres one.

Run from the backend directory, after `alembic upgrade head` has created the schema on the
Postgres target (DATABASE_BACKEND=postgres in .env):

    uv run python -m app.maintenance.sqlite_to_postgres --dry-run
    uv run python -m app.maintenance.sqlite_to_postgres

The whole copy is one transaction on the target, verified (row counts and the sum of every
numeric column) before it commits, so a failure leaves the target untouched.
"""
import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import Connection, DateTime, Numeric, Table, create_engine, func, insert, select, text
from sqlalchemy.engine import URL, Engine, make_url

import app.models.models  # noqa: F401 — registers every table on Base.metadata
from app.config import settings
from app.database.database import Base

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 1000


class MigrationError(Exception):
    """The copy cannot proceed safely, or verification failed. Nothing was committed."""


def _revision(conn: Connection) -> str | None:
    rows = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    return rows[0] if rows else None


def _row_count(conn: Connection, table: Table) -> int:
    return conn.execute(select(func.count()).select_from(table)).scalar_one()


def _with_utc(table: Table, row: dict[str, object]) -> dict[str, object]:
    """SQLite drops tzinfo from timestamps; the app always stored UTC, so restore it.

    Without this Postgres would interpret the naive value in the session's timezone.
    """
    converted = dict(row)
    for column in table.columns:
        value = converted.get(column.name)
        if isinstance(column.type, DateTime) and isinstance(value, datetime) and value.tzinfo is None:
            converted[column.name] = value.replace(tzinfo=UTC)
    return converted


def _reset_id_sequence(dst: Connection, table: Table) -> None:
    """Point the table's id counter past the copied rows so the next insert gets a fresh id."""
    max_id = dst.execute(select(func.max(table.c.id))).scalar_one()
    sequence = dst.execute(
        text("SELECT pg_get_serial_sequence(:tbl, 'id')"), {"tbl": table.name}
    ).scalar_one()
    if sequence is None:
        raise MigrationError(f"{table.name}.id has no sequence to reset")
    dst.execute(
        text("SELECT setval(:seq, :val, :called)"),
        {"seq": sequence, "val": max_id or 1, "called": max_id is not None},
    )


def _numeric_sum(conn: Connection, table: Table, column_name: str) -> Decimal:
    total = conn.execute(select(func.sum(table.c[column_name]))).scalar_one()
    return Decimal(str(total)) if total is not None else Decimal(0)


def _verify(src: Connection, dst: Connection, tables: Sequence[Table]) -> None:
    for table in tables:
        if (source_count := _row_count(src, table)) != (target_count := _row_count(dst, table)):
            raise MigrationError(f"{table.name}: {source_count} rows in SQLite, {target_count} copied")
        for column in table.columns:
            if isinstance(column.type, Numeric):
                source_sum = _numeric_sum(src, table, column.name)
                target_sum = _numeric_sum(dst, table, column.name)
                if source_sum != target_sum:
                    raise MigrationError(f"{table.name}.{column.name}: sum {source_sum} != {target_sum}")


def copy_database(source: Engine, target: Engine, *, dry_run: bool = False) -> dict[str, int]:
    """Copy all rows from `source` into `target`; return rows copied per table.

    Raises MigrationError, with the target unchanged, if the schemas are at different
    revisions, the target already holds data, or verification fails. With dry_run the copy
    and verification run in full and are then rolled back.
    """
    tables = Base.metadata.sorted_tables  # parents before children, so foreign keys hold
    counts: dict[str, int] = {}
    with source.connect() as src, target.connect() as dst:
        source_revision, target_revision = _revision(src), _revision(dst)
        if source_revision != target_revision:
            raise MigrationError(
                f"schema revisions differ (SQLite {source_revision}, Postgres {target_revision}); "
                "run `alembic upgrade head` against both first"
            )
        occupied = [table.name for table in tables if _row_count(dst, table)]
        if occupied:
            raise MigrationError(f"target is not empty: {', '.join(occupied)}")

        try:
            for table in tables:
                rows = [_with_utc(table, dict(row)) for row in src.execute(select(table)).mappings()]
                for start in range(0, len(rows), _CHUNK_SIZE):
                    dst.execute(insert(table), rows[start : start + _CHUNK_SIZE])
                counts[table.name] = len(rows)
                if rows:
                    _reset_id_sequence(dst, table)
            _verify(src, dst, tables)
        except Exception:
            dst.rollback()
            raise
        if dry_run:
            dst.rollback()
        else:
            dst.commit()
    return counts


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument(
        "--source",
        default=settings.sqlite_database_url,
        help="SQLite URL to read (default: SQLITE_DATABASE_URL from .env)",
    )
    parser.add_argument("--dry-run", action="store_true", help="copy and verify, then roll back")
    return parser


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s (%(filename)s:%(lineno)d): %(message)s",
    )
    args = _build_parser().parse_args()

    if settings.database_backend != "postgres":
        logger.error("Set DATABASE_BACKEND=postgres (and the POSTGRES_* values) in .env first")
        return 1
    source_url: URL = make_url(args.source)
    if source_url.get_backend_name() != "sqlite":
        logger.error("--source must be a SQLite URL")
        return 1
    # direct=True: bulk writes must bypass Neon's PgBouncer pooler.
    target_url = settings.sqlalchemy_url(direct=True)

    logger.info("Copying %s -> %s/%s%s", source_url.database, target_url.host, target_url.database,
                " (dry run)" if args.dry_run else "")
    source, target = create_engine(source_url), create_engine(target_url)
    try:
        counts = copy_database(source, target, dry_run=args.dry_run)
    except MigrationError as exc:
        logger.error("Nothing was written: %s", exc)
        return 1
    finally:
        source.dispose()
        target.dispose()

    for name, count in counts.items():
        logger.info("  %-22s %6d rows", name, count)
    logger.info("Verified row counts and numeric sums. %s", "Rolled back (dry run)." if args.dry_run else "Committed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

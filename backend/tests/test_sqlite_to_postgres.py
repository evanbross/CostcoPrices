# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-sonnet-5-5 | 2026-12-22
"""The SQLite -> Postgres copy, run against a real SQLite file and a real Postgres.

Needs TEST_POSTGRES_URL (a disposable database; its tables are dropped). Skipped without it.
"""
import os
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Connection, Engine, create_engine, func, insert, select, text

import app.maintenance.sqlite_to_postgres as migration
from app.database.database import Base
from app.models.models import Item, PriceHistory, Receipt, ShoppingList, ShoppingListItem

TEST_POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not TEST_POSTGRES_URL, reason="TEST_POSTGRES_URL not set")

REVISION = "d4e6f8a1b203"
SOURCE_CREATED = datetime(2026, 3, 4, 5, 6, 7)  # naive: exactly what SQLite hands back


def _stamp_revision(engine: Engine, revision: str) -> None:
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        conn.execute(text("INSERT INTO alembic_version VALUES (:rev)"), {"rev": revision})


def _insert_rows(conn: Connection, model: type[Base], rows: list[dict[str, object]]) -> None:
    # One statement per row: a bulk insert requires every row to carry the same keys.
    for row in rows:
        conn.execute(insert(model).values(**row))


def _seed(engine: Engine) -> None:
    with engine.begin() as conn:
        _insert_rows(conn, Item, [
            {"id": 3, "item_code": "111", "description": "BUTTER", "is_by_weight": False,
             "manual_price": Decimal("9.99"), "created_at": SOURCE_CREATED, "updated_at": SOURCE_CREATED},
            {"id": 7, "item_code": "222", "description": "CHICKEN", "is_by_weight": True,
             "created_at": SOURCE_CREATED, "updated_at": SOURCE_CREATED},
        ])
        _insert_rows(conn, Receipt, [
            {"id": 5, "barcode": "B1", "shopping_date": date(2026, 3, 1), "created_at": SOURCE_CREATED},
        ])
        _insert_rows(conn, PriceHistory, [
            {"id": 11, "item_id": 3, "receipt_id": 5, "price": Decimal("12.49"), "is_coupon": False,
             "created_at": SOURCE_CREATED},
            {"id": 12, "item_id": 7, "receipt_id": 5, "price": Decimal("-2.00"), "price_per_lb": Decimal("1.2345"),
             "is_coupon": True, "coupon_for_item_id": 3, "created_at": SOURCE_CREATED},
        ])
        _insert_rows(conn, ShoppingList, [
            {"id": 2, "name": "Weekly", "created_at": SOURCE_CREATED, "updated_at": SOURCE_CREATED},
        ])
        _insert_rows(conn, ShoppingListItem, [
            {"id": 4, "list_id": 2, "item_id": 3, "quantity": Decimal("2.500"), "created_at": SOURCE_CREATED},
        ])


@pytest.fixture
def sqlite_engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_engine(f"sqlite:///{tmp_path / 'source.db'}")
    Base.metadata.create_all(engine)
    _stamp_revision(engine, REVISION)
    _seed(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def postgres_engine() -> Iterator[Engine]:
    assert TEST_POSTGRES_URL
    engine = create_engine(TEST_POSTGRES_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    _stamp_revision(engine, REVISION)
    yield engine
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    engine.dispose()


def _count(engine: Engine, model: type[Base]) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(model)).scalar_one()


def test_copies_every_row_and_preserves_values(sqlite_engine: Engine, postgres_engine: Engine) -> None:
    counts = migration.copy_database(sqlite_engine, postgres_engine)

    assert counts == {"items": 2, "receipts": 1, "price_history": 2, "shopping_lists": 1, "shopping_list_items": 1}
    with postgres_engine.connect() as conn:
        coupon = conn.execute(select(PriceHistory).where(PriceHistory.id == 12)).one()
        assert coupon.price == Decimal("-2.00")
        assert coupon.price_per_lb == Decimal("1.2345")
        assert coupon.coupon_for_item_id == 3
        item = conn.execute(select(Item).where(Item.id == 3)).one()
        assert item.manual_price == Decimal("9.99")
        # The naive SQLite timestamp must come back as the same instant in UTC, not shifted
        # by whatever timezone the Postgres session happens to use.
        assert item.created_at == SOURCE_CREATED.replace(tzinfo=UTC)
        assert conn.execute(select(ShoppingListItem.quantity)).scalar_one() == Decimal("2.500")


def test_new_rows_get_ids_after_the_copied_ones(sqlite_engine: Engine, postgres_engine: Engine) -> None:
    migration.copy_database(sqlite_engine, postgres_engine)

    # Without resetting each table's id counter the next insert would be id 1 and, for the
    # items table, collide with nothing yet but with a copied row soon after (ids 3 and 7 exist).
    with postgres_engine.begin() as conn:
        new_id = conn.execute(
            insert(Item).values(item_code="333", description="NEW").returning(Item.id)
        ).scalar_one()
    assert new_id == 8


def test_refuses_a_target_that_already_has_data(sqlite_engine: Engine, postgres_engine: Engine) -> None:
    with postgres_engine.begin() as conn:
        conn.execute(insert(Receipt).values(shopping_date=date(2026, 1, 1)))

    with pytest.raises(migration.MigrationError, match="target is not empty: receipts"):
        migration.copy_database(sqlite_engine, postgres_engine)

    assert _count(postgres_engine, Item) == 0


def test_refuses_mismatched_schema_revisions(sqlite_engine: Engine, postgres_engine: Engine) -> None:
    _stamp_revision(postgres_engine, "old_revision")

    with pytest.raises(migration.MigrationError, match="schema revisions differ"):
        migration.copy_database(sqlite_engine, postgres_engine)

    assert _count(postgres_engine, Item) == 0


def test_dry_run_verifies_then_rolls_back(sqlite_engine: Engine, postgres_engine: Engine) -> None:
    counts = migration.copy_database(sqlite_engine, postgres_engine, dry_run=True)

    assert counts["items"] == 2
    assert _count(postgres_engine, Item) == 0


def test_failed_verification_leaves_the_target_untouched(
    sqlite_engine: Engine, postgres_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_args: object) -> None:
        raise migration.MigrationError("simulated mismatch")

    monkeypatch.setattr(migration, "_verify", fail)

    with pytest.raises(migration.MigrationError, match="simulated mismatch"):
        migration.copy_database(sqlite_engine, postgres_engine)

    assert _count(postgres_engine, Item) == 0
    assert _count(postgres_engine, PriceHistory) == 0

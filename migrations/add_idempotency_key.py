"""Idempotent migration: add idempotency columns and unique constraint to
the orders table. Safe to run multiple times. Only affects the database
pointed at by DATABASE_URL (development or test) -- never drops data.

Usage:
    python migrations/add_idempotency_key.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text
from database import engine


def column_exists(conn, table: str, column: str) -> bool:
    row = conn.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c"
        ),
        {"t": table, "c": column},
    ).fetchone()
    return row is not None


def constraint_exists(conn, name: str) -> bool:
    row = conn.execute(
        text(
            "SELECT 1 FROM pg_constraint WHERE conname = :n"
        ),
        {"n": name},
    ).fetchone()
    return row is not None


def main() -> None:
    with engine.begin() as conn:
        if not column_exists(conn, "orders", "idempotency_key"):
            conn.execute(text("ALTER TABLE orders ADD COLUMN idempotency_key VARCHAR"))
            print("Added column orders.idempotency_key")
        else:
            print("Column orders.idempotency_key already exists")

        if not column_exists(conn, "orders", "request_hash"):
            conn.execute(text("ALTER TABLE orders ADD COLUMN request_hash VARCHAR"))
            print("Added column orders.request_hash")
        else:
            print("Column orders.request_hash already exists")

        if not constraint_exists(conn, "uq_orders_user_idempotency_key"):
            conn.execute(
                text(
                    "ALTER TABLE orders "
                    "ADD CONSTRAINT uq_orders_user_idempotency_key "
                    "UNIQUE (user_id, idempotency_key)"
                )
            )
            print("Added constraint uq_orders_user_idempotency_key")
        else:
            print("Constraint uq_orders_user_idempotency_key already exists")

    print("Migration complete.")


if __name__ == "__main__":
    main()

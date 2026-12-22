"""Additive migration: stock reservations + payment/fulfilment status split.

Safe to run multiple times. Only adds columns/tables/constraints and relabels
legacy 'Pending' orders to 'Payment Pending'. Never drops tables or deletes
rows. Existing order stock is left untouched (historical deductions are not
reversed; legacy orders have no reservations).

Usage:
    python migrations/add_stock_reservations.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

import models  # noqa: F401  (register tables on metadata)
from models import StockReservation
from database import base, engine


def column_exists(conn, table: str, column: str) -> bool:
    return conn.execute(
        text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c"
        ),
        {"t": table, "c": column},
    ).fetchone() is not None


def table_exists(conn, table: str) -> bool:
    return conn.execute(
        text("SELECT 1 FROM information_schema.tables WHERE table_name = :t"),
        {"t": table},
    ).fetchone() is not None


def main() -> None:
    with engine.begin() as conn:
        # New columns on orders (additive, nullable or defaulted).
        if not column_exists(conn, "orders", "payment_status"):
            conn.execute(
                text(
                    "ALTER TABLE orders ADD COLUMN payment_status VARCHAR "
                    "DEFAULT 'Pending' NOT NULL"
                )
            )
            print("Added column orders.payment_status")
        else:
            print("Column orders.payment_status already exists")

        if not column_exists(conn, "orders", "payment_id"):
            conn.execute(text("ALTER TABLE orders ADD COLUMN payment_id VARCHAR"))
            print("Added column orders.payment_id")
        else:
            print("Column orders.payment_id already exists")

        if not column_exists(conn, "orders", "created_at"):
            conn.execute(
                text(
                    "ALTER TABLE orders ADD COLUMN created_at TIMESTAMP WITH TIME ZONE "
                    "DEFAULT now() NOT NULL"
                )
            )
            print("Added column orders.created_at")
        else:
            print("Column orders.created_at already exists")

        if not column_exists(conn, "orders", "updated_at"):
            conn.execute(
                text(
                    "ALTER TABLE orders ADD COLUMN updated_at TIMESTAMP WITH TIME ZONE "
                    "DEFAULT now() NOT NULL"
                )
            )
            print("Added column orders.updated_at")
        else:
            print("Column orders.updated_at already exists")

        # Relabel legacy fulfilment status 'Pending' -> 'Payment Pending'.
        # Other existing statuses (Shipped/Delivered/Cancelled/...) are valid
        # new fulfilment statuses and are left as-is.
        conn.execute(
            text("UPDATE orders SET status = 'Payment Pending' WHERE status = 'Pending'")
        )
        print("Relabeled legacy 'Pending' orders to 'Payment Pending'")

        # Create the stock_reservations table if missing (additive).
        if not table_exists(conn, "stock_reservations"):
            base.metadata.create_all(
                bind=conn,
                tables=[StockReservation.__table__],
            )
            print("Created table stock_reservations")
        else:
            print("Table stock_reservations already exists")

    print("Migration complete.")


if __name__ == "__main__":
    main()

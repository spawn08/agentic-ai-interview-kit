from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, text


def create_sample_db() -> None:
    """Create a new local fixture; never drop tables on a configured database."""
    Path("sample_data.db").touch(exist_ok=False)
    db_url = "sqlite:///./sample_data.db"
    engine = create_engine(db_url)
    with engine.connect() as conn:
        conn.execute(
            text("""
            CREATE TABLE customers (
                customer_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                region TEXT NOT NULL,
                signup_date TEXT NOT NULL
            )
        """)
        )

        conn.execute(
            text("""
            CREATE TABLE products (
                product_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                unit_price REAL NOT NULL
            )
        """)
        )

        conn.execute(
            text("""
            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                order_date TEXT NOT NULL,
                status TEXT NOT NULL,
                FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
                FOREIGN KEY (product_id) REFERENCES products(product_id)
            )
        """)
        )

        # Insert customers
        regions = ["North", "South", "East", "West"]
        first_names = [
            "Alice",
            "Bob",
            "Carol",
            "David",
            "Eve",
            "Frank",
            "Grace",
            "Hank",
            "Iris",
            "Jack",
            "Karen",
            "Leo",
            "Mona",
            "Nate",
            "Olivia",
            "Paul",
            "Quinn",
            "Rosa",
            "Sam",
            "Tina",
        ]
        last_names = [
            "Smith",
            "Johnson",
            "Williams",
            "Brown",
            "Jones",
            "Garcia",
            "Miller",
            "Davis",
            "Rodriguez",
            "Martinez",
        ]

        random.seed(42)
        customers: list[dict] = []
        for i in range(1, 51):
            first = random.choice(first_names)
            last = random.choice(last_names)
            name = f"{first} {last}"
            email = f"{first.lower()}.{last.lower()}{i}@example.com"
            region = random.choice(regions)
            days_ago = random.randint(30, 365)
            signup = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%d")
            customers.append(
                {
                    "customer_id": i,
                    "name": name,
                    "email": email,
                    "region": region,
                    "signup_date": signup,
                }
            )

        for c in customers:
            conn.execute(
                text(
                    "INSERT INTO customers VALUES (:customer_id, :name, :email, :region, :signup_date)"
                ),
                c,
            )

        # Insert products
        products = [
            (1, "Wireless Headphones", "Electronics", 79.99),
            (2, "USB-C Hub", "Electronics", 34.99),
            (3, "Mechanical Keyboard", "Electronics", 129.99),
            (4, "Laptop Stand", "Accessories", 49.99),
            (5, "Webcam HD", "Electronics", 59.99),
            (6, "Desk Mat XL", "Accessories", 24.99),
            (7, "Monitor Light Bar", "Accessories", 44.99),
            (8, "Portable SSD 1TB", "Storage", 89.99),
            (9, "Wireless Mouse", "Electronics", 39.99),
            (10, "Noise Cancelling Earbuds", "Electronics", 149.99),
            (11, "Phone Stand", "Accessories", 14.99),
            (12, "Cable Management Kit", "Accessories", 19.99),
        ]
        for p in products:
            conn.execute(
                text("INSERT INTO products VALUES (:id, :name, :cat, :price)"),
                {"id": p[0], "name": p[1], "cat": p[2], "price": p[3]},
            )

        # Insert orders
        statuses = ["completed", "completed", "completed", "shipped", "pending", "cancelled"]
        base_date = datetime.now(timezone.utc) - timedelta(days=180)

        for i in range(1, 1001):
            customer_id = random.randint(1, 50)
            product_id = random.randint(1, 12)
            quantity = random.choices([1, 2, 3, 4, 5], weights=[50, 25, 15, 7, 3])[0]
            days_offset = random.randint(0, 180)
            order_date = (base_date + timedelta(days=days_offset)).strftime("%Y-%m-%d")
            status = random.choice(statuses)
            conn.execute(
                text("INSERT INTO orders VALUES (:oid, :cid, :pid, :qty, :odate, :status)"),
                {
                    "oid": i,
                    "cid": customer_id,
                    "pid": product_id,
                    "qty": quantity,
                    "odate": order_date,
                    "status": status,
                },
            )

        conn.commit()

    print(f"Sample database created: {db_url}")
    print("  - 50 customers across 4 regions")
    print("  - 12 products in 3 categories")
    print("  - 1,000 orders spanning 6 months")

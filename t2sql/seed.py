"""Builds the demo database for "Trailhead Outfitters", a fictional European outdoor-gear seller.

    python -m t2sql.seed data/company.db [--end 2026-11-30]

The data is deterministic (fixed random seed and a fixed end date), so the gold answers in
eval/questions.jsonl stay valid. TABLES is the single source of truth for the schema: it
generates the DDL and the schema description the LLM reads (including business rules such as
how revenue is defined).
"""

import datetime as dt
import math
import random
import sqlite3
from pathlib import Path

SEED = 7
START = dt.date(2024, 1, 1)
END = dt.date(2026, 11, 30)  # fixed so that evaluation results are reproducible
COMPANY = "Trailhead Outfitters"

# name -> (description, [(column, sqlite type, constraint, description)])
TABLES = {
    "employees": (
        "Sales organisation. Account Managers own customers and report to a Regional Sales Manager.",
        [
            ("employee_id", "INTEGER", "PRIMARY KEY", ""),
            ("full_name", "TEXT", "NOT NULL", ""),
            (
                "title",
                "TEXT",
                "NOT NULL",
                "'Head of Sales' | 'Regional Sales Manager' | 'Account Manager'",
            ),
            ("region", "TEXT", "NOT NULL", ""),
            ("country", "TEXT", "NOT NULL", ""),
            ("hire_date", "TEXT", "NOT NULL", "'YYYY-MM-DD'"),
            (
                "manager_id",
                "INTEGER",
                "REFERENCES employees(employee_id)",
                "NULL for Head of Sales",
            ),
        ],
    ),
    "customers": (
        "B2B customers (shops and resellers).",
        [
            ("customer_id", "INTEGER", "PRIMARY KEY", ""),
            ("company_name", "TEXT", "NOT NULL UNIQUE", ""),
            ("segment", "TEXT", "NOT NULL", "'Retail' | 'Wholesale' | 'Online'"),
            ("country", "TEXT", "NOT NULL", ""),
            ("city", "TEXT", "NOT NULL", ""),
            (
                "region",
                "TEXT",
                "NOT NULL",
                "'Central Europe' | 'Western Europe' | 'Nordics' | 'Southern Europe'",
            ),
            ("signup_date", "TEXT", "NOT NULL", "'YYYY-MM-DD'"),
            ("account_manager_id", "INTEGER", "NOT NULL REFERENCES employees(employee_id)", ""),
        ],
    ),
    "products": (
        "Product catalogue, prices in EUR.",
        [
            ("product_id", "INTEGER", "PRIMARY KEY", ""),
            ("name", "TEXT", "NOT NULL UNIQUE", ""),
            (
                "category",
                "TEXT",
                "NOT NULL",
                "'Tents' | 'Sleeping Bags' | 'Backpacks' | 'Footwear' | 'Apparel' | 'Climbing' | 'Cooking' | 'Electronics' | 'Winter Sports'",
            ),
            ("list_price", "REAL", "NOT NULL", "current price per unit"),
            ("unit_cost", "REAL", "NOT NULL", "cost per unit"),
            ("launched_on", "TEXT", "NOT NULL", "'YYYY-MM-DD'"),
            ("discontinued_on", "TEXT", "", "NULL = still sold"),
        ],
    ),
    "orders": (
        "One row per order.",
        [
            ("order_id", "INTEGER", "PRIMARY KEY", ""),
            ("customer_id", "INTEGER", "NOT NULL REFERENCES customers(customer_id)", ""),
            ("order_date", "TEXT", "NOT NULL", "'YYYY-MM-DD'"),
            (
                "status",
                "TEXT",
                "NOT NULL",
                "'processing' | 'shipped' | 'delivered' | 'cancelled' | 'returned'; revenue excludes cancelled and returned",
            ),
            ("channel", "TEXT", "NOT NULL", "'web' | 'sales_rep' | 'marketplace'"),
            (
                "shipped_date",
                "TEXT",
                "",
                "NULL if not shipped; days to ship = julianday(shipped_date) - julianday(order_date)",
            ),
        ],
    ),
    "order_items": (
        "Order lines. Line revenue = quantity * unit_price * (1 - discount).",
        [
            ("order_id", "INTEGER", "NOT NULL REFERENCES orders(order_id)", ""),
            ("line_no", "INTEGER", "NOT NULL", ""),
            ("product_id", "INTEGER", "NOT NULL REFERENCES products(product_id)", ""),
            ("quantity", "INTEGER", "NOT NULL", ""),
            ("unit_price", "REAL", "NOT NULL", "selling price per unit before discount"),
            ("discount", "REAL", "NOT NULL", "fraction, 0.15 = 15% off"),
        ],
    ),
    "support_tickets": (
        "Customer support tickets.",
        [
            ("ticket_id", "INTEGER", "PRIMARY KEY", ""),
            ("customer_id", "INTEGER", "NOT NULL REFERENCES customers(customer_id)", ""),
            ("order_id", "INTEGER", "REFERENCES orders(order_id)", ""),
            ("opened_at", "TEXT", "NOT NULL", "'YYYY-MM-DD HH:MM:SS'"),
            (
                "resolved_at",
                "TEXT",
                "",
                "NULL = still open; hours to resolve = (julianday(resolved_at) - julianday(opened_at)) * 24",
            ),
            (
                "category",
                "TEXT",
                "NOT NULL",
                "'Delivery delay' | 'Product defect' | 'Wrong size/fit' | 'Billing' | 'Return request' | 'Other'",
            ),
            ("priority", "TEXT", "NOT NULL", "'low' | 'medium' | 'high' | 'urgent'"),
            ("csat_score", "INTEGER", "", "satisfaction 1-5, NULL if not rated"),
        ],
    ),
}

VIEW_NAME = "sales_lines"
VIEW_DOC = (
    "PREFERRED for revenue, margin, product, category, customer, region and account manager questions. "
    "One row per sold order line; cancelled and returned orders are already excluded. Money in EUR."
)
VIEW_SQL = """
CREATE VIEW sales_lines AS
SELECT o.order_id, o.order_date, o.channel,
       c.customer_id, c.company_name AS customer_name, c.segment, c.country, c.region,
       e.employee_id AS account_manager_id, e.full_name AS account_manager,
       p.product_id, p.name AS product_name, p.category,
       oi.quantity, oi.unit_price, oi.discount,
       round(oi.quantity * oi.unit_price * (1 - oi.discount), 2) AS revenue,
       round(oi.quantity * p.unit_cost, 2) AS cost,
       round(oi.quantity * oi.unit_price * (1 - oi.discount) - oi.quantity * p.unit_cost, 2) AS gross_margin
FROM order_items oi
JOIN orders o ON o.order_id = oi.order_id
JOIN customers c ON c.customer_id = o.customer_id
JOIN employees e ON e.employee_id = c.account_manager_id
JOIN products p ON p.product_id = oi.product_id
WHERE o.status NOT IN ('cancelled', 'returned')
"""

# country -> (region, cities, demand weight)
COUNTRIES = {
    "Poland": ("Central Europe", ["Warsaw", "Krakow", "Gdansk", "Wroclaw", "Poznan"], 1.3),
    "Czechia": ("Central Europe", ["Prague", "Brno"], 0.5),
    "Austria": ("Central Europe", ["Vienna", "Innsbruck", "Salzburg"], 0.6),
    "Switzerland": ("Central Europe", ["Zurich", "Bern", "Lausanne"], 0.7),
    "Germany": ("Western Europe", ["Berlin", "Munich", "Hamburg", "Cologne"], 1.6),
    "France": ("Western Europe", ["Paris", "Lyon", "Grenoble"], 1.0),
    "Netherlands": ("Western Europe", ["Amsterdam", "Rotterdam", "Utrecht"], 0.7),
    "Sweden": ("Nordics", ["Stockholm", "Gothenburg", "Malmo"], 0.6),
    "Norway": ("Nordics", ["Oslo", "Bergen", "Tromso"], 0.5),
    "Italy": ("Southern Europe", ["Milan", "Turin", "Bologna"], 0.8),
    "Spain": ("Southern Europe", ["Madrid", "Barcelona", "Valencia"], 0.8),
}
REGION_HQ = {
    "Central Europe": "Poland",
    "Western Europe": "Germany",
    "Nordics": "Sweden",
    "Southern Europe": "Spain",
}

# (category, name, list price EUR)
CATALOG = [
    ("Tents", "Summit 2P Tent", 349),
    ("Tents", "Basecamp 4P Tent", 529),
    ("Tents", "Ultralight Solo Tent", 289),
    ("Tents", "Family Dome 6P", 699),
    ("Sleeping Bags", "Arctic -20 Down Bag", 459),
    ("Sleeping Bags", "Trail 0C Synthetic Bag", 129),
    ("Sleeping Bags", "Kids Explorer Bag", 69),
    ("Backpacks", "Ridge 45L Pack", 189),
    ("Backpacks", "Daytrip 22L Pack", 89),
    ("Backpacks", "Expedition 70L Pack", 289),
    ("Backpacks", "City Commuter 18L", 79),
    ("Footwear", "Granite Hiking Boot", 219),
    ("Footwear", "Trail Runner X", 149),
    ("Footwear", "Approach Shoe", 169),
    ("Footwear", "Winter Insulated Boot", 249),
    ("Apparel", "Storm Shell Jacket", 299),
    ("Apparel", "Fleece Midlayer", 99),
    ("Apparel", "Merino Base Layer", 79),
    ("Apparel", "Softshell Pants", 119),
    ("Apparel", "Down Puffer Jacket", 259),
    ("Apparel", "Rain Poncho", 39),
    ("Climbing", "Dynamic Rope 60m", 179),
    ("Climbing", "Harness Pro", 89),
    ("Climbing", "Carabiner Set (6)", 59),
    ("Climbing", "Helmet Vertex", 79),
    ("Climbing", "Chalk Bag", 19),
    ("Cooking", "Titanium Stove", 69),
    ("Cooking", "Cook Set 2P", 49),
    ("Cooking", "Water Filter", 45),
    ("Cooking", "Insulated Bottle 1L", 29),
    ("Electronics", "GPS Watch Trek", 349),
    ("Electronics", "Headlamp 400lm", 39),
    ("Electronics", "Solar Charger 21W", 89),
    ("Electronics", "Satellite Messenger", 299),
    ("Winter Sports", "Touring Ski Set", 899),
    ("Winter Sports", "Avalanche Beacon", 329),
    ("Winter Sports", "Snowshoes", 179),
    ("Winter Sports", "Ski Goggles", 119),
]
SUMMER = [0.5, 0.5, 0.7, 0.9, 1.3, 1.6, 1.7, 1.5, 1.0, 0.7, 0.5, 0.8]
WINTER = [1.6, 1.4, 1.0, 0.5, 0.2, 0.1, 0.1, 0.1, 0.3, 0.8, 1.5, 1.9]
FASHION = [1.1, 0.9, 0.9, 1.0, 1.0, 0.9, 0.9, 0.9, 1.1, 1.3, 1.4, 1.6]
GIFTS = [0.9, 0.8, 0.9, 0.9, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.3, 1.8]
FLAT = [1.0] * 12
CATEGORY_SEASON = {
    "Tents": SUMMER,
    "Cooking": SUMMER,
    "Backpacks": SUMMER,
    "Sleeping Bags": SUMMER,
    "Winter Sports": WINTER,
    "Apparel": FASHION,
    "Electronics": GIFTS,
    "Footwear": FLAT,
    "Climbing": SUMMER,
}
ORDER_SEASON = [0.9, 0.85, 0.9, 0.95, 1.05, 1.1, 1.15, 1.05, 0.95, 0.95, 1.1, 1.35]

FIRST = [
    "Anna",
    "Jakub",
    "Lena",
    "Maximilian",
    "Sofia",
    "Lucas",
    "Emma",
    "Mateo",
    "Ingrid",
    "Tomas",
    "Chloe",
    "Piotr",
    "Elena",
    "Henrik",
    "Marta",
    "Luca",
    "Clara",
    "Jan",
    "Nora",
    "Felix",
]
LAST = [
    "Nowak",
    "Schmidt",
    "Dubois",
    "Rossi",
    "Garcia",
    "Jansen",
    "Lindqvist",
    "Novak",
    "Berg",
    "Huber",
    "Moreau",
    "Bianchi",
    "Fischer",
    "Dvorak",
    "Hansen",
    "Lopez",
    "Wagner",
    "Visser",
    "Kowalski",
    "Martin",
]
NAME_A = [
    "Alpine",
    "Baltic",
    "Summit",
    "Granite",
    "Fjord",
    "Pine",
    "Glacier",
    "Ridge",
    "Canyon",
    "Aurora",
    "Highland",
    "Riverside",
    "Evergreen",
    "Northern",
    "Cobalt",
    "Wild",
    "Basecamp",
    "Meadow",
    "Storm",
    "Lakeside",
]
NAME_B = [
    "Outfitters",
    "Sports",
    "Trading",
    "Adventures",
    "Supply",
    "Gear",
    "Outdoor",
    "Expeditions",
    "Mountain Shop",
    "Trail Co.",
]


# Views added for prompt v3: the business rules that the v2 prompt states in words (count orders
# from orders with every status, durations with julianday) built into the schema instead. They are
# in every database, but only the v3 prompt shows them, so the v1 and v2 prompts are unchanged.
# name -> (description, SQL, {column: description})
V3_VIEWS = {
    "order_overview": (
        "One row per ORDER, EVERY status (cancelled and returned included). Use it to count orders, "
        "statuses, channels and shipping times.",
        """
CREATE VIEW order_overview AS
SELECT o.order_id, o.order_date, o.status, o.channel, o.customer_id,
       c.company_name AS customer_name, c.segment, c.country, c.region,
       o.status NOT IN ('cancelled', 'returned') AS is_sold,
       o.shipped_date,
       julianday(o.shipped_date) - julianday(o.order_date) AS days_to_ship,
       (SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = o.order_id) AS n_lines,
       (SELECT round(SUM(oi.quantity * oi.unit_price * (1 - oi.discount)), 2)
          FROM order_items oi WHERE oi.order_id = o.order_id) AS order_value
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
""",
        {
            "is_sold": "1 unless cancelled or returned",
            "days_to_ship": "NULL if not shipped",
            "order_value": "EUR after discount, whatever the status; revenue = order_value of sold orders",
        },
    ),
    "ticket_overview": (
        "One row per support ticket, with the customer and the resolution time.",
        """
CREATE VIEW ticket_overview AS
SELECT t.ticket_id, t.opened_at, t.resolved_at, t.category, t.priority, t.csat_score,
       t.order_id, t.customer_id, c.company_name AS customer_name, c.segment, c.country, c.region,
       t.resolved_at IS NOT NULL AS is_resolved,
       (julianday(t.resolved_at) - julianday(t.opened_at)) * 24 AS hours_to_resolve
FROM support_tickets t
JOIN customers c ON c.customer_id = t.customer_id
""",
        {
            "hours_to_resolve": "NULL while the ticket is open",
            "csat_score": "satisfaction 1-5, NULL if not rated",
        },
    ),
}


def docs() -> dict[str, tuple[str, dict[str, str]]]:
    """table/view -> (description, {column: description incl. foreign key})."""
    out = {VIEW_NAME: (VIEW_DOC, {})}
    out.update({name: (doc, col_docs) for name, (doc, _, col_docs) in V3_VIEWS.items()})
    for name, (doc, cols) in TABLES.items():
        col_docs = {}
        for col, _, constraint, cdoc in cols:
            ref = constraint.split("REFERENCES ")[1] if "REFERENCES" in constraint else ""
            col_docs[col] = "; ".join(x for x in (f"-> {ref}" if ref else "", cdoc) if x)
        out[name] = (doc, col_docs)
    return out


def _pick(rng, weights: dict):
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def _price_factor(d: dt.date) -> float:
    """List prices went up 4% in March 2025 and 3.5% in March 2026."""
    f = 1.0
    if d >= dt.date(2025, 3, 1):
        f *= 1.04
    if d >= dt.date(2026, 3, 1):
        f *= 1.035
    return f


def generate(end: dt.date) -> dict[str, list[tuple]]:
    """Deterministic data from START to `end` (inclusive). Pure Python, no database needed."""
    rng = random.Random(SEED)

    # --- employees
    employees = [
        (
            1,
            "Katarina Lindqvist",
            "Head of Sales",
            "Western Europe",
            "Germany",
            dt.date(2016, 4, 1),
            None,
        )
    ]
    used = {"Katarina Lindqvist"}

    def person():
        while True:
            n = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            if n not in used:
                used.add(n)
                return n

    managers = {}
    for region, country in REGION_HQ.items():
        eid = len(employees) + 1
        employees.append(
            (
                eid,
                person(),
                "Regional Sales Manager",
                region,
                country,
                START - dt.timedelta(days=rng.randint(700, 2500)),
                1,
            )
        )
        managers[region] = eid
    account_managers = {r: [] for r in REGION_HQ}
    for region in REGION_HQ:
        countries = [c for c, v in COUNTRIES.items() if v[0] == region]
        for _ in range(3):
            eid = len(employees) + 1
            hired = START + dt.timedelta(days=rng.randint(-1500, 520))
            employees.append(
                (
                    eid,
                    person(),
                    "Account Manager",
                    region,
                    rng.choice(countries),
                    hired,
                    managers[region],
                )
            )
            account_managers[region].append((eid, hired))

    # --- products
    products = []
    for i, (cat, name, price) in enumerate(CATALOG, start=1):
        launched = START - dt.timedelta(days=rng.randint(100, 1500))
        if rng.random() < 0.15:  # a few newer launches
            launched = START + dt.timedelta(days=rng.randint(200, 900))
        discontinued = None
        if rng.random() < 0.08 and launched < dt.date(2025, 1, 1):
            discontinued = dt.date(2025, rng.randint(6, 12), 1)
        cost = round(price * rng.uniform(0.42, 0.66), 2)
        products.append(
            (i, name, cat, round(price * _price_factor(end), 2), cost, launched, discontinued)
        )
    popularity = {p[0]: rng.uniform(0.4, 1.6) for p in products}

    # --- customers
    customers, sizes, names = [], {}, set()
    for cid in range(1, 261):
        country = _pick(rng, {c: v[2] for c, v in COUNTRIES.items()})
        region, cities, _ = COUNTRIES[country]
        segment = _pick(rng, {"Retail": 0.5, "Wholesale": 0.2, "Online": 0.3})
        while True:
            name = f"{rng.choice(NAME_A)} {rng.choice(NAME_B)}"
            if name in names:
                name = f"{name} {rng.choice(cities)}"
            if name not in names:
                names.add(name)
                break
        # More customers sign up recently: skew towards later dates.
        span = (end - dt.timedelta(days=60) - dt.date(2022, 1, 1)).days
        signup = dt.date(2022, 1, 1) + dt.timedelta(days=int(span * rng.random() ** 0.7))
        eligible = [e for e, hired in account_managers[region] if hired <= signup] or [
            account_managers[region][0][0]
        ]
        customers.append(
            (cid, name, segment, country, rng.choice(cities), region, signup, rng.choice(eligible))
        )
        sizes[cid] = rng.paretovariate(1.6) * (4.0 if segment == "Wholesale" else 1.0)

    # --- orders and order lines
    orders, items = [], []
    day, oid = START, 0
    while day <= end:
        years = (day - START).days / 365.25
        lam = (
            5.0
            * (1 + 0.22 * years)
            * ORDER_SEASON[day.month - 1]
            * (0.6 if day.weekday() == 6 else 0.85 if day.weekday() == 5 else 1.1)
        )
        n = max(0, round(rng.gauss(lam, math.sqrt(lam))))
        pool = [c for c in customers if c[6] <= day]
        for cust in rng.choices(pool, weights=[sizes[c[0]] for c in pool], k=n) if pool else []:
            oid += 1
            cid, segment = cust[0], cust[2]
            age = (end - day).days
            if age < 3:
                status = "processing"
            elif age < 8:
                status = "shipped"
            else:
                r = rng.random()
                status = "cancelled" if r < 0.04 else "returned" if r < 0.07 else "delivered"
            if segment == "Online":
                channel = "web" if rng.random() < 0.7 else "marketplace"
            elif segment == "Wholesale":
                channel = "sales_rep" if rng.random() < 0.85 else "marketplace"
            else:
                channel = "sales_rep" if rng.random() < 0.6 else "web"
            ship_days = rng.choice([1, 1, 2, 2, 2, 3, 3, 4, 5]) + (
                2 if cust[3] in ("Norway", "Spain", "Italy") else 0
            )
            shipped = (
                None
                if status in ("processing", "cancelled")
                else min(day + dt.timedelta(days=ship_days), end)
            )
            orders.append((oid, cid, day, status, channel, shipped))

            available = [p for p in products if p[5] <= day and (p[6] is None or p[6] > day)]
            weights = [popularity[p[0]] * CATEGORY_SEASON[p[2]][day.month - 1] for p in available]
            n_lines = min(
                len(available), rng.choices([1, 2, 3, 4, 5], weights=[35, 30, 20, 10, 5])[0]
            )
            chosen = set()
            while len(chosen) < n_lines:
                chosen.add(rng.choices(available, weights=weights)[0])
            black_friday = day.month == 11 and 24 <= day.day <= 30
            for line_no, p in enumerate(sorted(chosen), start=1):
                base_price = CATALOG[p[0] - 1][2]
                if segment == "Wholesale":
                    qty = rng.randint(6, 40)
                    disc = rng.choice([0.05, 0.10, 0.12, 0.15])
                else:
                    qty = rng.choices([1, 2, 3], weights=[75, 20, 5])[0]
                    disc = (
                        0.20
                        if black_friday
                        else rng.choices([0.0, 0.05, 0.10], weights=[90, 6, 4])[0]
                    )
                items.append(
                    (oid, line_no, p[0], qty, round(base_price * _price_factor(day), 2), disc)
                )
        day += dt.timedelta(days=1)

    # --- support tickets
    tickets = []
    for oid_, cid, odate, status, _, _ in orders:
        if status == "cancelled" or rng.random() > (0.30 if status == "returned" else 0.07):
            continue
        opened = dt.datetime.combine(
            odate, dt.time(rng.randint(8, 18), rng.randint(0, 59))
        ) + dt.timedelta(days=rng.randint(2, 20))
        if opened.date() > end:
            continue
        if status == "returned":
            category = "Return request"
        else:
            category = _pick(
                rng,
                {
                    "Delivery delay": 30,
                    "Product defect": 20,
                    "Wrong size/fit": 15,
                    "Billing": 15,
                    "Other": 10,
                },
            )
        priority = _pick(rng, {"low": 30, "medium": 40, "high": 22, "urgent": 8})
        mean_hours = {"low": 70, "medium": 40, "high": 18, "urgent": 6}[priority]
        hours = rng.expovariate(1 / mean_hours) + 0.5
        resolved = (opened + dt.timedelta(hours=hours)).replace(microsecond=0)
        if (end - opened.date()).days < 30 and rng.random() < 0.25 or resolved.date() > end:
            resolved, csat = None, None
        else:
            score = (
                4.6
                - (0.9 if category in ("Delivery delay", "Product defect") else 0)
                - min(hours / 48, 1.5)
            )
            csat = max(1, min(5, round(rng.gauss(score, 0.8)))) if rng.random() < 0.7 else None
        tickets.append((len(tickets) + 1, cid, oid_, opened, resolved, category, priority, csat))

    return {
        "employees": employees,
        "products": products,
        "customers": customers,
        "orders": orders,
        "order_items": items,
        "support_tickets": tickets,
    }


def _sql_value(v):
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, dt.date):
        return v.isoformat()
    return v


def build(path: Path, end: dt.date) -> dict[str, int]:
    """Create the SQLite file at path from generate(end); returns the row count per table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    data = generate(end)
    with sqlite3.connect(path) as conn:
        for name, (_, cols) in TABLES.items():
            ddl = ",\n  ".join(" ".join(x for x in (c, t, k) if x) for c, t, k, _ in cols)
            if name == "order_items":
                ddl += ",\n  PRIMARY KEY (order_id, line_no)"
            conn.execute(f"CREATE TABLE {name} (\n  {ddl}\n)")
            marks = ", ".join("?" * len(cols))
            conn.executemany(
                f"INSERT INTO {name} VALUES ({marks})",
                ([_sql_value(v) for v in row] for row in data[name]),
            )
        conn.execute(VIEW_SQL)
        for _, view_sql, _ in V3_VIEWS.values():
            conn.execute(view_sql)
        conn.execute("CREATE INDEX orders_date ON orders(order_date)")
        conn.execute("CREATE INDEX items_product ON order_items(product_id)")
        conn.execute("CREATE INDEX tickets_customer ON support_tickets(customer_id)")
        conn.execute("ANALYZE")
    with sqlite3.connect(path) as conn:
        conn.execute("VACUUM")
    return {name: len(rows) for name, rows in data.items()}


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Build the demo SQLite database.")
    ap.add_argument("path", nargs="?", default="data/company.db")
    ap.add_argument("--end", default=END.isoformat(), help="last day of data, YYYY-MM-DD")
    args = ap.parse_args()
    out, end = Path(args.path), dt.date.fromisoformat(args.end)
    for table, n in build(out, end).items():
        print(f"{table:16s} {n:>7,} rows")
    print(f"Wrote {out} (data {START} to {end})")

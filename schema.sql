CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    service_type TEXT NOT NULL,
    address TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    lawn_sqft REAL NOT NULL,
    addons TEXT NOT NULL DEFAULT '',
    overgrown INTEGER NOT NULL DEFAULT 0,
    duration_minutes INTEGER NOT NULL,
    quote_price REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    scheduled_date TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (customer_id) REFERENCES customers (id)
);

CREATE TABLE IF NOT EXISTS routes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    route_date TEXT NOT NULL,
    total_distance_km REAL,
    total_drive_minutes REAL,
    start_time TEXT,
    baseline_drive_minutes REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS route_stops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    route_id INTEGER NOT NULL,
    job_id INTEGER NOT NULL,
    stop_order INTEGER NOT NULL,
    drive_minutes_from_previous REAL,
    FOREIGN KEY (route_id) REFERENCES routes (id),
    FOREIGN KEY (job_id) REFERENCES jobs (id)
);

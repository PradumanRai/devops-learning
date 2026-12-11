CREATE TABLE customers (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);
INSERT INTO customers (name, email) VALUES
    ('Asha Verma',  'asha@example.com'),
    ('Rohan Mehta', 'rohan@example.com'),
    ('Priya Nair',  'priya@example.com'),
    ('Karan Singh', 'karan@example.com'),
    ('Neha Gupta',  'neha@example.com');

CREATE TABLE events (
    id SERIAL PRIMARY KEY,
    message TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE merchants(
  id INTEGER PRIMARY KEY
);
CREATE TABLE sales(
  id INTEGER PRIMARY KEY,
  merchant_id INTEGER NOT NULL REFERENCES merchants(id),
  sold_at INTEGER NOT NULL,
  gross INTEGER NOT NULL,
  voided INTEGER NOT NULL CHECK (voided IN (0, 1))
);
CREATE TABLE rates(
  id INTEGER PRIMARY KEY,
  merchant_id INTEGER REFERENCES merchants(id),
  starts INTEGER NOT NULL,
  ends INTEGER CHECK (ends IS NULL OR ends > starts),
  fee INTEGER NOT NULL
);

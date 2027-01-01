CREATE TABLE packages(
  id INTEGER PRIMARY KEY,
  bytes INTEGER NOT NULL CHECK (bytes >= 0),
  blocked INTEGER NOT NULL CHECK (blocked IN (0, 1))
);
CREATE TABLE dependencies(
  parent INTEGER NOT NULL REFERENCES packages(id),
  child INTEGER NOT NULL REFERENCES packages(id),
  PRIMARY KEY (parent, child)
);
CREATE TABLE releases(
  root INTEGER PRIMARY KEY REFERENCES packages(id)
);

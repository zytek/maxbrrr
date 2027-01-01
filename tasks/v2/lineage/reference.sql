WITH RECURSIVE walk(root, node, depth) AS (
  SELECT r.root, r.root, 0
  FROM releases AS r
  JOIN packages AS p ON p.id = r.root
  WHERE p.blocked = 0
  UNION
  SELECT w.root, d.child, w.depth + 1
  FROM walk AS w
  JOIN dependencies AS d ON d.parent = w.node
  JOIN packages AS c ON c.id = d.child
  WHERE c.blocked = 0 AND w.depth < (SELECT count(*) FROM packages) - 1
),
distances AS (
  SELECT root, node, min(depth) AS distance
  FROM walk
  WHERE node <> root
  GROUP BY root, node
)
SELECT r.root, count(a.node), coalesce(sum(p.bytes), 0), coalesce(max(a.distance), 0)
FROM releases AS r
LEFT JOIN distances AS a ON a.root = r.root
LEFT JOIN packages AS p ON p.id = a.node
GROUP BY r.root
ORDER BY r.root ASC;

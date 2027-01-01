-- Work backwards from each usable target to its possible release roots.
-- At most 16 vertices implies at most 15 edges on a shortest path.
WITH RECURSIVE ancestors(target, ancestor, hops) AS (
    SELECT id, id, 0 FROM packages WHERE blocked = 0
    UNION
    SELECT a.target, d.parent, a.hops + 1
    FROM ancestors a
    JOIN dependencies d ON d.child = a.ancestor
    JOIN packages p ON p.id = d.parent AND p.blocked = 0
    WHERE a.hops < 15
), footprint AS (
    SELECT r.root, a.target, min(a.hops) AS distance
    FROM releases r
    JOIN ancestors a ON a.ancestor = r.root AND a.target <> r.root
    GROUP BY r.root, a.target
)
SELECT r.root, count(f.target), coalesce(sum(p.bytes), 0),
       coalesce(max(f.distance), 0)
FROM releases r
LEFT JOIN footprint f ON f.root = r.root
LEFT JOIN packages p ON p.id = f.target
GROUP BY r.root
ORDER BY r.root;

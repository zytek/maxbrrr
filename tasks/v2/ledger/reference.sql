WITH ranked AS (
  SELECT s.merchant_id, s.gross, r.fee,
         row_number() OVER (
           PARTITION BY s.id
           ORDER BY (r.merchant_id IS NOT NULL) DESC, r.starts DESC, r.id DESC
         ) AS priority
  FROM sales AS s
  LEFT JOIN rates AS r
    ON (r.merchant_id = s.merchant_id OR r.merchant_id IS NULL)
   AND r.starts <= s.sold_at
   AND (r.ends IS NULL OR s.sold_at < r.ends)
  WHERE s.voided = 0
)
SELECT m.id, count(a.gross), count(a.gross) - count(a.fee),
       coalesce(sum(a.gross - a.fee), 0)
FROM merchants AS m
LEFT JOIN ranked AS a ON a.merchant_id = m.id AND a.priority = 1
GROUP BY m.id
ORDER BY m.id ASC;

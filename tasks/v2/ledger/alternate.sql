SELECT m.id, count(s.id), count(s.id) - count(chosen.id),
       coalesce(sum(s.gross - chosen.fee), 0)
FROM merchants m
LEFT JOIN sales s ON s.merchant_id = m.id AND s.voided = 0
LEFT JOIN rates chosen ON chosen.id = (
    SELECT r.id
    FROM rates r
    WHERE (r.merchant_id IS NULL OR r.merchant_id = s.merchant_id)
      AND r.starts <= s.sold_at AND (r.ends IS NULL OR r.ends > s.sold_at)
    ORDER BY r.merchant_id IS NULL, r.starts DESC, r.id DESC
    LIMIT 1
)
GROUP BY m.id
ORDER BY m.id;

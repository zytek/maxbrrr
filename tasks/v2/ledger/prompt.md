Compute fee reconciliation for a marketplace. Times are integer ticks and money is in integer cents. Foreign keys are valid. At most 20 merchants, 40 sales and 40 rates per database. All sums fit in signed 53 bits.

Ignore voided sales. For each remaining sale choose **one** rate valid at sold_at. A rate is valid from starts inclusive until ends exclusive, with NULL ends meaning no expiry. Its merchant_id must either equal the sale's merchant_id or be NULL (a global rate). Prefer a merchant-specific rate over any global rate. Within that priority choose the greatest starts, then the greatest rate id. Rates can overlap. An expired or future override does not prevent fallback. A zero fee is a real match.

Return exactly one row for every merchant, ordered by merchant id ascending. The four integer columns, in order, are

1. Merchant id
2. Number of nonvoid sales
3. Number of those sales with no matching rate
4. Sum of gross minus fee for matched sales only, or 0 if none

A fee is a flat charge per sale. A negative net is valid. For example, merchant 5 has sales of 100 at tick 2 and 50 at tick 3. A global fee of 7 starts at 3 and there are no other rates. Its row is [5,2,1,43]. Merchant 6 with no sales yields [6,0,0,0].

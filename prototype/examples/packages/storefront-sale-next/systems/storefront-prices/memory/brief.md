# Winter Sale brief

Prices and costs are in cents, in catalog.json.

Discounts (discounts.json): one entry for every item in the catalog, and no other. Each is a
whole percent from 10 to 40. After its discount every item still sells for at least 125% of its
cost: price × (100 − discount) ≥ 125 × cost.

Banner (banner.txt): one line, at most 80 characters, starting with "Winter Sale". It states the
deepest discount in discounts.json as "up to N% off", and names no other percentage. It does not
say "everything" or "free".

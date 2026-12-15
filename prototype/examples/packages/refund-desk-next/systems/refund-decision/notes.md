# refund-decision: decide a refund ticket by the policy

## Background

This is the lower of the two systems the refund desk is made of. It decides; it sends nothing. The system above it writes the reply, asks its owner about a large refund, and sends.

All amounts are in US dollars.

## Notes

- One worker, and it is one agent run: the policy, the ticket and the orders are in its prompt, and it edits decision.json in its copy. Only decision.json comes back.
- Code consistency check: the decision and the amount are compared with the policy and the order data by checks.py (C1) and by the `report` tool (C2).
- `report` also says `held`: true for a refund above 200 USD, for a decision that disagrees with the policy, for an unknown order, and when anything cannot be read. This system has no judgment point of its own, because it carries out no act. `held` is for the system above, whose act (the reply going out) waits for its owner when `held` is true.
- Assumption: days since delivery = the ticket's date minus the order's delivered_date. Day 30 counts as within 30 days, and a delivery date after the ticket date is not refundable.
- Assumption: "over 200 USD" means strictly above 200.
- Assumption: an order id missing from orders.json cannot be decided. The checks fail and the work is not accepted.
- Assumption: no schedule; each ticket is run by hand.

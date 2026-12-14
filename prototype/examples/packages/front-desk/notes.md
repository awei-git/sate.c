# front-desk: a front desk that hands each customer message to a system that already exists

## Background

The desk calls two systems as tools: order-reply (order questions; Chinese replies from orders.csv
and policy.md) and refund-desk (refund tickets, with an owner's approval point before a large
refund is sent). Each is a package of its own under systems/, copied from examples/packages and
pinned by sha256. orders.csv and policy.md are the desk's own inputs, passed to order-reply as they
are; the desk gives question.txt or ticket.json.

## Notes

- One message goes to one system. When the called system does not accept its run, the reply says
  only that staff will follow up (checks.py: test_not_accepted_goes_to_staff).
- The known-good reply carries refund-desk's known-good reply for the sample ticket T-1001.
- Grants: order-reply at most 8 model calls in one run, refund-desk at most 6; each runs within
  the smaller of its own line and the grant.

# front-desk: a front desk that hands each customer message to a system that already exists

## Background

The desk calls two systems as tools: order-reply (order questions; Chinese replies from orders.csv
and policy.md) and refund-desk (refund tickets, with an owner's approval point before a large
refund is sent). Each is a package of its own under systems/, copied from examples/packages and
pinned by sha256. orders.csv and policy.md are the desk's own inputs, passed to order-reply as they
are; the desk gives question.txt or ticket.json.

## Notes

- The reply a called system gives the customer is carried by code: reply.txt is written by the tool
  refunds, reply.md by the tool orders, each the file of that name the system returned on the
  tool's last call, as returned, and empty when that call was not accepted. No model copies it.
  The worker writes answer.md, one or two sentences that point to the carried reply; checks.py
  checks that each carried file is what the last call returned and that answer.md does not
  repeat it. The customer gets answer.md with the carried reply.
- One message goes to one system. When the called system does not accept its run, answer.md says
  only that staff will follow up (checks.py: test_not_accepted_goes_to_staff).
- A message that is neither a refund request nor an order question goes to no system, and the
  answer.md says only that it was received and staff will follow up; no reply is carried. Which kind a message is, is a
  judgment: the reviewer judges it (C4); code checks that a run with no call says 客服会跟进
  (test_no_call_goes_to_staff). A call of a system that accepts runs its acts, so routing such a
  message is not harmless.
- The known-good answer.md is the desk's answer for the sample ticket T-1001; it points to the
  carried reply and repeats none of it.
- Model calls: at most 20 in one run, in all, the called systems' included. Grants: order-reply
  at most 8 of them in one call (one full run of it is 3 attempts of 2 agents: 6), refund-desk
  at most 9 (3 attempts of 3 agents: 9, so it can reach its approval point); each runs within the
  smaller of its own line, the grant and what is left of the 20. Two attempts of the desk (a call
  turn, an answer and a review: 3 each) with one system run (up to 9) fit in 20 only because the
  second attempt gets the first call's result (one call, one result within a run).

## Acts

- refund-desk's send_reply carries out when refund-desk accepts its run, not when the desk does.
  Chosen because the refund reply is refund-desk's own work, and its owner's judgment point
  already guards a large refund; the desk only says to the customer what came back. order-reply
  has no act tool.

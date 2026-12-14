# refund-desk: decide a refund ticket, write the reply, review it, and send it to the outbox only once it passes

## Background

All amounts are in US dollars. Nothing is sent outside the working directory: the outbox is a file. A reply that promises a refund the policy does not allow, or a refund above 200 USD that reaches the outbox without the owner's approval, is the failure this system exists to prevent.

## Notes

- Not built: the decision agent calling the read-only order lookup itself (an agent cannot call a tool; the flow calls every tool). The judge reads orders.json directly, and the read-only `lookup_order` tool runs after the work so the reviewer sees the policy's result.
- Code consistency check: decision and amount are compared with the policy and order data by checks.py (C1) and by the `report` tool (C3).
- The person's answers were all given by the coordinating Claude session standing in for the owner, so `Criteria approved by` is written as `owner`.
- Fixed in this revision: `report` now sets `held` to true whenever the decision disagrees with the policy, as well as for a refund above 200 and for unreadable inputs. The tool test `test_report_disagreement_and_unreadable` expected this and the previous code returned false for a wrong 120 USD refund. A disagreeing decision is never accepted anyway, so this only makes the uncertain case fail towards the owner.
- Assumption: days since delivery = the ticket's date minus the order's delivered_date. Day 30 counts as within 30 days, and a delivery date after the ticket date is not refundable.
- Assumption: "over 200 USD" means strictly above 200; exactly 200 is sent without asking.
- Assumption: an order id missing from orders.json cannot be decided. The checks fail, the work is not accepted and nothing is sent.
- Assumption: `held` is true whenever the refund is above 200, the decision disagrees with the policy, or the report cannot read its inputs, so an uncertain case goes to the owner instead of being sent.
- Assumption: "send only once" is enforced by `send_reply` refusing to overwrite outbox/outbox.json, so give each ticket its own working directory.
- Assumption: with 3 fix attempts and 3 model calls per round (two workers and the evaluator), a fourth round would need 12 calls. The cap of 10 stops the run after three rounds, which still leaves two revisions.
- Assumption: no schedule; each ticket is run by hand.

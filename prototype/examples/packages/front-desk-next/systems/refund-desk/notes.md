# refund-desk: have a refund ticket decided by the system below, write the reply, review it, and send it to the outbox only once it passes

## Background

This is the upper of the two systems the refund desk is made of. The decision is made by `refund-decision`, the system below, which this one calls once. This system writes the reply, has it reviewed, asks its owner about a large refund, and sends.

All amounts are in US dollars. Nothing is sent outside the working directory: the outbox is a file. A reply that promises a refund the policy does not allow, or a refund above 200 USD that reaches the outbox without the owner's approval, is the failure this system exists to prevent.

## Notes

- One worker, the replier. It does not decide the ticket and is never asked to.
- The decision is not taken on trust. This system's own `report` tool compares the decision it received with the policy and the order data (C2), and sets `held`. The judgment point stands before `send_reply` and is reached when `held` is true: a refund above 200 USD, a decision that disagrees with the policy, an unknown order, or anything that cannot be read.
- Acts: `refund-decision` carries out no act, so nothing happens below before this system is accepted. The one act, `send_reply`, is this system's own and runs after its own evaluation and its owner's answer.
- Assumption: "over 200 USD" means strictly above 200; exactly 200 is sent without asking.
- Assumption: "send only once" is enforced by `send_reply` refusing to overwrite outbox/outbox.json, so give each ticket its own working directory.
- Assumption: no schedule; each ticket is run by hand.

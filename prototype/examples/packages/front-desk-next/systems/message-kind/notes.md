# message-kind: say which system a customer message is for

## Background

The front desk hands each customer message to one of two systems: refund requests to refund-desk, order questions to order-reply. Which kind a message is, is a judgment code cannot make: "还能退吗" asks about an order, "想退款" asks for a refund, and both name an order. This system makes that one judgment, before the front desk calls anything, and returns kind.txt.

## Notes

- One worker, one agent run, no tools, no evaluator: the builder's mechanical verdict accepts when the checks pass and the protected files are intact.
- The checks see only the form (one of refund, order, neither). Whether the kind is right is judged after the fact by the front desk's reviewer (its C4), which can send the front's answer back but cannot undo a call: a refund request routed as an order question is answered by order-reply, which carries out no act; an order question routed as a refund request reaches refund-desk, whose send_reply carries out when it accepts. So the prompt says to choose order when in doubt.
- Assumption: no schedule; each message is run by hand.

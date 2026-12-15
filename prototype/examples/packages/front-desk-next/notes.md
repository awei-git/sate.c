# front-desk: a front desk that hands each customer message to a system that already exists

## Background

The desk calls two systems as tools: order-reply (order questions; Chinese replies from orders.csv
and policy.md) and refund-desk (refund tickets, with an owner's approval point before a large
refund is sent). Each is a package of its own under systems/, copied from examples/packages and
pinned by sha256. orders.csv and policy.md are the desk's own inputs, passed to order-reply as they
are. question.txt and ticket.json are built by code from message.txt right before the call
(tools question_for_order and ticket_for_refund, in tools/front_tools.py, which call
question_from_message and ticket_from_message).

## Notes

- This is the form with no tool loop: the front's worker is one agent run and calls nothing. The
  engine calls every system below before it runs (`"runs": "first"`, in whitelist order): first
  message-kind, then refund-desk, then order-reply. Which system a message is for is a judgment
  code cannot make ("还能退吗" asks about an order, "想退款" asks for a refund, both name an
  order), so it is made by message-kind, a unit of its own with one worker, and returned as
  kind.txt. The inputs of the other two are built by code only for the kind kind.txt names
  (ticket_for_refund, question_for_order); the system not chosen is not called, and its call
  shows as no_output (input.refused) in the tool log and call.md. A message that is neither goes
  to neither of the two. When message-kind does not deliver, kind.txt is empty and neither is
  called: the answer is that staff will follow up.
- Rejected: calling both systems first and letting each refuse what is not its own. Code can
  refuse only what lacks a field: an order question that names an order becomes a refund ticket,
  refund-desk decides it and its send_reply carries out; a message that is neither but has a date
  and words becomes an order question and order-reply answers it. It would also run both systems
  on every message. Rejected too: deciding the kind by keywords in code, a guess the checks could
  not tell from the truth.

- The reply a called system gives the customer is carried by code: reply.txt is written by the tool
  refunds, reply.md by the tool orders, each the file of that name the system returned on the
  tool's last call, as returned, and empty when that call was not accepted. No model copies it.
  The worker writes answer.md, one or two sentences that point to the carried reply; checks.py
  checks that each carried file is what the last call returned and that answer.md does not
  repeat it. The customer gets answer.md with the carried reply.
- One message goes to one system. When the called system does not accept its run, answer.md says
  only that staff will follow up (checks.py: test_not_accepted_goes_to_staff).
- A refund request with no order number (or no ticket number, or two order numbers) cannot become
  a ticket: ticket_from_message returns ok false and no file, nothing is filled with an empty
  value, refund-desk is not called, and the tool log says why. answer.md then says only that staff
  will follow up, which C1 and C2 count as right.
- A message that is neither a refund request nor an order question goes to no system, and the
  answer.md says only that it was received and staff will follow up; no reply is carried. Which kind a message is, is a
  judgment: the reviewer judges it (C4); code checks that a run with no call says 客服会跟进
  (test_no_call_goes_to_staff). A call of a system that accepts runs its acts, so routing such a
  message is not harmless.
- The facts of each call are written by code, not by the worker: after every call of a system,
  made or not, the engine runs call_facts, which reads the tool log and message.txt and writes
  call.md (the ticket number, which system, its status and why, the acts it carried out, the
  owner's decision at each of its judgment points). Before any call it holds its seed,
  `交给的系统：无`. The customer gets it with answer.md and the carried reply. The worker and the
  reviewer read it ({call_md}); answer.md repeats none of it (C1,
  test_answer_does_not_restate_the_facts_of_the_call), and the reviewer judges answer.md against it
  without judging the called system's work again.
- The known-good answer.md is the desk's answer for the sample ticket T-1001; it points to the
  carried reply and repeats none of it, nor the ticket number, which call.md holds.
- Model calls: at most 20 in one run, in all, the called systems' included. Grants: order-reply
  at most 15 of them in one call (one full run of it is 3 attempts of 2 agents and the replier's
  3 tool turns, its 2 calls of lookup_order and one retry: 3 × 5 = 15), refund-desk
  at most 9 (3 attempts of 3 agents: 9, so it can reach its approval point); each runs within the
  smaller of its own line, the grant and what is left of the 20. Two attempts of the desk (a call
  turn, an answer and a review: 3 each) with one system run (up to 9) fit in 20 only because the
  second attempt gets the first call's result (one call, one result within a run).

## Acts

- refund-desk's send_reply carries out when refund-desk accepts its run, not when the desk does.
  Chosen because the refund reply is refund-desk's own work, and its owner's judgment point
  already guards a large refund; the desk only says to the customer what came back. order-reply
  has no act tool.

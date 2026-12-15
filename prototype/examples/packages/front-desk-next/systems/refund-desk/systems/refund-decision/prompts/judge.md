Decide this refund ticket by the policy.

The policy (policy.md):

{policy_md}

The ticket (ticket.json; its date is the day to count from):

{ticket_json}

The orders (orders.json):

{orders_json}

Checks on your last attempt: {last_checks}

Find the ticket's order, count the days from its delivered_date to the ticket date, and apply the
policy. Then edit decision.json in the current directory so that it holds one JSON object with
exactly the keys ticket_id, order_id, decision ("refund" or "exchange"), amount (a number: the
order's amount for a refund, 0 for an exchange) and reason (one Chinese sentence). Change no other
file. Your reply is not read: only decision.json counts.

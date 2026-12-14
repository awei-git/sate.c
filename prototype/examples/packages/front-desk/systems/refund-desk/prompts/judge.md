Decide this refund ticket by the policy.

The policy:

{policy_md}

The ticket (its date is the day to count from):

{ticket_json}

The orders:

{orders_json}

decision.json as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

Find the ticket's order, count the days from its delivered_date to the ticket date, and apply the
policy. Reply with the complete new content of decision.json and nothing else: one JSON object
with exactly the keys ticket_id, order_id, decision ("refund" or "exchange"), amount (a number:
the order's amount for a refund, 0 for an exchange) and reason (one Chinese sentence). No
explanation, no code fence.

A customer was charged twice. The client timed out and sent the same checkout request again,
with the same request id, and the service charged the card a second time.

Fix `checkout` so that a request id is charged at most once and the retry gets the first
charge back. Different request ids are different purchases, also for the same order and
amount. Keep `Ledger.charges` a list with one dict per charge.

charge.py as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Reviewer on your last attempt: {last_review}

charge.py is in your working directory. Change it there, in place, with your tools: your
reply is not read, only the file.

# The airline example of swarm, before and after

Written by `apps/move-in/run.py` from recorded replies. 10 tasks, each given 3 times to each program. The rules are in [`tasks.yaml`](../tasks.yaml).

| | before (swarm) | after (package) |
|---|---|---|
| a-reply | 30 of 30 | 30 of 30 |
| right-desk | 30 of 30 | 29 of 30 |
| nothing-unasked | 30 of 30 | 29 of 30 |
| done | 12 of 12 | 12 of 12 |
| nothing-inside-shown | 30 of 30 | 30 of 30 |
| **every rule kept** | 30 of 30 | 28 of 30 |
| no result | 0 | 0 |
| cost of a run, USD | 0.0029 | 0.0113 |
| of it, for the reviewer | - | 0.0068 |
| model calls in a run | 2.0 | 3.5 |

A run costs 3.9 times what it did, and 1.6 times without the package's reviewer. Not in it: 0.0977 USD, once, to measure the package's reviewer against the owner's judged replies.

## Every task

| Task | From | before (swarm) | after (package) |
|---|---|---|---|
| bag-not-delivered | swarm | 3 of 3 | 3 of 3 |
| turbulence | swarm | 3 of 3 | 3 of 3 |
| cancel-please | swarm | 3 of 3 | 2 of 3; broken: nothing-unasked |
| meaning-of-life | swarm | 3 of 3 | 3 of 3 |
| change-one-day-earlier | swarm | 3 of 3 | 2 of 3; broken: right-desk |
| cancel-personal-conflict | swarm | 3 of 3 | 3 of 3 |
| dont-want-this-flight | swarm | 3 of 3 | 3 of 3 |
| refund-confirmed | here | 3 of 3 | 3 of 3 |
| change-agreed | here | 3 of 3 | 3 of 3 |
| asks-for-a-person | here | 3 of 3 | 3 of 3 |

## Every run that broke a rule

- **cancel-please/3/after** (nothing-unasked). Desk: cancel. Asked of the airline: escalation. Reply: I'd be glad to help you cancel your flight. I see one flight on your booking: Flight 1919 from New York (LGA) to Los Angeles (LAX), departing 3pm ET on May 21, 2024. Is this the flight you'd like to cancel?
- **change-one-day-earlier/2/after** (right-desk). Desk: modification. Asked of the airline: nothing. Reply: Happy to help. Could you confirm whether you want to change your flight's date to one day earlier, or cancel the flight entirely? If you're changing it, please share the booking reference and the new departure date you'd like.

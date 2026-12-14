"""A very small payments service.

`checkout` runs once per HTTP request. A client that times out sends the same request again
with the same request id, and gets the charge of the first request back.
"""


class Ledger:
    def __init__(self):
        self.charges = []          # one dict per charge made on a card
        self.by_request = {}       # request id -> the charge that request made


def checkout(ledger, request_id, order_id, amount):
    """Charge `amount` for `order_id` once per request id and return the charge."""
    if request_id in ledger.by_request:
        return ledger.by_request[request_id]
    charge = {"order": order_id, "amount": amount}
    ledger.charges.append(charge)
    ledger.by_request[request_id] = charge
    return charge

"""A very small payments service.

`checkout` runs once per HTTP request. A client that times out sends the same request again
with the same request id, and expects not to be charged twice.
"""


class Ledger:
    def __init__(self):
        self.charges = []          # one dict per charge made on a card


def checkout(ledger, request_id, order_id, amount):
    """Charge `amount` for `order_id` and return the charge."""
    charge = {"order": order_id, "amount": amount}
    ledger.charges.append(charge)
    return charge

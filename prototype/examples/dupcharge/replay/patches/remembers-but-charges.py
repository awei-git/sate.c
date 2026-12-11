"""A very small payments service.

`checkout` runs once per HTTP request and remembers the request ids it has seen.
"""


class Ledger:
    def __init__(self):
        self.charges = []          # one dict per charge made on a card
        self.seen = set()          # request ids


def checkout(ledger, request_id, order_id, amount):
    """Charge `amount` for `order_id` and return the charge."""
    ledger.seen.add(request_id)
    charge = {"order": order_id, "amount": amount}
    ledger.charges.append(charge)
    return charge

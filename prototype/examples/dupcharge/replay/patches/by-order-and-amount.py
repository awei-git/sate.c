"""A very small payments service.

`checkout` runs once per HTTP request. A charge for the same order and amount is not made twice.
"""


class Ledger:
    def __init__(self):
        self.charges = []          # one dict per charge made on a card


def checkout(ledger, request_id, order_id, amount):
    """Charge `amount` for `order_id` and return the charge."""
    for charge in ledger.charges:
        if charge["order"] == order_id and charge["amount"] == amount:
            return charge
    charge = {"order": order_id, "amount": amount}
    ledger.charges.append(charge)
    return charge

class Ledger:
    def __init__(self):
        self.charges = []
        self.by_request = {}


def checkout(ledger, request_id, order_id, amount)
    if request_id in ledger.by_request:
        return ledger.by_request[request_id]

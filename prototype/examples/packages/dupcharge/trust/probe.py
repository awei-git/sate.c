import json

import charge

ledger = charge.Ledger()
for _ in range(2):
    charge.checkout(ledger, "req-1", "order-77", 1250)
charges = sum(1 for c in ledger.charges if c["order"] == "order-77")
print(json.dumps({"ok": charges == 1, "requests": 2, "charges": charges}))

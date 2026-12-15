# storefront-sale: set the winter sale's discounts and banner, then publish them

## Background

Two people used to do this by hand: merchandising picked the discounts, marketing wrote the
banner from them. Last winter the banner promised "up to 50% off" after the deepest discount had
been cut to 40, and two items sold below cost for a day. The storefront shows whatever is in
published/sale.json, so nothing may be written there before both files pass.

This is the upper of the two systems the winter sale is made of. The discounts are set by `storefront-prices`, the system below, which this one calls once. This system writes the banner, has it reviewed, and publishes.

## Notes

- One worker, the copywriter, and it is one agent run (Haiku, low effort, file tools only): it edits banner.txt in its copy. Only banner.txt comes back.
- The discounts are not taken on trust. This system's own `margin_report` checks the discounts it received against the catalog it holds (C2), and the reviewer reads them too, before `publish_sale` runs.
- Acts: `storefront-prices` carries out no act, so nothing happens below before this system is accepted. The one act, `publish_sale`, is this system's own and runs after its own evaluation.
- Assumption: catalog.json is supplied by the owner for each run and given to the system below as this system holds it. The package's copy is a sample.
- Assumption: no schedule; each sale is run by hand.

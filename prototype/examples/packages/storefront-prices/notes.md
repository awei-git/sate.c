# storefront-prices: set the winter sale's discounts so that every item stays above the margin floor

## Background

This is the lower of the two systems the winter sale is made of. It sets the discounts; it publishes nothing. The system above it, storefront-sale, writes the banner from these discounts, has the banner reviewed, and publishes both.

Last winter two items sold below cost for a day. Prices and costs are in cents.

## Notes

- One worker, the pricer, and it is one agent run (Haiku, low effort, file tools only): the brief and the catalog are in its prompt, and it edits discounts.json in its copy. Only discounts.json comes back. Its spend limit is the line `money in one run`.
- Checks and tools are the discount half of the old storefront-sale package, cut word for word: the Discounts checks of checks.py (C1), and `margin_report` (C2) with its tests. The tool file is named price_tools.py, not sale_tools.py, so that it never shares a module name with the sale_tools.py of the system above, which runs in the same process.
- No evaluator: the old reviewer judged the banner as a customer reads it, which belongs to the system above.
- Acts: none. Nothing is published here, so nothing happens below before the system above is accepted.
- Assumption: catalog.json is supplied by the owner for each run (the old package fixed it with the package), so that the system above can give this one the catalog it holds. The package's copy is a sample.
- Assumption: no schedule; each sale is run by hand.

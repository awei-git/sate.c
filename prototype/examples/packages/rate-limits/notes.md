# rate-limits: bring the gateway's rate limits back inside the abuse policy

## Background

Security found this in a credential-stuffing review: the login rule exists in limits.json, but
the limiter takes the first route whose prefix matches, and the broad `/v1/` rule comes first,
so `/v1/login` never reaches its own rule. Reordering alone is not enough; the `/v1/` numbers
are also over the policy. The limiter in limiter.py is the code the gateway runs, reduced to the
part that reads this file.

## Notes

- The tuner is one agent run: the policy and the limiter are in its prompt, and it edits
  limits.json in its copy. Only limits.json comes back.

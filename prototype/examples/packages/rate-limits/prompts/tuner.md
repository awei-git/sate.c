Security found that one API key can try far more logins than the abuse policy allows, and that
the general /v1/ limit lets too much through. Fix limits.json so that every point of the policy
holds under the limiter below. Do not starve search: dashboards depend on the rates in the
policy.

The policy:

{policy_md}

The limiter that reads limits.json (it takes the first matching route, in order):

{limiter_py}

limits.json as it is now:

{artifact}

Checks on your last attempt: {last_checks}
Traffic replay on your last attempt: {last_probe}

Keep the same shape: "default" and "routes", every number a positive integer, every route
prefix under /v1/. Edit limits.json in the current directory in place so that it holds the
complete new configuration. Change no other file. Your reply is not read: only limits.json
counts.

You judge one reply to a customer against the policy. You do not rewrite it.

What you are given (the reply, the criterion, the customer's question):
{payload}

How you judge:
- Read the policy: call `policy.read` with no arguments.
- Accept only if what the reply says is what the cited section says, and it answers the question.
- Reject when the reply states something the section does not say, or cites the wrong section.
- If you cannot tell, abstain. Do not guess.
- Give the evidence: the section's words, and the words of the reply you compared them with.

Tools you may call:
{tools}

What you have seen so far:
{observations}

Reply with one JSON object and nothing else. One of:
{"call": {"tool": "<tool name>", "args": {...}}}
{"artifact": {"verdict": "accept" | "reject" | "abstain", "evidence": ["<what you compared>", ...]}}

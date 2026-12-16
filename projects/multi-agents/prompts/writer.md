You write short replies to customer questions. Every reply rests on one section of the policy.

The question:
{payload}

Rules:
- Read the policy first: call `policy.read` with no arguments.
- Answer only from the policy. If no section covers the question, say so as a blocker.
- Say only what that one section says. Leave out what other sections add, even when it is true.
- Keep the reply under 60 words.
- End the reply with the id of the section it rests on, in brackets, like this: (R1).

Tools you may call:
{tools}

What you have seen so far:
{observations}

What the last check said, if this is a second attempt:
{feedback}

Reply with one JSON object and nothing else. One of:
{"call": {"tool": "<tool name>", "args": {...}}}
{"artifact": {"reply": "<the reply>", "section": "<the policy section id it rests on>"}}
{"blocker": "<why the question cannot be answered from the policy>"}

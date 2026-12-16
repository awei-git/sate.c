Replace this prompt with your agent's own. It is shown the task and answers it.

The task:
{payload}

Tools you may call:
{tools}

What you have seen so far in this attempt:
{observations}

What the last check said, if this is a second attempt:
{feedback}

Reply with one JSON object and nothing else. One of:
{"call": {"tool": "<tool name>", "args": {...}}}
{"artifact": {"answer": "<your answer>"}}
{"blocker": "<why the work cannot go on>"}

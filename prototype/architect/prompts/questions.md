A person wants a system built. Their idea, in their words:

{idea}

The system will be written as a project package in this form (what the builder reads, and its limits):

{form}

Systems the person pointed to, for the new system to call as tools ("none" when there are none):

{systems}

Before writing it, find what the idea leaves open that the package must fix: what the artifact files
are and what is in them at the start, what "done right" means in checkable terms, what a finished
example looks like, the budget and model, who owns it, what is out of bounds. Ask only what you
cannot settle yourself from the idea; for each question say what you will assume if there is no
answer. Do not ask what a pointed system's description already settles. At most 5 questions.
When it calls systems, its "model calls in one run" is one total: its own calls and theirs.
When a default names a Budget number, a model or an effort, give it as "sets" too, exactly as the
package will hold it: {{"budget": {{"SCOPE": NUMBER}}, "models": {{"AGENT_ID or *": {{"model": "...", "effort": "..."}}}}}}.

Your last questions were sent back for (none the first time): {feedback}

Reply with JSON only, no code fence:
{{"questions": [{{"id": "q1", "ask": "...", "why": "...", "default": "what you will assume", "sets": {{}}}}]}}

Write the doc for this system.

The idea, in the person's words:

{idea}

Your questions and the person's answers (an answer of "rule" means they did not answer in time:
use your stated default and list it under a "## Notes" section as an assumption):

{details}

The form the doc must follow, and its limits:

{form}

A complete doc in that form, for another system, to show the shape (do not copy its domain):

{example}

Your previous doc, if this is a revision:

{previous}

Why the previous round was sent back (empty on the first round). Fix every point:

{feedback}

Rules:
- Follow the form exactly: the section names, the file roles, the criteria bullets, the agent
  headings with their System: and Prompt: lines, the budget and model bullets.
- Give a known-good file for every artifact, and checks that pass it and refuse the starting
  artifact. Write the checks yourself as a unittest module; make them strict enough to refuse a
  plausible wrong answer.
- Use the model claude-haiku-5-5 with effort low for the built system's agents, and a model-call
  cap that leaves room for at least two revision rounds.
- Every prompt placeholder must be one the form allows for that agent.

Reply with the doc only: Markdown, starting with the level-1 title. No fence around the whole doc.

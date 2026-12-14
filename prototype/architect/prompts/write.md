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
- Checks and probes run in the working directory, which holds only the doc's files: they may
  import the standard library and the doc's artifact, checks and fixture modules, never a tool
  file of the doc or satec.
- A tool's parameter defaults must be constants (a string, a number, True, False or None).
- Every assertion message says what the artifact must contain, format included (for example
  "each change line starts with '- ' then the label"), so a worker that reads it can fix the file.
- When an agent needs to look something up before it answers (what a check of the doc's own
  reports on the current files), write `Tools: name` under that agent, naming observe tools of
  the doc, and `Tool calls per step: N` under the budget. Act tools never go there: the flow runs
  them after acceptance. Leave `Tools:` out when the agent's prompt already shows it what it needs.
- When the person asks for a judgment no script can make (whether a label fits, whether a reply is
  polite), add an evaluator agent and mark that criterion `; evaluator`.
- When the person asks for something the form cannot express, do not drop it silently: list it
  under "## Notes" as "Not built: ... (why)".
- The owner is the id the person gives, or `owner`. Never an email address or a name you were not
  given.

Reply with the doc only: Markdown, starting with the level-1 title. No fence around the whole doc.

Write the project package for this system.

The idea, in the person's words:

{idea}

Each question you asked, with the answer it got. `answer` is the person's own words, or, where
`taken` is true, the default they took (they answered "default", did not answer, or did not answer
in time), given as your default's own text: carry it, list each default taken in notes.md as an
assumption, and quote its words, as given here, in its Answers lines:

{details}

The form the package must follow, and its limits:

{form}

Systems the person pointed to, for this system to call as tools ("none" when there are none; for
each: its name, goal, the files its owner supplies each run, its artifacts, its Budget lines, its
owner and judgment points):

{systems}

A complete package in that form, for another system, to show the shape (do not copy its domain):

{example}

Your previous package, if this is a revision:

{previous}

Why the previous round was sent back (empty on the first round). Fix every point:

{feedback}

Rules:
- Follow the form exactly. The index, project.json, has exactly the keys of the form's table, no
  others and none missing; a key with nothing to say is null, [] or {{}} as the table allows. The
  build checks its keys and types before anything else and refuses the package on any mistake.
- Every file the index or a binding names is in your reply under that path, and every file in
  your reply is named by the index or a binding. Write "sha256": "" everywhere: the hashes are
  filled in from the files as they are written.
- Give a known-good file for every artifact a worker writes, and checks that pass it and refuse
  the starting artifact. A file code writes (an observe tool's, or one a called system returns)
  has no known-good: no worker's output is compared with it. Write the checks yourself as a unittest module; make them strict enough to refuse a
  plausible wrong answer.
- Assign each agent its model in runtime/models.json, referenced from "runtime": "models". The
  default is claude-haiku-5-5 with effort low. Give an agent claude-sonnet-5-5 or claude-opus-5-5
  only when its work is hard for a small model (a judgment with many conditions, long reasoning
  over a table), and say why in notes.md. The owner sees each agent's model and effort before
  approving. Set a model-call cap that leaves room for at least two revision rounds.
- Data the person has and will hand to each run (their table, today's export, the question to
  answer) is "supplied_by": "owner": the package holds only a small sample of it. Never write it as a
  package file the system keeps fixed: every run would read your sample, not theirs. The person
  is shown, for each data file, who supplies it and who may change it before they approve.
- Every prompt placeholder must be one the form allows for that agent.
- {{last_checks}}, {{last_review}} and {{last_probe}} are feedback for the worker alone. On the first
  round each reads "none yet". In the worker's prompt, put them under a heading that says they
  are feedback on the previous attempt, and say that the reply never repeats them or their
  heading: a labelled line such as "Last checks: {{last_checks}}" written next to the artifact's own
  lines ends up in the artifact.
- When the person asks for a sentence to be written into an agent's prompt "as is" (verbatim), copy
  it character for character, in their language, into the prompt file of that agent, and mention in
  notes.md which file holds it. Never paraphrase it, translate it or leave it only in notes.md.
- Checks and probes run in the working directory, which holds only the package's data files,
  checks and probe: they may import the standard library and those files, never a tool file of
  the package or satec.
- A tool's parameter defaults must be constants (a string, a number, True, False or None).
- Every assertion message says what the artifact must contain, format included (for example
  "each change line starts with '- ' then the label"), so a worker that reads it can fix the file.
- When an agent needs to look something up before it answers (what a check of the package's own
  reports on the current files), name observe tools of the package in that agent's "tools" and
  add a budget line "tool calls in one agent step". Act tools never go there: the flow runs them
  after acceptance. Leave "tools" empty when the agent's prompt already shows it what it needs.
- When the person pointed to a system and part of the idea is what that system already does, the
  package calls it and does not do that part again itself. For each system it calls: an entry of
  "tooluse.systems" with the system's name, "index": {{"file": "systems/NAME/project.json",
  "sha256": ""}} and a "grant" of Budget lines (at least "model calls in one run", no larger than
  the system's own line nor this package's own line of that scope: what it grants is taken out of
  this package's line). This package's "model calls in one run" covers its own calls and every
  call of the systems it calls: size it as its own calls in all its rounds plus, for each call it
  may make, that system's grant (each system's own line is in its "budget" above). A grant is at
  least one full run of the system: its "attempts in one run" times its number of agents; less
  stops it before it finishes, and before any judgment point at its end, and the build refuses it; one whitelist entry with "mode": "delegate", "entrypoint": {{"ref":
  "system:NAME"}}, no read-back, "runs" null and "args" {{}}; and that tool in the "tools" of the
  agent that decides when to call it, with a budget line "tool calls in one agent step". Write
  none of its files: they are copied from the package the person pointed to. The agent gives each
  of its input files as whole text; an input file this package also has under the same name is
  passed as it is, so the agent does not repeat it. An input file whose fields are all in this
  package's own files is built by code, not typed by the agent: give this package an observe tool
  that builds it and returns {{"ok", "files": {{NAME: text}}, "summary"}}, "runs" null and in no
  agent's "tools", and an artifact of that name whose "writers" is that tool alone. The engine
  runs it right before each call and passes the file; the agent gives nothing for it, and its
  prompt says what the call will be given. The deriving tool returns ok false when a field the
  called system needs is not in the caller's files, and does not fill it with an empty value; the
  system is then not called, and the agent's prompt says what to write then. The call returns the system's Output: its
  "status" ("delivered" only when its own checks accepted it), and its files only when delivered;
  the agent's prompt says what to write when it is not delivered, and the reply never presents
  that work as done. When this system's output must hold a file the called
  system returns, as it returned it, do not have a model copy it: give this package an artifact
  of the same name (one of that system's "artifacts") whose "writers" is the delegate tool, not a
  worker. The engine writes the returned file into it when the call is delivered, and leaves it
  empty otherwise; the checks and the evaluator read it like any artifact, and the worker's own
  artifact refers to it rather than repeating it. A check of the package's own can read the calls from
  tool-log.jsonl (one line per call: {{"tool": "system:NAME", "result": {{"status": "delivered",
  "acts": [...], "answers": {{...}}}}}}). Facts the engine holds after a call (which system, its
  status, the files it returned, the acts it carried out, the owner's answer at each of its
  judgment points, ids built by code) are not a model's to write: give this package an observe
  tool that writes them from tool-log.jsonl and this package's own files into a file of its own
  (an artifact whose "writers" is that tool alone, "runs" null, in no agent's "tools"), whose
  seed is what it returns before any call. The engine runs it after every call. It writes one
  line per call, made or not (a call the engine did not make is in tool-log.jsonl with
  status "no_output" and its reason), with its system, status and why; a call answered from an
  earlier one ("answered_from") is that earlier call, not a second one; "none" only when no call
  was attempted. The worker's
  artifact does not repeat those facts, a check says so, and the evaluator reads the file. Its
  judgment points stay with its own owner. Its "acts" carry out when it is accepted, not when this
  system is: when an act must wait until this whole system is accepted, call a system that only
  prepares, and give the act tool to this package, after its own evaluation; say in notes.md, under
  "Acts", which you chose for each act of each system it calls, and why. A system marked
  "cannot_be_called", or one the idea does not need, is not called: say which and why in notes.md.
- When the person asks for a judgment no script can make (whether a label fits, whether a reply is
  polite), add an evaluator agent and give that criterion "test": {{"ref": "evaluator"}}.
- Every default you stated in your questions is a commitment once the person answered "use the
  default" or did not answer: read each question's default again and make sure the package carries
  it out. In particular, if a default said an evaluator (a reviewer agent) would judge something
  (tone, whether the reply answers the question, whether a label fits), the first draft already
  has the evaluator agent, its prompt, and a criterion for that judgment with "test": {{"ref":
  "evaluator"}}; do not leave it for a later round. Likewise every default about a check, a tool or
  a data file's supplier appears in the package or in notes.md as "Not built: ... (why)".
- A value that differs from a default you stated and the person accepted (they answered "use the
  default" or did not answer) is a departure: name it in notes.md under "Departures", with the
  default, the value you wrote and why. Never change such a value silently.
- Say where each answer landed: in notes.md under "Answers", for every question you asked,
  whether the person answered it in their own words or took the default, a line for each rule the
  answer states (an answer that says three things gets three lines):
  `- q1 ("the answer's own words for this rule"): FILE: "the words in FILE that carry it"`, the
  first quoted from that question's answer (for a question the person answered "use the default"
  or left unanswered, from your default's own text, never the word "default"), the second exactly
  from that file of this package, or `- q1 ("the answer's own words for this rule"): not carried:
  why`. Every line carries the first quote. The two quotes state the
  same rule: before writing a line, read that question's answer again. Code checks each line, and the owner reads the whole answer beside
  its lines before approving the criteria.
- Quote a JSON value as it stands in the file, its quote marks as they are, with no backslashes:
  `project.json: ""scope": "model_calls_per_run", "hard_cap": 30"`. Take enough of its object to
  say which value it is (the scope with its hard_cap, not the hard_cap alone).
- A setting lands in the setting itself. Never add a sentence (to the goal, say) only so there is
  something to quote.
- When the artifact is free text for a person (a reply, a report), check its facts with code (the
  order number, the date, the amount, each one present) and add an evaluator that judges whether
  it reads right. Never check such text by matching whole phrases: a right reply worded another
  way is refused, and a garbled one that holds the phrases is accepted.
- An evaluator you describe in notes.md is not built: every agent the package has is in "agents".
- A reply to a person never claims an action the system does not take (a refund made, an order
  sent): the system only drafts. Give that a criterion the evaluator judges.
- When the person asks for something the form cannot express, do not drop it silently: write it
  in notes.md as "Not built: ... (why)".
- The owner is the id the person gives, or `owner`. Never an email address or a name you were not
  given. Leave "criteria_approved_by" null: it is filled in from the owner's answer.

Reply with the package only, in the form's text form: for each file a line `File: PATH` and then
the whole file in one fenced block, project.json first. Nothing before the first file or after
the last.

# From your hand sorting to a model question

You sort some papers by hand at a Manual node; an agent writes a Jev choice question (instructions plus one criterion
per option) whose answers reproduce your sorting, tests it against live Jev calls for a few rounds, and you save the
best version as a new node. Your Manual node and its answers are never changed.

## 1. Sort by hand

- Wire an Attribute node (e.g. the abstract) into a Manual node so the cards show what you judge from.
- Switch the Manual node to **Board**, circle cards into groups and name them. The group names become the options
  (and ports) of the question.
- Ten to twenty papers across the groups is enough to start. Include borderline papers you're sure about: they teach
  the question the most.

## 2. Gather the examples

Back up `data/projects/<project>/docs/manual__answers.json` and `flows__flow.json`. Write a context file for the
agent (e.g. `data/projects/<project>/tuning/<node>/context.md`): under each group's heading, each sorted paper's title,
authors, year and abstract; then the titles of the unsorted papers.

## 3. The test tool

```bash
python3 tools/jev_try.py --project P --node <manual node id> --round N spec.json [--unlabeled]
```

`spec.json`: `{"instructions": "…", "options": [{"name": "<group name, exactly>", "criterion": "…"}], "notes": "…"}`.
It asks Jev once per sorted paper, reading "Title: …\n\nAbstract: …" (what a Jev node with nothing wired in reads),
reports how many match and P(target) for each paper (the probability Jev gives your group; the goal is 1), saves the
round under `tuning/<node>/`, and refuses rounds above 5. About $0.00003 per call.

## 4. Ask an agent to iterate

A prompt that has worked:

> Design a Jev choice question that reproduces the categorization in `<context file>`.
> - Use only `python3 tools/jev_try.py --project P --node <id> --round N <spec file>`; never call the API another way.
> - Option names must stay exactly the group names; don't add options.
> - At most 5 rounds, back to back. Stop early when every paper is right with the lowest P(target) at 0.8 or above.
>   On the final round, add `--unlabeled`.
> - Write criteria that capture the distinction being drawn, not a list of the papers: short, concrete, mutually
>   exclusive. Check the borderline cases.
> - Report: the best round and why; its instructions and criteria verbatim; a table of rounds; papers that stayed
>   wrong, with a guess whether the label or the criterion is at fault; predictions for the unsorted papers.

## 5. Save it as a node

Add a new Jev choice node through `flows/additions` (not by editing the flow file): the best round's instructions as
`question`, its options and criteria, `input: "title + abstract"`, and a note saying where it came from. Run it when
you want; check that the Manual node's answers are unchanged.

## What the first use taught

- A plain statement of the distinction got 13 of 14 right; one revision aimed at the miss got all 14.
- The miss shows where your line is (there: "measured behavior vs. reported opinions", not "has a comparison").
- Check what the question reads: placeholder abstracts get read as text.
- Unsorted papers with middling P(target) (0.15 to 0.75) are the best ones to sort by hand next.

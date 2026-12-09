# Chapter 17 — Reasoning Techniques

Target length: 7:30.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "17 · Reasoning Techniques", on the first line.
- `diagram`, style `chalkboard`: tiles "$520 + $40", "15% off", "Free over $500?" one step each, then `llm` tile "Yes" with `resolve: wrong`, `resolve_note` "$476 — not free".

> A customer asks whether their bundle qualifies for free shipping. Shopmate answers instantly: yes. Wrong. After the fifteen percent discount, the total is four hundred and seventy-six dollars.
> Some questions need the model to work things out step by step. This chapter is a tour of the ways to make that happen.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, wrong / right: left "Question → Answer" (one jump, `resolve: wrong`); right "Question → step → step → Answer" (`resolve: right`).

> A model produces its answer one token at a time. If it answers immediately, all the "thinking" has to happen in that first word. When it writes its reasoning out first, each step can build on the last — and we can see where it went wrong.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- Four separate `diagram`s, one per technique, each replacing the last on its name:
- "Chain of thought": three tiles in a row "step", "step", "answer".
- "Self-consistency": five small tiles with `flow` edges into one tile "Vote".
- "Tree of thoughts": one tile branching to three, two marked `resolve: wrong` "pruned", the third branching on.
- "ReAct": tiles "Thought" (`llm`) → "Action" (`tool`) → "Observation" (`file`) → back to Thought.

> Chain of thought: ask the model to reason step by step before answering. Simple, and it helps most on maths, logic and multi-part questions. Many current models do this on their own — often called thinking or reasoning modes — and you can give them a bigger thinking budget for harder problems.
> Self-consistency: sample several independent chains of reasoning and take the most common answer. Errors in one chain rarely repeat in all of them.
> Tree of thoughts: instead of one line of reasoning, explore several branches, score each partial solution, and continue only the promising ones — like a chess player considering moves.
> And ReAct — reasoning and acting: the model alternates a thought, an action such as a tool call, and an observation of the result. It's the reasoning engine inside most agents, joining chapter five's tools to chapter six's planning.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `react.py`, all code lines. `code_steps` [4, 8, 11, 13, 14], on "writes a thought and an action, then stops", "Our code runs the action", "The model continues", "the whole trace is readable", "native tool calling". `code_result` columns ["step", "text"], rows [["Thought", "Need the total after discount"], ["Action", "calculate(560 × 0.85)"], ["Observation", "476"], ["Answer", "Not free — add $24"]].
- `source` "Simplified for clarity" while the code is up.

```python
PROMPT = """Answer the question. Use this format, repeating as needed:
Thought: what you need to find out next
Action: tool_name(arguments)
When you know the answer, write: Answer: ..."""

def react(question, max_steps=6):
    trace = f"{PROMPT}\nQuestion: {question}\n"
    for _ in range(max_steps):
        step = llm(trace, stop=["Observation:"])
        trace += step
        if "Answer:" in step:
            return step.split("Answer:")[1].strip()
        trace += f"Observation: {run_action(step)}\n"     # e.g. a calculator
    return "I couldn't work this out — passing to a colleague."
```

> The model writes a thought and an action, then stops. Our code runs the action — here a calculator — and appends the observation. The model continues from there. The exact arithmetic comes from a tool, the reasoning from the model, and the whole trace is readable. Today, the native tool calling from chapter five usually replaces this text format, but the loop is the same.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of four tiles, one step each: "Plan-and-solve" (`file`), "Debate + judge" (`agent`), "Program-aided" (`function`), "Reflection" (`evaluation`).

> Plan-and-solve writes a plan before the reasoning. Debate has two agents argue opposite sides while a third judges. Program-aided reasoning has the model write a small program and runs it — excellent for anything with numbers or dates. And reflection, from chapter four, is reasoning about your own reasoning.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "A page of reasoning for opening hours" with `resolve: wrong`; right tile "Direct answer" with `resolve: right`.
- `step-list` "Match effort to question", "Check with tools", "Show answers, not thoughts", on the warnings.

> More reasoning means more tokens and more delay, so match the effort to the question: simple lookups don't need it. A long, confident chain of thought can still be wrong — and the written reasoning isn't always what really drove the answer — so check results with tools and tests where you can. And don't show raw reasoning to customers; show the answer and, where useful, a short explanation.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram` of two groups "Reason: maths, logic, decisions" and "Answer directly: lookups".
- Q2: `diagram` with `shape: brick`, bottom-up: "Thinking model", "Tools", "Voting", "ReAct loop".
- Q3: `diagram`: `file` tile "Reasoning text" with `callout` "a view, not a guarantee", and a `evaluation` tile "Check the result".
- Each question as a small text title at the top (≤ 6 words).

> "Should I always ask for step-by-step reasoning?" No. For simple lookups it adds cost and delay without helping. Use it for maths, logic, multi-step decisions and anything the model gets wrong when it answers quickly.
> "Are reasoning models a replacement for these techniques?" They build chain of thought in, but the other ideas still apply: tools for exact work, voting for reliability, and ReAct-style loops for acting in the world.
> "Can I trust the written reasoning?" Treat it as a helpful view, not a guarantee. Check the conclusion with tools and tests; don't rely on the reasoning text alone.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Reason only where needed", "Tools for exact parts", "Vote when errors are costly", "Cap steps", "Show answers, not raw thoughts", `step_times` on each sentence, `highlight_current` true.

> The reasoning checklist. Step-by-step reasoning is used where it measurably helps. Exact work — maths, dates, lookups — goes to tools. Costly decisions use several samples and a vote. Reasoning loops have a step limit. And customers see clear answers, not raw thinking.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Step by step when needed", "Sample and vote", "Tools for exact parts", on the three takeaways.
- A text title "Next: Guardrails and Safety" for the last 4 seconds.

> Think step by step when the problem needs it. Sample and vote when it matters. Let tools do the exact parts, and spend reasoning where it pays.
> Next: keeping Shopmate safe from bad inputs — and from its own bad outputs.

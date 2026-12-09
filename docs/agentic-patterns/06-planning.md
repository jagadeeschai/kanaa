# Chapter 6 — Planning

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "6 · Planning", on the first line.
- `diagram`, style `chalkboard`: tiles "Book replacement", "Check stock: 0", "Cancel" joined by edges in that order, one step each; "Book replacement" gets `resolve: wrong`, `resolve_note` "should have checked first".

> "My laptop arrived cracked. Replace it, but if you can't get one to me by Friday, refund me and suggest something similar in stock." That's six or seven steps with conditions. Left to pick one tool at a time, Shopmate books a replacement, then discovers there's no stock, then cancels.
> Good workers think before they act. So can agents.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`: the tool loop from chapter 5 in miniature (`llm` ⇄ `tool`, `both` true), with a `callout` "decides one step at a time".
- Then a `step-list` "Repeats work", "Wrong order", "Forgets the goal", on "it wanders".

> The tool loop from the last chapter is reactive. At each turn the model picks the next action based on what it sees. That's fine for two or three steps. For longer tasks it wanders: it repeats work, does things in the wrong order, and forgets the goal halfway through.
> Planning separates deciding what to do from doing it.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`: step 0 `orchestrator` tile "Planner"; step 1 a `file` tile "Plan: 1…5"; step 2 an `agent` tile "Executor"; step 3 a `table` tile "Results"; step 4 an elbow edge "surprise? re-plan" from Results back to Planner (amber). On "A planner reads the goal", "writes a plan", "An executor works through", "compare what happened", "we go back to the planner". `focus_dim` 0.45.
- On "they're readable", a `human-review` tile "Owner reads the plan" (amber) appears beside the plan.

> A planner reads the goal and writes a plan: an ordered list of steps, each with a purpose and, where useful, the tool it will use. An executor works through the steps. After each one, we compare what happened with what the plan expected.
> If reality matches, continue. If not — stock is zero, the courier can't make Friday — we go back to the planner with the new facts and ask for a revised plan. That re-planning is what separates a real planning agent from a script. A plan is a guess about the future; it should change when the future turns out differently.
> Plans have one more benefit: they're readable. A person can look at the plan before anything happens and say "yes" or "not step four".

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `planner.py`, all code lines. `code_steps` [3, 7, 10, 12], on "The first plan", "Step two returns", "so we re-plan", "everything done so far". `code_result` columns ["plan", "steps"], rows [["first", "check order → check stock → replace → email"], ["revised", "refund → find similar → email"]].
- `source` "Simplified for clarity" while the code is up.

```python
def solve(goal):
    plan = llm_json(f"Goal: {goal}\nTools: {tool_list()}\n"
                    "Return a list of steps: {tool, args, why}.")
    done = []
    while plan:
        step = plan.pop(0)
        result = run_tool(step["tool"], step["args"])
        done.append((step, result))
        if not looks_as_expected(step, result):
            plan = llm_json(f"Goal: {goal}\nDone so far: {done}\n"
                            "Something changed. Return the remaining steps.")
    return llm(f"Summarise for the customer: {done}")
```

> The first plan: check order, check stock of the same model, check delivery date, create replacement, email the customer. Step two returns "stock: zero". That's not what the plan expected, so we re-plan with everything done so far: now it's refund the order, find similar laptops in stock, email a refund confirmation with three suggestions.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of three tiles, one step each: "Plan, then execute" (`file`), "Think–act–observe (ReAct)" (`sync`), "Goals → sub-goals" (`orchestrator`).
- Last step: a `guardrail` tile "Check the plan before running", on "can be checked before they run".

> Planning ranges from strict to fluid. Plan-then-execute writes the whole plan up front: predictable, easy to review. Interleaved planning, often called ReAct, thinks a step, acts, observes, and thinks again — flexible, but harder to predict; we'll look at it closely in chapter seventeen. Hierarchical planning breaks a big goal into sub-goals, each with its own small plan — useful when tasks run for hours.
> A plan doesn't have to be free text. Plans as structured data, or even as code, can be checked before they run: does every step use a real tool? Is there a refund without an approval step?

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "12-step plan, followed after step 2 failed" with `resolve: wrong`; right tile "re-plan on surprise" with `resolve: right`.
- `step-list` "Re-plan when it breaks", "Not after every step", "Keep plans short", "Fixed chains for known work", on the four warnings.

> The classic failure is following a plan after it's become wrong — always observe and re-plan. The opposite failure is re-planning after every step, which is slow and costly; re-plan when results surprise you. Keep plans short; long plans compound errors. And for simple, known workflows, a fixed chain from chapter one is cheaper and more reliable than a plan the model invents each time.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: a large `llm` tile "Planner" and a small `llm` tile "Executor".
- Q2: `diagram`, wrong / right: "Sort out the refund" (`resolve: wrong`) vs "Refund 4417, expect a refund ID" (`resolve: right`).
- Q3: `diagram`: Plan → `human-review` tile "Approve" (amber) → Execute.
- Each question as a small text title at the top (≤ 6 words).

> "Should the planner and the executor be the same model?" They can be. Some teams use a stronger model to plan and a cheaper one to execute each step, since planning is where judgement matters most.
> "How detailed should a plan be?" Detailed enough that each step is one action with a clear expected result. "Sort out the refund" is too vague; "issue refund for order 4417, expect a refund ID" can be checked.
> "Should a person see the plan?" For anything with real consequences, yes. A plan is the cheapest point to catch a mistake — before anything has happened.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Steps with expected results", "Only real tools in the plan", "Check each result", "Re-plan on surprises", "Show the plan for risky tasks", `step_times` on each sentence, `highlight_current` true.

> The planning checklist. Each step names one action and the result you expect. The plan only uses tools that exist — check it in code before running. Every result is compared with its expectation. Surprises trigger a re-plan, not blind continuation. And plans for risky tasks are shown to a person first.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Decide before acting", "Check against expectations", "Re-plan when it disagrees", on the three takeaways.
- A text title "Next: Multi-Agent Collaboration" for the last 4 seconds.

> Decide before acting. Check results against expectations. Re-plan when the world disagrees.
> Next: some jobs are too broad for one agent. Shopmate gets a team.

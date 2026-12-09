# Chapter 21 — Exploration and Discovery (and the whole of Shopmate)

Target length: 8:00. The finale: the pattern itself, then the whole series assembled.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "21 · Exploration and Discovery", on the first line.
- `diagram`, style `chalkboard`: a `user` tile "Why did X200 returns double?" and an `agent` tile with a dashed edge into a big empty dashed group "Unknown".

> The shop owner asks Shopmate a question with no known answer: "Why did returns of the X200 double this month?" There's no manual for that, no single tool, no plan to follow. Shopmate has to go looking.
> The last pattern is about agents that explore.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, compare in two steps: left three tiles in a neat row "Known path"; right a dashed group "Fog" with several faint tiles and dashed edges.

> Most patterns so far assume we know roughly what to do. Exploration is for open questions — research, investigation, finding new options — where the right path is unknown. Following one plan could miss the answer entirely. The agent has to generate ideas, test them, and follow the evidence.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, the loop: step 0 four `file` tiles "Hypotheses: batch · photo · courier · price"; step 1 `tool` "Test each"; step 2 `table` "Evidence"; step 3 `evaluation` "Keep, drop or refine" with an elbow edge back to Hypotheses; step 4 a `file` tile "Findings report". Steps on the matching sentences. `focus_dim` 0.45.

> An exploring agent works like a scientist. It proposes several explanations: a faulty batch, a misleading product photo, a courier damaging parcels, a competitor's price cut. For each, it gathers evidence with its tools: return reasons, batch numbers, reviews, delivery records.
> Explanations the evidence rules out are dropped. Promising ones are explored further, generating sharper hypotheses. The loop balances exploring new ideas against digging into the best one so far — and it stops at a budget or when the evidence is strong, with a report that shows its working.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `investigate.py`, all code lines. `code_steps` [2, 6, 7, 10, 12], on "Five explanations to start", "each researched in parallel", "A judge scores", "refined into sharper questions", "findings report". `code_result` columns ["hypothesis", "support", "status"], rows [["Batch B-07 faulty", "0.93", "supported"], ["Misleading photo", "0.31", "weak"], ["Courier damage", "0.08", "ruled out"], ["Competitor price cut", "0.05", "ruled out"]].
- `callout` "asks a person first" (amber) on "asks a person before doing it".
- `source` "Simplified for clarity" while the code is up.

```python
def investigate(question, rounds=4):
    ideas = llm_json(f"List 5 distinct possible explanations for: {question}")
    findings = []
    for _ in range(rounds):
        for idea in ideas:
            evidence = research_agent.run(f"Find data for or against: {idea}")
            findings.append(judge_llm_json(idea, evidence))   # support 0-1 + why
        best = top(findings, n=2)
        if best[0]["support"] > 0.9:
            break
        ideas = llm_json(f"Given {best}, propose sharper explanations to test.")
    return llm(f"Write a findings report with evidence for each claim:\n{findings}")
```

> Five explanations to start, each researched in parallel by a research agent. A judge scores how well the evidence supports each. The two best are refined into sharper questions, and the loop continues until one is clearly supported. The answer: seventy-one percent of returns come from one manufacturing batch. Shopmate recommends pausing that batch — and, by chapter thirteen's rules, asks a person before doing it.

## 4. Shopmate, assembled
Build:
- `chapter-card`, card_mode `corner`, "Shopmate, assembled".
- The climax. One `diagram` with `shape: brick` built over two diagrams (12 nodes and 8 steps each at most):
- Diagram A, "A message arrives" (bottom-up bricks, `badge` = chapter number): "Guardrails 18", "Prioritise 20", "Route 2", "Team 7", "Right-size 16", "Memory 8", "Retrieve 14", "Plan 6", "Reason 17", "Tools 5", "MCP 10", "A2A 15" — steps grouped so each lands on its name.
- Diagram B, "Doing it well" (bottom-up bricks on top of a tile "Shopmate"): "Chains 1", "Parallel 3", "Reflect 4", "Approve 13", "Recover 12", "Goals 11", "Evaluate 19", "Learn 9", "Explore 21".
- On "Twenty-one patterns. One dependable agent." both stay on screen side by side with `focus_release`.

> Let's look back at what we've built.
> A message arrives. Guardrails screen it — chapter eighteen. Prioritisation places it in the queue — twenty. A router decides what kind of request it is — two — and sends it to a specialist agent on the team — seven — chosen by cost and difficulty — sixteen.
> The specialist recalls what it knows about this customer — eight — retrieves facts from the manuals — fourteen — and makes a plan — six — reasoning step by step where it needs to — seventeen. It acts through tools — five — plugged in over MCP — ten — and talks to the courier's agent over A2A — fifteen. Simple jobs run as chains — one — independent lookups in parallel — three.
> Before replying, it checks its own draft — four. Risky actions wait for a person — thirteen. Failures are retried, fixed or undone — twelve. Long tasks are tracked against goals and budgets — eleven. Every run is traced and evaluated — nineteen — and the lessons feed back in — nine. And when a question has no known answer, it explores — twenty-one.
> Twenty-one patterns. One dependable agent.

## 5. Choosing patterns
Build:
- `chapter-card`, card_mode `corner`, "Choosing patterns".
- `diagram` with `shape: puzzle`: slots "Must be fast", "Handles money", "Open question"; pieces "Parallel", "Human approval", "Exploration" lock in one step each; a piece "Multi-agent team" slides into "Must be fast" with `resolve: wrong`, `resolve_note` "not needed".

> You don't need all twenty-one. Start with the simplest thing that works — often one model call with good tools. Add a pattern only when you can name the problem it solves, and measure that it helped. Every pattern adds cost and complexity; the best agents use few, well.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`, wrong / right: "Steps known → plan" and "Steps unknown → explore".
- Q2: `step-list` "A budget", "A standard of evidence".
- Q3: `diagram`: `file` tile "Finding" with tiles "source", "numbers", and `human-review` "check before acting".
- Each question as a small text title at the top (≤ 6 words).

> "When should an agent explore instead of plan?" When you can't write down the steps in advance — research, investigation, open questions. When you can, a plan is cheaper and more predictable.
> "How do I stop exploration from running forever?" The same way as chapter eleven: a budget, and a clear standard of evidence for when to stop.
> "Can I trust what it discovers?" Trust the evidence, not the story. Ask for findings with sources and numbers, and check the important ones before acting.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Several hypotheses", "Evidence for each", "Drop what's disproved", "Budget and stop rule", "Report with sources", `step_times` on each sentence, `highlight_current` true.

> The exploration checklist. Start with several different explanations, not one. Gather evidence for and against each. Drop what the evidence rules out. Stop at a budget or a clear result. And report every finding with its evidence, so people can check before they act.

## 8. Close
Build:
- `chapter-card`, card_mode `corner`, "Close".
- `step-list` "Checkable pieces", "Model reasons, code acts", "Ground in real data", "Limits and people at risk", "Measure everything", on the five lessons.
- A text title "Agentic Design Patterns — thanks for watching" for the last 4 seconds.

> If you remember five things from this series: break work into checkable pieces. Let the model reason and your code act. Ground answers in real data. Put limits and people where the risk is. And measure everything.
> Thanks for building Shopmate with us.

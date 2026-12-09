# Chapter 7 — Multi-Agent Collaboration

Target length: 7:30.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "7 · Multi-Agent Collaboration", on the first line.
- `diagram`, style `chalkboard`: one `agent` tile "One agent" with four tiles around it — "Catalogue" (`database`), "Calculator" (`function`), "Writing" (`file`), "Email" (`mail`) — one step each; on "it juggles badly" the agent gets `resolve: wrong`, `resolve_note` "too much at once".

> The shop wants a weekly newsletter: this week's best deals, honest reviews, stock checks, and a friendly tone. Give it all to one agent with thirty tools and a five-page prompt, and it juggles badly.
> People solve big jobs with teams of specialists. Agents can too.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, style `cards`: one `agent` tile with eight `tool` tiles packed around it, one step for all, then a `callout` "Too many tools · too many rules · one context window".

> A single agent doing everything has a crowded context: every tool, every instruction, every intermediate result. It picks the wrong tool more often, mixes up roles — the reviewer starts selling — and one long conversation becomes hard to debug.
> Splitting the work across agents gives each one a clear role, a short prompt, a few tools and a clean context.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram` with `shape: brick`, listed bottom-up: "Researcher" (teal), "Writer" (teal), "Editor" (teal) as the bottom row, one step each on their names; then "Orchestrator" (`orchestrator`) on top, on "an orchestrator, or supervisor". Edges "brief" down and "result" up. `focus_dim` 0.45.
- On "Hand-offs", a `callout` "brief down, structured result up" at the edges.

> A multi-agent system has three design questions.
> Roles: who are the agents, and what does each one own? Here, a researcher finds deals and checks stock, a writer drafts the newsletter, an editor checks accuracy and tone.
> Structure: who talks to whom? The most common shape is an orchestrator, or supervisor: one agent breaks the job down, hands tasks to workers, and assembles their results. Workers don't talk to each other directly. It's simple to reason about and easy to debug.
> Hand-offs: what passes between agents? Not whole conversations — a clear brief going down and a structured result coming up. "Find five laptop deals over fifteen percent, in stock, return a list." The cleaner the hand-off, the better the team.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `newsletter.py`, all code lines. `code_steps` [3, 6, 7, 11, 13], on "Each agent is just a role", "The researcher", "The writer has no tools", "the editor", "needs_human". `focus_dim` 0.45.
- `callout` "writer has no tools" at the writer line.
- `source` "Simplified for clarity" while the code is up.

```python
researcher = Agent("Find deals. Verify stock and price.", tools=[search, stock, price])
writer     = Agent("Write friendly, accurate newsletter copy.", tools=[])
editor     = Agent("Check every price and claim against the facts.", tools=[price])

def newsletter(week):
    deals = researcher.run(f"Top 5 deals for {week}, >15% off, in stock. JSON list.")
    draft = writer.run(f"Newsletter from these deals:\n{deals}")
    for _ in range(2):
        review = editor.run(f"Facts:\n{deals}\nDraft:\n{draft}\nReturn ok or fixes.")
        if review.ok:
            return draft
        draft = writer.run(f"Apply fixes: {review.fixes}\n\n{draft}")
    return needs_human(draft, review)
```

> Each agent is just a role, a prompt and its own small set of tools. The writer has no tools at all — it can't accidentally change a price. The orchestrator here is plain code, which is often the best orchestrator: predictable and cheap. Writer and editor form the reflection loop from chapter four, now as two agents.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` with four `diagram_groups`, one step each: "Supervisor" (one tile above three), "Pipeline" (three tiles in a row), "Hierarchy" (a tile above two tiles above four), "Group chat" (four tiles all connected, `both` edges).

> Teams come in a few shapes. A supervisor, like ours. A pipeline, where each agent hands to the next — a chain of agents. A hierarchy, where supervisors manage other supervisors for very large tasks. And a group chat, where agents share one conversation and take turns — flexible for brainstorming, but noisy and hard to control.
> The orchestrator can be code or a model. A model orchestrator can adapt the task list — chapter six's planning — at the price of predictability. And when agents come from different teams or companies, they need a shared protocol to talk — that's chapter fifteen.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left a group of eight `agent` tiles in a circle with `resolve: wrong`, `resolve_note` "nobody owns the answer"; right three agents under one supervisor with `resolve: right`.
- `step-list` "More agents, more cost", "Cap the rounds", "Structured results", "One owner", on the four warnings.

> More agents means more calls, more cost and more places to fail. Agents can loop, politely handing a task back and forth forever — cap the rounds. Information gets lost at hand-offs, so make results structured. And responsibility blurs: always have one agent, or one piece of code, that owns the final answer.
> Start with one agent and good tools. Split only when the prompt or the tool list becomes too crowded to work well.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: three `agent` tiles all with the same `llm` icon underneath, labelled "Same model, different roles".
- Q2: `diagram`: three agents around a `database` tile "Shared scratchpad", `flow` edges in.
- Q3: `diagram`: a `table` tile "Hand-off log: who · asked · got".
- Each question as a small text title at the top (≤ 6 words).

> "Do the agents need different models?" Not necessarily. Most of the benefit comes from different roles, prompts and tools. Use different models only where a role clearly needs more or less capability.
> "How do agents share information?" Through the orchestrator, or through a shared store — a scratchpad all agents can read. Avoid passing entire conversations; pass briefs and results.
> "How do I debug a team?" Log every hand-off: who asked whom for what, and what came back. Most multi-agent bugs are visible right there — a vague brief, or a result in the wrong shape.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "One sentence per role", "Minimal tools per agent", "Structured hand-offs", "Round limits", "Log every hand-off", `step_times` on each sentence, `highlight_current` true.

> The team checklist. Each agent's role fits in one sentence. Each has only the tools that role needs. Hand-offs are structured: a clear brief down, a typed result up. Loops between agents have a round limit. And every hand-off is logged, so you can see exactly where the team went wrong.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Clear roles, few tools", "Clean hand-offs", "One owner", on the three takeaways.
- A text title "Next: Memory Management" for the last 4 seconds.

> Clear roles, few tools each. Clean, structured hand-offs. One owner of the final answer.
> Next: Shopmate forgets every customer the moment the chat ends. Let's fix memory.

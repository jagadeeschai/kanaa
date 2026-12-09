# Chapter 15 — Inter-Agent Communication (A2A)

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "15 · Inter-Agent Communication", on the first line.
- `diagram`, style `chalkboard`: an `agent` tile "Shopmate" and an `agent` tile "Courier agent" with a `firewall` tile "?" between them, one step each.

> The courier company now has its own agent. It can reschedule deliveries, handle damage claims and negotiate pickup slots. Shopmate wants to work with it. But it was built by another team, on another framework, in another company. How do two agents that have never met work together?

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, compare in two steps: left `agent` → `tool` labelled "call this function"; right `agent` → `agent` labelled "here's a goal, keep me updated", on "you give it a goal".

> In chapter ten, MCP connected an agent to tools: precise functions with fixed inputs. But the courier's agent isn't a function. You don't call it; you give it a goal — "rebook this pickup, the customer's free after four" — and it decides how, may take hours, may come back with a question, and reports progress.
> Agents inside one system, like our team in chapter seven, can share code. Agents across companies need a shared protocol.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`: step 0 a `file` tile "Agent Card: skills · address · sign-in" beside the courier agent; step 1 an edge "reads card" from Shopmate; step 2 an edge "Task" from Shopmate to the courier; steps 3–5 tiles "working", "input-required" (amber), "completed" in a row under the courier; step 6 a tile "Artifacts" with an edge back to Shopmate. Steps on "Agent Card", "Work happens as tasks", "working", "needing more input", "completed", "results come back as artifacts". `focus_dim` 0.45.

> The Agent2Agent protocol, A2A, was introduced by Google in 2025 and is now an open project at the Linux Foundation. It covers how agents find each other and work together.
> Discovery: each agent publishes an Agent Card — a small document saying who it is, what skills it offers, where to reach it, and how to sign in.
> Work happens as tasks. Shopmate sends a task with a message. The courier agent works on it, and the task moves through states: working, needing more input, completed or failed. Along the way, both sides exchange messages, and the results come back as artifacts — a new pickup slot, a claim reference.
> Crucially, neither side sees inside the other. Each keeps its own tools, memory and prompts private.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `a2a_client.py`, all code lines. `code_steps` [2, 5, 8, 12], on "reads the courier's card", "sends the task as plain language", "asks which address", "When it's done". `code_result` columns ["state", "message"], rows [["working", "—"], ["input-required", "Which address?"], ["completed", "Pickup Thu 16:00–18:00"]].
- `source` "Simplified for clarity — not the exact SDK" while the code is up.

```python
card = a2a.fetch_card("https://courier.example/.well-known/agent-card.json")
courier = a2a.Client(card, auth=COURIER_TOKEN)

task = courier.send("Rebook pickup for parcel TR-88213. "
                    "Customer is free after 16:00 this Thursday.")
for update in courier.watch(task.id):
    if update.state == "input-required":
        courier.reply(task.id, answer_from_order(update.message))
    elif update.state in ("completed", "failed"):
        break

pickup = update.artifacts[0] if update.state == "completed" else None
```

> Shopmate reads the courier's card, sends the task as plain language, and watches its progress. When the courier agent asks which address, Shopmate answers from the order record. When it's done, the result is an artifact Shopmate can use: Thursday, four to six.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram`: Shopmate `agent` —MCP→ its `tool` tiles; Shopmate —A2A→ courier `agent`; courier —MCP→ its own `tool` tiles. Three steps.

> MCP and A2A fit together: MCP is how an agent reaches its tools; A2A is how agents reach each other. Long tasks can use streaming updates or notifications instead of polling. And the same protocol works inside one company, letting teams build agents independently that still cooperate.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "Trust any agent with a card" with `resolve: wrong`; right tile "Allow-list · sign-in · limits" with `resolve: right`.
- `step-list` "Authenticate both ways", "Send minimum data", "Verify what comes back", "Timeouts", on the warnings.

> Another company's agent is untrusted input. Authenticate both ways, limit what you'll send it — never more customer data than the task needs — and treat what it says back as a claim to verify, not a fact. Set timeouts: a task stuck in "working" for a day needs a fallback. And if both agents are yours, in one codebase, a direct function call is simpler.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`, wrong / right: "API: immediate answer" vs "A2A: tasks over time".
- Q2: `diagram`: two `agent` tiles built on different stacks, one `network` tile "A2A" between them.
- Q3: `file` tile "Agent Card" with four small tiles "skills", "inputs", "sign-in", "address".
- Each question as a small text title at the top (≤ 6 words).

> "Isn't A2A just an API?" It's built on familiar web standards, but it's designed for agent work: tasks that take time, need back-and-forth, and produce results in stages. A normal API call expects an immediate answer.
> "Do both agents need the same framework?" No. That's the point of the protocol — each side can be built any way, as long as it speaks A2A.
> "What should go in an Agent Card?" Enough for another agent to decide whether to use you, and how: what skills you offer, what inputs you accept, how to authenticate, and where to send tasks.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Publish a clear Agent Card", "Authenticate both ways", "Share minimum data", "Timeouts on every task", "Verify what comes back", `step_times` on each sentence, `highlight_current` true.

> The A2A checklist. Your Agent Card clearly states your skills and how to reach you. Both sides authenticate. You share only the data each task needs. Every task has a timeout and a fallback. And results from other agents are verified before you act on them or pass them to customers.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Cards to find each other", "Tasks, states, artifacts", "Verify other agents", on the three takeaways.
- A text title "Next: Resource-Aware Optimization" for the last 4 seconds.

> Agents find each other with cards, and work through tasks with states and artifacts. Keep each side's insides private. Verify what other agents tell you.
> Next: all of this costs money and time. Let's spend it wisely.

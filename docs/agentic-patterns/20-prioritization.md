# Chapter 20 — Prioritization

Target length: 6:30.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "20 · Prioritization", on the first line.
- `diagram`, style `chalkboard`: a `queue` tile "200 tickets"; tile "#1: mouse colours" at the top; tile "#187: charged three times" at the bottom with `resolve: wrong`, `resolve_note` "waited 90 min".

> It's the big sale. Two hundred messages arrive in an hour. Shopmate works through them in order: a question about mouse colours, then another, then another. Ticket one-eighty-seven — "I've been charged three times" — waits ninety minutes.
> An agent with more work than time has to decide what comes first.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`: five equal tiles in a row labelled "first in, first out" (`queue`).

> First come, first served treats every task as equally important. Real work isn't like that. Some tasks are urgent, some valuable, some quick, and some block others. Agents that juggle many tasks — or one big task with many parts — need a way to rank them, and to re-rank as things change.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`: step 0 tiles "Tickets" → step 1 `evaluation` "Score: urgency · impact · effort · dependencies" → step 2 `queue` "Sorted queue" → step 3 two `agent` tiles pulling from the top → step 4 an elbow edge "new info → re-score" back to the score. `focus_dim` 0.45.

> Prioritisation needs explicit criteria. For Shopmate: urgency — is money or safety at stake right now? Impact — how many people or how much revenue does it affect? Effort — can it be done in seconds? And dependencies — does anything else wait on it?
> Each task gets a score from those criteria. Rules in code handle the clear cases — a duplicate charge always goes first — and a model can assess the fuzzy ones, like how upset a customer sounds.
> Then the agent works from the top, and re-scores when new information arrives: a second message from the same customer, a deadline approaching, a task that's been waiting too long.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `priority.py`, all code lines. `code_steps` [3, 5, 6, 7, 9], on "Payment problems jump straight to the top", "rated by a small model", "Waiting time adds points", "Quick answers get a small boost", "sorted". `code_result` columns ["ticket", "score", "why"], rows [["Charged three times", "100", "payment"], ["Laptop not working, day 2", "71", "urgent, frustrated"], ["Mouse colours?", "24", "quick"]].
- `source` "Simplified for clarity" while the code is up.

```python
def score(ticket):
    if ticket.mentions_payment_problem:          # hard rule: money first
        return 100
    a = small_llm_json(f"Rate 0-10: urgency, impact, frustration. JSON.\n{ticket.text}")
    waited = minutes_since(ticket.created) / 10          # nobody waits forever
    quick = 5 if ticket.kind in QUICK_ANSWERS else 0     # clear easy wins
    return 4*a["urgency"] + 3*a["impact"] + 2*a["frustration"] + waited + quick

queue = sorted(open_tickets(), key=score, reverse=True)
```

> Payment problems jump straight to the top by rule. Everything else is rated by a small model on urgency, impact and frustration, weighted by what the shop cares about most. Waiting time adds points, so no one is stuck at the bottom forever. Quick answers get a small boost — clearing them fast makes the queue shorter for everyone.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of four tiles in a 2 × 2: "Urgent + important", "Important", "Urgent", "Neither", one step each.
- Then `diagram`: one tile with edges to three tiles it unblocks, on "the step that unblocks the most".

> The same idea works inside one task: when planning, do the step that unblocks the most other steps first, or the riskiest step early, so you find problems while there's time. Agents in a team can share one priority queue. And priorities can change mid-task: an agent writing a weekly report should pause when a customer's payment fails.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "Everything: high" with `resolve: wrong`; right tile "A spread, with reasons" with `resolve: right`.
- `step-list` "Waiting raises priority", "Rate content, not capitals", "Log the reasons", on the warnings.

> If everything is high priority, nothing is. Low-scored work can wait forever unless waiting time raises it. Customers can game the scoring by writing "URGENT" — rate the content, not the capital letters. And log why each task was ranked, so people can check the agent's judgement.
> If your agent only ever does one thing at a time, on demand, you don't need any of this.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram` of two groups "Model: how upset" and "Code: payment first".
- Q2: `step-list` "New message", "Deadline", "Long wait".
- Q3: `diagram`: `queue` tile beside a tile "Who waits longest?" (`dashboard`).
- Each question as a small text title at the top (≤ 6 words).

> "Should a model decide priorities?" For the fuzzy parts — how urgent or upset a message sounds — a model helps. For the rules that must always hold, like payment problems first, use code.
> "How often should I re-score?" When something changes: a new message, a deadline, a long wait. Re-scoring everything every second is wasteful; re-scoring on events is enough.
> "What about fairness?" Make waiting time count, so low-priority work rises over time, and check regularly who waits longest. If one kind of customer always waits, your scoring needs fixing.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Written criteria", "Rules for must-do-first", "Waiting time adds score", "Re-score on events", "Log the reasons", `step_times` on each sentence, `highlight_current` true.

> The prioritisation checklist. The criteria are written down and weighted. Must-do-first cases are rules in code. Waiting raises a task's score. Scores are refreshed when something changes. And every ranking is logged with its reason, so people can check and correct it.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Explicit criteria", "Re-score on change", "No one waits forever", on the takeaways.
- A text title "Next: Exploration and Discovery — the finale" for the last 4 seconds.

> Explicit criteria, rules for the clear cases, re-score as things change, and no one waits forever.
> Next, in the final chapter: agents that explore — and Shopmate, put together.

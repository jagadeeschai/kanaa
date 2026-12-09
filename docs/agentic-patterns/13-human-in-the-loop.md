# Chapter 13 — Human-in-the-Loop

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "13 · Human-in-the-Loop", on the first line.
- `diagram`, style `chalkboard`, wrong / wrong: left tile "Asks about everything" (`human-review`, `resolve: wrong`, note "nobody uses it"); right tile "Asks about nothing: $2,000 refund" (`agent`, `resolve: wrong`, note "scammer paid").

> Ask for approval on everything, and nobody uses your agent. Ask for nothing, and one day it refunds two thousand dollars to a scammer.
> Human-in-the-loop is about choosing the right moments for a person to step in.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram` of five tiles in a row from "Fully manual" (`user`, amber) to "Fully autonomous" (`agent`, teal), the middle one "The right balance" lighting last.

> Agents are useful because they act on their own. But they make mistakes, they can be tricked, and some decisions carry money, legal or emotional weight that a business wants a person to own.
> The question isn't whether to involve humans. It's where, how, and how often — so people stay in control without becoming a bottleneck.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`: step 0 `agent` tile "Action"; step 1 `guardrail` tile "Risk check (code)"; step 2 edge "low risk" to a tile "Act"; step 3 edge "high risk" to a `human-review` tile "Approval queue" (amber); step 4 edges "approve / edit / reject"; step 5 a dashed edge "unsure? ask" from the agent to a `user` tile. Steps on the matching sentences. `focus_dim` 0.45, `focus_release` true.

> There are three main touch points. Approval: before a risky action — a large refund, an email to all customers, deleting data — the agent pauses and asks. Clarification: when the agent isn't sure what the user meant, it asks rather than guessing. And review: a person checks a sample of finished work after the fact.
> Decide what's risky with rules in code: amount, type of action, how reversible it is, how confident the agent is. When the agent asks, it should give the person everything needed to decide in seconds: what it wants to do, why, and what happens if they say no.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `approvals.py`, all code lines. `code_steps` [3, 7, 9, 12], on "Risk rules live in code", "pauses and creates an approval card", "reject with a note", "approve, edit".
- A `callout` styled amber with text "Refund $640 · order 5521 · arrived damaged" as the approval card, on "an approval card".
- `source` "Simplified for clarity" while the code is up.

```python
RISKY = {"refund": lambda a: a["amount"] > 200,
         "email_all_customers": lambda a: True,
         "delete_account": lambda a: True}

def act(tool, args, reason):
    if RISKY.get(tool, lambda a: False)(args):
        decision = approvals.ask(tool=tool, args=args, reason=reason,
                                 timeout_hours=4)       # agent waits here
        if decision.rejected:
            return f"Not done: {decision.note}"
        args = decision.edited_args or args
    return REGISTRY[tool](**args)
```

> Risk rules live in code, not in the prompt, so the model can't talk its way past them. A refund over two hundred dollars pauses and creates an approval card. The person can approve, edit the amount, or reject with a note — and that note goes back to the agent, so it can tell the customer what happens next.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of three tiles, one step each: "Before: approve", "During: take over", "After: review a sample" (all `human-review`, amber).
- Then `diagram`, bottom-up bricks: "Approve every refund", "Only above $500", "Trust grows with the record".

> Some systems let a person take over a conversation mid-way and hand it back. Others review afterwards: a random ten percent of replies, plus every one a customer complained about. And autonomy can grow with trust: start by approving every refund, then only above five hundred, as the agent's record proves itself.
> Human decisions are also the best training data you have — they feed the learning loop from chapter nine.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "Approve action?" with `resolve: wrong`, `resolve_note` "no context"; right tile "Refund $640 · why · if no" with `resolve: right`.
- `step-list` "Too many → rubber stamps", "Give full context", "Timeout + safe default", "Rules in code", on the warnings.

> Too many approvals train people to click "approve" without reading — which is worse than no approval at all. Vague requests waste the reviewer's time. Agents that wait need a timeout and a safe default. And an approval only protects you if the risk rules are enforced in code, outside the model.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: a `diagram` of a big teal tile "Agent: most" and a small amber tile "Person: what matters".
- Q2: `diagram`: "No answer in 4 h" → "Don't act, tell the customer" (`resolve: right`).
- Q3: `diagram`: router tile with edges "refunds → support lead" and "shop-wide email → owner".
- Each question as a small text title at the top (≤ 6 words).

> "Doesn't asking a human defeat the point of an agent?" Not if it's rare. If the agent handles ninety-five percent on its own and asks about the five percent that matter, people save most of their time and keep control of what counts.
> "What if no one answers?" Set a timeout and a safe default: usually, don't act, and tell the customer it's being reviewed.
> "Who should approve?" Someone with the authority and context for that decision — a support lead for refunds, the owner for shop-wide emails. Route approvals like you route requests.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Risk rules in code", "Full context on every request", "Approve, edit or reject", "Timeout with a safe default", "Learn from decisions", `step_times` on each sentence, `highlight_current` true.

> The human-in-the-loop checklist. What needs approval is decided by rules in code. Every request shows the action, the reason and the consequences. People can approve, edit or reject with a note. Waiting has a timeout and a safe default. And every human decision is recorded, to improve the agent and to adjust how much it's trusted.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Ask at the right moments", "Full context", "Rules in code", on the three takeaways.
- A text title "Next: Knowledge Retrieval (RAG)" for the last 4 seconds.

> Ask at the right moments: risky, unsure, or sampled. Give people full context. Enforce the rules in code.
> Next: Shopmate answers from the shop's own manuals — not from memory.

# Chapter 4 — Reflection

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "4 · Reflection", on the first line.
- `diagram`, style `chalkboard`: one `file` tile "Draft reply"; two `tile` nodes appear beside it, "30 days" and "Dear Sir", each `resolve: wrong` with `resolve_note` "policy says 14" and "her name is Priya", on those words.

> Shopmate's first draft says refunds take thirty days. The policy says fourteen. It calls Priya "Sir". A human writer would catch both on a second read. Models can too — if we ask them to.
> Reflection is the pattern of drafting, critiquing and revising.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`: `prompt` tile "Prompt" → `llm` tile → `file` tile "Answer", with the edge labelled "one shot, no second look".
- Then `diagram` of two tiles, "Creating: hard" and "Critiquing: easier" (`evaluation`), on "Critiquing is easier than creating".

> A language model writes left to right, one word at a time. It can't go back and fix the third sentence while writing the tenth. So a single pass carries every slip into the final answer.
> Yet the same model is often good at spotting problems in text that already exists. Critiquing is easier than creating. Reflection puts those two abilities in a loop.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`: step 0 `llm` tile "Generator"; step 1 `file` tile "Draft"; step 2 `evaluation` tile "Critic" with a `file` tile "Checklist" feeding it; step 3 an edge "Feedback" back to Generator (`route: elbow`); step 4 an edge "Approved" to a `user` tile "Customer". Steps on "The generator writes", "The critic reviews", "returns specific feedback", "revises", "until the critic approves". `focus_dim` 0.45.
- `callout` "Specific criteria + real facts" at the Critic, on "Two things make the difference".

> There are two roles. The generator writes a draft. The critic reviews it against clear criteria — is it accurate to the policy, does it answer the question, is the tone right — and returns specific feedback. The generator revises using that feedback. Repeat until the critic approves, or until a fixed number of rounds.
> Two things make the difference between useful reflection and wasted tokens. Specific criteria: "is this good?" produces vague praise; "does every number match the policy below?" produces real checks. And outside facts: a critic that can see the policy, run the code or call a tool finds real errors. A critic that only has its own opinion often just rephrases.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `reflect.py`, all code lines. `code_steps` [3, 6, 9, 12], on "The checklist is concrete", "In round one", "Round two passes", "we escalate it". `code_result` columns ["round", "issues", "fixed"], rows [["1", "30 days → 14; wrong name", "yes"], ["2", "none", "—"]].
- `source` "Simplified for clarity" while the code is up.

```python
CHECKS = """1. Every number matches the POLICY.
2. Uses the customer's name. 3. Answers the actual question.
Return {"ok": bool, "issues": [..]}"""

def reply_with_reflection(email, order, rounds=3):
    draft = llm(f"Reply to:\n{email}\nOrder:\n{order}")
    for _ in range(rounds):
        review = llm_json(f"POLICY:\n{POLICY}\nDRAFT:\n{draft}\n{CHECKS}")
        if review["ok"]:
            return draft
        draft = llm(f"Revise to fix: {review['issues']}\n\n{draft}")
    return escalate(email, draft, review)
```

> The checklist is concrete and the critic sees the actual policy. In round one it finds the thirty-day mistake and the wrong name. Round two passes. If three rounds don't converge, we don't send a doubtful email — we escalate it to a person, with the draft and the open issues attached.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of three tiles one step each: "Self-critique" (`llm`), "Separate critic" (`evaluation`), "Tool critic: tests" (`function`).
- Last step adds a `memory` tile "Lesson stored" with an edge from the critic, on "stores the lesson".

> The critic can be the same model with a different prompt, a different model entirely — often helpful, since models share fewer blind spots with others — or a tool. For code, the best critic is a test suite: run it, and feed the failures back. For facts, a search or a database check.
> Reflection can also run at the end of a whole task, not just one reply: after Shopmate resolves a ticket, it asks "what would I do differently?" and stores the lesson — the start of learning, chapter nine.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left tile "5 rounds of 'make it better'" with `resolve: wrong`; right tile "1 round with a checklist" with `resolve: right`.
- `step-list` "Use where errors matter", "Clear criteria", "Cap the rounds", "Ground the critic", on the four warnings.

> Reflection costs at least double the calls and adds delay, so use it where errors matter — customer-facing replies, code, anything with numbers. Without clear criteria it loops forever, polishing wording. Some critics flip-flop, undoing the last fix; cap the rounds. And a critic can be confidently wrong too — ground it in facts whenever you can.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: `evaluation` tile "Critic" with a `file` tile "Policy" (`resolve: right`) and an empty tile "Nothing to compare" (`resolve: wrong`).
- Q2: `diagram`: Critic reading both "Request" and "Draft" tiles.
- Q3: `step-list` "Round 1: most gain", "Round 2: some", "Round 3+: little" (no chart: there are no real figures).
- Each question as a small text title at the top (≤ 6 words).

> "Can a model really catch its own mistakes?" Often, yes — but not always. It's best at checking against something concrete: a policy, a test, a source. It's weakest at judging its own reasoning with nothing to compare against.
> "Should the critic see the original request?" Yes. A critic that only sees the draft can check style, but not whether the draft answered the question.
> "How many rounds?" Most of the improvement comes in the first round, some in the second, very little after. Two or three is a good cap. If it still fails, that failure is useful information — escalate it.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "A written checklist", "The critic sees the facts and the request", "Specific, actionable feedback", "A round limit", "Escalate what doesn't pass", `step_times` on each sentence, `highlight_current` true.

> The reflection checklist. The critic works from a written checklist, not a vague "improve this". It sees the original request and the facts it must match. Its feedback names specific problems. The loop has a hard limit. And anything that doesn't pass is escalated, never sent anyway.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Draft, critique, revise", "Checklist and real facts", "Cap rounds, escalate", on the three takeaways.
- A text title "Next: Tool Use" for the last 4 seconds.

> Draft, critique, revise. Give the critic a checklist and real facts. Cap the rounds and escalate what doesn't converge.
> Next: Shopmate stops only talking about orders and starts doing things with them — tools.

# Chapter 9 — Learning and Adaptation

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "9 · Learning and Adaptation", on the first line.
- `diagram`, style `chalkboard`: three tiles "Monday", "Tuesday", "Wednesday", each "Opened headphones: returnable" with `resolve: wrong`, one per step.

> Monday, Shopmate tells a customer that headphones can be returned after opening. They can't — hygiene rule. A support lead corrects it. Tuesday, it makes the same mistake. Wednesday, again.
> A good new employee learns from one correction. This chapter is about agents that do too.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`: an `llm` tile "Frozen model" and a tile "Feedback" with an edge going nowhere (dashed), then on "what we put around the model" four tiles appear around the model: "Instructions" (`prompt`), "Examples" (`file`), "Tools" (`tool`), "Memory" (`memory`).

> The model's weights are fixed. Retraining them for each lesson is slow, expensive and out of reach for most teams. So by default, an agent never improves: feedback goes nowhere.
> The good news is that most of an agent's behaviour comes from what we put around the model — its instructions, examples, tools and memory. All of those can change today, without any training.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, the loop, one step each: "Act" (`agent`) → "Feedback" (`human-review`, amber) → "Distil a lesson" (`llm`) → "Store" (`memory`) → "Use next time" (back to Act), then a sixth step `evaluation` tile "Did it help?" on "check that the lesson actually helps". `focus_dim` 0.45.

> Learning at the agent level is a loop. Capture feedback — a thumbs-down, a human correction, a failed test, a refund that had to be reversed. Distil it into a short, general lesson: not "ticket 812 was wrong", but "opened headphones can't be returned". Store the lesson. And before similar tasks, retrieve the relevant lessons and include them.
> The most important step is the last one people skip: check that the lesson actually helps. Run the agent's test set with and without it. Lessons that don't help, or that conflict, are removed.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `learn.py`, all code lines. `code_steps` [5, 7, 10, 11], on "a model writes one general rule", "We test that rule", "Later, when a ticket", "the hygiene rule is retrieved". `code_result` columns ["rule", "used", "helped"], rows [["Opened headphones are not returnable", "14", "yes"], ["Quote refund days from policy", "31", "yes"]].
- `source` "Simplified for clarity" while the code is up.

```python
def learn(ticket, reply, correction):
    lesson = llm_json(
        "A support reply was corrected. Write ONE general rule that would have "
        "prevented it, and the topics it applies to.\n"
        f"Reply: {reply}\nCorrection: {correction}")
    if passes_eval_with(lesson):            # keep only rules that help
        lessons.add(lesson["rule"], topics=lesson["topics"])

def answer(ticket):
    rules = lessons.search(ticket.text, k=3)
    return llm(f"Rules learned from past mistakes:\n{rules}\n\n{ticket.text}")
```

> When a human corrects a reply, a model writes one general rule from it. We test that rule against saved examples before keeping it. Later, when a ticket mentions returning headphones, the hygiene rule is retrieved and the mistake doesn't happen again.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` with `shape: brick`, bottom-up, one step each: "Lessons in memory", "Better examples", "Prompt optimisation", "Fine-tuning", on the four rungs.

> There's a ladder of ways to adapt. Lessons in memory, as we just saw. Better examples: swap the few-shot examples in the prompt for real cases that went well. Automatic prompt optimisation: tools that try many prompt variants against your evaluations and keep the best. And at the top, fine-tuning the model on collected good answers — powerful, but slow and costly, so it's usually the last step, not the first.
> Agents can also learn from their own outcomes without a human: a reply that led to a resolved ticket is a good example; one that led to an angry follow-up is a bad one.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left `file` tile "400 overlapping rules" with `resolve: wrong`; right `file` tile "20 tested rules" with `resolve: right`.
- `step-list` "Human review for new rules", "Test every lesson", "Cap the list", "Keep history", on the four safeguards.

> Learning can make agents worse. A single angry user's opinion becomes a rule for everyone. Lessons pile up and contradict each other. Someone deliberately feeds bad feedback — a form of attack. So keep a human review on new rules for anything important, test every lesson, cap the list, and keep a history so you can roll back.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`: "Weights: unchanged" (`llm`) beside "Behaviour: improved" (`agent`, teal).
- Q2: `step-list` "Corrections with reasons", "Outcomes", "Ratings (noisy)".
- Q3: `diagram`: a `memory` tile "All lessons" with a `retrieval` edge to a tile "3 relevant".
- Each question as a small text title at the top (≤ 6 words).

> "Is this real learning?" Not in the sense of changing the model's weights. But from the customer's side, the agent stops repeating mistakes — and that's the result that matters. Fine-tuning remains an option when you have enough good data.
> "Where does good feedback come from?" The best is human correction with a reason. Next best is outcomes: was the ticket resolved, was the refund reversed? Ratings help, but they're noisy.
> "How many lessons can an agent hold?" Fewer than you'd think. Retrieve the handful relevant to each task rather than pasting them all; a few sharp rules beat a long rulebook.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Capture corrections with reasons", "Distil general rules", "Test before keeping", "Retrieve only relevant rules", "Keep history to roll back", `step_times` on each sentence, `highlight_current` true.

> The learning checklist. Corrections are captured with their reasons. Each becomes one general rule, not a note about one ticket. Every rule is tested against saved cases before it's kept. Only relevant rules are retrieved for a task. And every change is versioned, so a bad lesson can be rolled back in seconds.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Capture feedback", "Distil general lessons", "Test before trusting", on the three takeaways.
- A text title "Next: Model Context Protocol" for the last 4 seconds.

> Capture feedback. Distil general lessons. Test them before trusting them.
> Next: Shopmate needs tools from other teams and vendors. There's a standard plug for that.

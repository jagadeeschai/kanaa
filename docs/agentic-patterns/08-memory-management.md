# Chapter 8 — Memory Management

Target length: 7:00.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "8 · Memory Management", on the first line.
- `diagram`, style `chalkboard`: tile "Week 1: I'm left-handed" (`user`), then tile "Week 2: right-handed mouse" (`agent`) with `resolve: wrong`, `resolve_note` "forgot", one step each.

> Last week, Arun told Shopmate he's left-handed. This week, Shopmate recommends him a right-handed mouse. Every conversation starts from zero.
> Models don't remember. If an agent needs memory, we have to build it.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`, style `cards`: a dashed group "Context window" holding five `file` tiles "turn 1…5"; on "has a size limit" the oldest gets `resolve: wrong`, `resolve_note` "fell out".

> A model only knows what's in its context window for this one call. Within a conversation we resend the history, but the window has a size limit, and long histories get slow and expensive — and the model pays less attention to what's in the middle. Between conversations, there's nothing at all.
> So memory management answers two questions: what to keep in the window now, and what to store for later.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, two dashed `diagram_groups`: "Short-term" (tiles "Recent turns", "Running summary") and "Long-term" (`database` tiles "Facts", "Episodes", "Lessons"); an `agent` tile between them. Steps on "Short-term memory", "replace older turns with a running summary", "Long-term memory lives outside", "extracts facts worth keeping" (edge "save" to Long-term), "retrieves the facts relevant" (edge "recall" back). `focus_dim` 0.45, `focus_release` true.

> Short-term memory is the working context. Keep the last few turns word for word, and replace older turns with a running summary, so the window never overflows but the thread is never lost.
> Long-term memory lives outside the model, in a database. After a conversation, the agent extracts facts worth keeping — "Arun is left-handed", "prefers email over phone" — and saves them. Before the next conversation, it retrieves the facts relevant to this request and puts them in the prompt.
> There are different kinds of long-term memory. Facts about the user. Episodes — what happened in past conversations. And procedures — lessons about how to do the job well, which we'll use in the next chapter.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `memory.py`, all code lines. `code_steps` [2, 4, 7, 10, 13], on "searches memory", "folded into a summary", "Before replying", "a model picks out lasting facts", "`upsert` updates". `code_result` columns ["customer", "fact"], rows [["Arun", "left-handed"], ["Arun", "prefers email"]].
- `source` "Simplified for clarity" while the code is up.

```python
def chat(user_id, message, history):
    facts = memory.search(user_id, message, k=5)       # long-term, relevant only
    if len(history) > 20:
        history = [summary_of(history[:-10])] + history[-10:]   # short-term
    reply = llm(system=f"Known about this customer:\n{facts}",
                messages=history + [message])
    return reply

def after_chat(user_id, history):
    new = llm_json(f"List lasting facts about the customer worth remembering. "
                   f"Skip one-off details.\n{history}")
    for fact in new:
        memory.upsert(user_id, fact)        # update, don't duplicate
```

> Before replying, Shopmate searches memory for facts relevant to this message — not everything it knows, just the top five. Long histories are folded into a summary plus the last ten turns. After the chat, a model picks out lasting facts. `upsert` updates a fact if it already exists, so "moved to Chennai" replaces the old city instead of contradicting it.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of four tiles, one step each: "Profile" (`table`), "Vector search" (`vector-store`), "Knowledge graph" (`network`), "Notes the agent edits" (`file`).
- Last step: three `agent` tiles with `flow` edges into one `memory` tile "Shared".

> Memory stores vary. A simple profile of key-value pairs is enough for preferences. Vector search finds memories by meaning — the same technique as retrieval in chapter fourteen. A knowledge graph stores relationships: this customer, this order, this complaint. And some agents keep memory as notes in files they read and edit themselves.
> Memory can also be shared: several agents in a team writing to one store, so the writer knows what the researcher found.

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left `memory` tile "'said hi', old address, card number" with `resolve: wrong`; right `memory` tile "left-handed · prefers email" with `resolve: right`.
- `step-list` "Replace stale facts", "Don't store junk", "Protect privacy", "Careful what you save", on the four warnings.

> Memory goes wrong in quiet ways. Stale facts: people move, change jobs, change their minds — let newer facts replace old ones, and expire what's not used. Junk: storing everything makes retrieval worse. Privacy: never store payment details or anything sensitive without a clear reason, and let customers see and delete what's kept. And wrong memories get repeated forever, so be careful what you save as fact.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`, wrong / right: "Huge context window" (`resolve: wrong`, note "forgets next chat") vs "Chosen memories" (`resolve: right`).
- Q2: `step-list` "Keep: preferences, lasting facts", "Skip: one-offs, sensitive data".
- Q3: `diagram`: a `user` tile with edges to "See", "Correct", "Delete" tiles (amber).
- Each question as a small text title at the top (≤ 6 words).

> "Isn't a bigger context window enough?" It helps within one conversation, but it doesn't carry anything to the next one, it costs more on every call, and models still attend less well to the middle of very long contexts. Memory is about choosing, not just storing.
> "Who decides what's worth remembering?" A model can suggest, but give it rules: preferences and lasting facts yes, one-off details and sensitive data no.
> "Should the customer know what's remembered?" Yes. Show it, let them correct it, let them delete it. It builds trust, and it fixes wrong memories fast.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Summarise old turns", "Save only lasting facts", "Retrieve only what's relevant", "Newer facts replace older ones", "Let people see and delete", `step_times` on each sentence, `highlight_current` true.

> The memory checklist. Long conversations are summarised, not truncated blindly. Only lasting, useful facts are saved — never sensitive ones by default. Only memories relevant to this request are retrieved. Newer facts update old ones. And customers can see, correct and delete what's kept.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Summarise to stay lean", "Save lasting facts", "Recall only what's relevant", on the three takeaways.
- A text title "Next: Learning and Adaptation" for the last 4 seconds.

> Summarise to keep the window lean. Save only lasting facts. Retrieve only what's relevant, and let people forget.
> Next: remembering facts is one thing. Getting better at the job is another.

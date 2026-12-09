# Chapter 14 — Knowledge Retrieval (RAG)

Target length: 7:30.

## 0. Cold open
Build:
- `chapter-card`, card_mode `full`, text "14 · Knowledge Retrieval", on the first line.
- `diagram`, style `chalkboard`: tile "4K at 120 Hz?" (`user`) → `llm` tile "Yes!" with `resolve: wrong`, `resolve_note` "manual says 60 Hz", and a `file` tile "Manual: 60 Hz" beside it.

> "Does the X200 laptop support 4K at 120 hertz?" The model says yes, confidently. The manual says sixty. The model never read the manual — it guessed from laptops like it.
> Retrieval-augmented generation, or RAG, makes the agent look things up before it answers.

## 1. The problem
Build:
- `chapter-card`, card_mode `corner`, "The problem".
- `diagram`: an `llm` tile "Model knowledge (frozen)" inside a dashed group, and outside it three tiles "Your manuals" (`file`), "This week's prices" (`table`), "Your policies" (`file`), one step each.

> A model's knowledge is general, frozen at a training date, and has never seen your private documents. Asked about them, it fills the gap with something plausible. And you can't paste every manual into every prompt — there are thousands of pages.
> RAG finds the few passages that matter for this question, and puts only those in front of the model.

## 2. How it works
Build:
- `chapter-card`, card_mode `corner`, "How it works".
- `diagram`, style `cards`, two dashed groups. "Before" (steps 0–2): `file` "Manuals" → tile "Chunks" → `embedding` "Embed" → `vector-store` "Index". "Each question" (steps 3–6): `user` "Question" → `embedding` "Embed" → `retrieval` "Search" (edge from Index) → `llm` "Answer with sources". Steps on "split each manual", "turn each chunk into an embedding", "store them", "embed the question", "search", "The top few go into the prompt", "If the answer isn't there". `focus_dim` 0.45, `focus_release` true.

> RAG has two halves. Ahead of time, we prepare the documents: split each manual into chunks of a few paragraphs, turn each chunk into an embedding — a list of numbers that captures its meaning — and store them in a vector index.
> At question time, we embed the question the same way and search for the chunks whose meaning is closest. The top few go into the prompt with an instruction: answer only from these passages, and cite them. If the answer isn't there, say so.
> That last instruction matters as much as the search. A RAG system that still guesses when retrieval comes up empty hasn't solved the problem.

## 3. Worked example
Build:
- `chapter-card`, card_mode `corner`, "Worked example".
- `code`, code_title `rag.py`, all code lines. `code_steps` [4, 8, 10, 12], on "Manuals are split", "the five closest chunks", "with their labels", "The answer now says sixty". `code_result` columns ["answer", "source"], rows [["No — up to 60 Hz at 4K", "X200 manual, p. 14"]].
- `source` "Simplified for clarity" while the code is up.

```python
# once, ahead of time
for doc in manuals:
    for i, chunk in enumerate(split(doc.text, size=800, overlap=100)):
        index.add(embed(chunk), text=chunk, source=f"{doc.title} #{i}")

# for each question
def answer(question):
    hits = index.search(embed(question), k=5)
    context = "\n\n".join(f"[{h.source}]\n{h.text}" for h in hits)
    return llm("Answer ONLY from the sources below and cite them like [source]. "
               "If they don't contain the answer, say you don't know.\n\n"
               f"{context}\n\nQuestion: {question}")
```

> Manuals are split into overlapping chunks so a sentence isn't cut off at a boundary, embedded, and indexed with their source. For each question, the five closest chunks go into the prompt with their labels. The answer now says sixty hertz and points to page fourteen — and the customer can check it.

## 4. Variations
Build:
- `chapter-card`, card_mode `corner`, "Variations".
- `diagram` of five tiles, one step each: "Hybrid search" (`retrieval`), "Re-ranker" (`evaluation`), "Query rewriting" (`prompt`), "Agentic RAG: search as a tool" (`agent`), "Graph RAG" (`network`).

> Basic RAG is a starting point. Hybrid search combines meaning with exact keywords, which matters for model numbers like "X200". A re-ranker re-orders the top results more carefully. Query rewriting turns a vague question into a better search. And agentic RAG makes search a tool from chapter five: the agent can search, read, notice something is missing, and search again — much better for questions that need several facts.
> Graph RAG stores relationships between entities, for questions like "which accessories work with laptops bought last year?"

## 5. Pitfalls and when not to use it
Build:
- `chapter-card`, card_mode `corner`, "Pitfalls and when not to use it".
- `diagram`, wrong / right: left `file` tile "Table cut in half, 2024 manual" with `resolve: wrong`; right `file` tile "Clean chunks, dated, current" with `resolve: right`.
- `step-list` "Test retrieval alone", "Clean chunks", "Keep it fresh", "Retrieved text is untrusted", on the four warnings.

> Most RAG failures are retrieval failures: the right passage was never found. So evaluate retrieval on its own — for a set of questions, is the right chunk in the top five? Chunking matters: don't cut tables and lists in half. Keep the index fresh and remove old versions, or the agent will cite last year's policy. And remember retrieved text is input from outside — it can contain instructions meant to mislead the model; chapter eighteen covers that.

## 6. Questions people ask
Build:
- `chapter-card`, card_mode `corner`, "Questions people ask".
- Q1: `diagram`, wrong / right: "Fine-tune facts in" (`resolve: wrong`, note "stale, no source") vs "Look them up" (`resolve: right`).
- Q2: `step-list` "Whole idea", "One topic", "Test sizes".
- Q3: `diagram`: "A few documents → paste in" and "Thousands of pages → retrieve".
- Each question as a small text title at the top (≤ 6 words).

> "Why not just fine-tune the model on our manuals?" Fine-tuning is good at teaching style and format, but poor at reliably storing facts that change. RAG keeps facts in documents you can update in a minute, and lets every answer point to its source.
> "How big should chunks be?" Big enough to hold a complete idea, small enough to stay on one topic — often a few hundred words. Test a few sizes against your questions; the best size depends on your documents.
> "Does a huge context window make RAG unnecessary?" For a handful of documents, you can sometimes paste them in. For thousands of pages, retrieval is still cheaper, faster and easier to cite.

## 7. Design checklist
Build:
- `chapter-card`, card_mode `corner`, "Design checklist".
- `step-list` with "Clean chunks with sources", "Hybrid search for names and codes", "Answer only from sources", "Say "I don't know"", "Evaluate retrieval separately", `step_times` on each sentence, `highlight_current` true.

> The RAG checklist. Documents are split cleanly, with source and date on every chunk. Search handles both meaning and exact names. The model answers only from retrieved passages, and cites them. When the answer isn't there, it says so. And retrieval is evaluated on its own, because most bad answers start with a bad search.

## 8. Recap
Build:
- `chapter-card`, card_mode `corner`, "Recap".
- `step-list` "Look it up, then answer", "Cite the sources", "Measure retrieval", on the three takeaways.
- A text title "Next: Inter-Agent Communication" for the last 4 seconds.

> Look it up, then answer. Answer only from sources, and cite them. Measure retrieval, not just answers.
> Next: Shopmate needs to work with agents built by other companies.

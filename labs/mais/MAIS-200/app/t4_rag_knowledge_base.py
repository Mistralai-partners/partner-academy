#!/usr/bin/env python
"""Task 4 (SOLUTION) - Build a small RAG knowledge base.

Behavior (maps to MAIS-200 B3, FKC Q7/Q8): the from-scratch RAG order is
chunk -> embed (`mistral-embed`) -> retrieve by similarity -> ground the answer
in what you retrieved, and refuse when the fact is absent. Retrieval must rank by
DIRECTION (cosine similarity), not by document order, or you ground the answer on
the wrong passage. (The managed alternative is Libraries in Mistral Studio, which ingests, vectorizes
and searches the documents for you.)

Grounded SDK calls (mistralai 3.x, installed by mistralai-agents>=1.2.1,<1.3; verified live with
mistralai 3.12.0 on 2026-12-16):
  - client.embeddings.create(model="mistral-embed", inputs=[...]).data[i].embedding
  - client.chat.complete(model=..., messages=..., temperature=0, reasoning_effort="low")
        -> choices[0].message.content: thinking and text chunks; reply_text keeps the text
Source: platform-docs-public public/studio-api/knowledge-rag/rag_quickstart.md +
        embeddings.md (pinned) + context7.
Live only: needs MISTRAL_API_KEY in this folder's .env or the environment.
Run from this folder (the course's one lab environment):
  uv run --no-project --python 3.12 --with 'mistralai-agents>=1.2.1,<1.3' \
      --with python-dotenv python t4_rag_knowledge_base.py
"""
import math
import os
import sys

from pathlib import Path

from dotenv import load_dotenv
from mistralai.client import Mistral

load_dotenv(Path(__file__).with_name(".env"))  # this folder's .env only, never a parent folder's
MODEL = "mistral-large-4"

# A tiny single corpus. The answer to the present-fact query is NOT the first
# chunk, so order-based "retrieval" gets it wrong; cosine similarity gets it right.
CORPUS = [
    "The office coffee machine is refilled every morning by the facilities team.",
    "The knowledge base embeds every chunk with the mistral-embed model.",
    "Meeting rooms on the third floor can be booked through the booking portal.",
    "Parking permits are renewed annually in the building lobby.",
]
SIM_THRESHOLD = 0.75  # below this, we treat the fact as absent and refuse.


def embed(client, texts):
    resp = client.embeddings.create(model="mistral-embed", inputs=texts)
    return [d.embedding for d in resp.data]


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def retrieve(query_vec, corpus_vecs):
    """Return (best_index, best_score), ranking by cosine similarity (direction)."""
    scores = [cosine(query_vec, v) for v in corpus_vecs]
    best = max(range(len(scores)), key=lambda i: scores[i])
    return best, scores[best]


def reply_text(message):
    """Keep only the text chunks of a chat-completion reply, not the thinking."""
    if isinstance(message.content, str):
        return message.content
    return "".join(c.text for c in message.content or [] if c.type == "text")


def answer(client, question, passage):
    resp = client.chat.complete(
        model=MODEL,
        temperature=0,
        reasoning_effort="low",
        messages=[
            {"role": "system", "content": "Answer only from the provided context. If it is not there, say you do not know."},
            {"role": "user", "content": f"Context: {passage}\n\nQuestion: {question}"},
        ],
    )
    return reply_text(resp.choices[0].message)


def ask(client, corpus_vecs, question):
    q_vec = embed(client, [question])[0]
    idx, score = retrieve(q_vec, corpus_vecs)
    if score < SIM_THRESHOLD:
        return None, score, "I do not have that information."
    return idx, score, answer(client, question, CORPUS[idx])


def main():
    client = Mistral(api_key=os.environ["MISTRAL_API_KEY"])
    corpus_vecs = embed(client, CORPUS)

    # Present fact -> must retrieve chunk 1 and ground the answer on it.
    idx, score, resp = ask(client, corpus_vecs, "Which model embeds the knowledge base articles?")
    print(f"PRESENT: idx={idx} score={score:.3f} answer={resp!r}")
    assert idx == 1, f"retrieved the wrong chunk (idx={idx}); ranking is not by similarity"
    assert "mistral-embed" in (resp or ""), f"grounded answer missing the retrieved fact: {resp!r}"

    # Absent fact -> similarity below threshold, so we refuse instead of inventing.
    idx2, score2, resp2 = ask(client, corpus_vecs, "What is the boiling point of helium in kelvin?")
    print(f"ABSENT: idx={idx2} score={score2:.3f} answer={resp2!r}")
    assert idx2 is None, f"should have refused (best score {score2:.3f} >= threshold)"

    print("TASK4 PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"TASK4 FAIL: {e}")
        sys.exit(1)

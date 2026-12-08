"""AI-zoeken: zoeken op betekenis via OpenAI-embeddings.

Alleen op verzoek van de gebruiker (knop "AI-zoeken") en met diens eigen OpenAI-sleutel.
Verstuurd worden de zoekvraag en de titel + tekst van notities, taken en kanban-kaarten.
Snippets gaan bewust niet mee (code kan wachtwoorden of tokens bevatten).
"""

from __future__ import annotations

import hashlib
import json
import math
import re

import httpx
from sqlalchemy.orm import Session

from app.models.embedding import SearchEmbedding
from app.models.kanban import KanbanBoard, KanbanCard
from app.models.note import Note
from app.models.task import Task
from app.models.user import User
from app.services.richtext import plain_text

EMBEDDING_MODEL = "text-embedding-3-small"
_URL = "https://api.openai.com/v1/embeddings"
_MAX_CHARS = 6000
_BATCH = 64
MAX_RESULTS = 12


class AiSearchError(Exception):
    """Foutmelding die rechtstreeks aan de gebruiker getoond mag worden."""


def _clean(title: str, body: str | None) -> str:
    # Ingesloten afbeeldingen/HTML tellen niet mee: alleen de leesbare tekst.
    body = re.sub(r"<img\b[^>]*>", " ", body or "", flags=re.I)
    return f"{title}\n{plain_text(body)}".strip()[:_MAX_CHARS]


def _documents(db: Session, user_id: int) -> dict[tuple[str, int], dict]:
    docs: dict[tuple[str, int], dict] = {}

    def add(kind: str, label: str, item_id: int, title: str, body: str | None, url: str) -> None:
        text = _clean(title, body)
        if text:
            docs[(kind, item_id)] = {"label": label, "title": title, "text": text, "url": url}

    for note in db.query(Note).filter(Note.user_id == user_id):
        add("note", "Notitie", note.id, note.title, note.content, f"/notes/{note.id}/edit")
    for task in db.query(Task).filter(Task.user_id == user_id, Task.archived_at.is_(None)):
        add("task", "Taak", task.id, task.title, task.description, f"/tasks/{task.id}/edit")
    cards = db.query(KanbanCard).join(KanbanBoard, KanbanCard.board_id == KanbanBoard.id)
    for card in cards.filter(KanbanBoard.user_id == user_id):
        add("card", "Kanban-kaart", card.id, card.title, card.description, "/kanban")
    return docs


def embed(api_key: str, texts: list[str]) -> list[list[float]]:
    try:
        response = httpx.post(
            _URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": EMBEDDING_MODEL, "input": texts},
            timeout=60,
        )
    except httpx.HTTPError as exc:
        raise AiSearchError("Kan de OpenAI API niet bereiken.") from exc
    if response.status_code >= 400:
        # Bewust zonder de antwoordtekst: die kan (een deel van) de sleutel herhalen.
        raise AiSearchError(f"OpenAI gaf een foutmelding ({response.status_code}). Controleer je sleutel en tegoed.")
    try:
        return [row["embedding"] for row in sorted(response.json()["data"], key=lambda row: row["index"])]
    except (KeyError, TypeError, ValueError) as exc:
        raise AiSearchError("Kon het antwoord van OpenAI niet lezen.") from exc


def _cosine(a: list[float], b: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


def search(db: Session, user: User, query: str) -> list[dict]:
    if not user.openai_api_key:
        raise AiSearchError("Stel eerst een OpenAI API-sleutel in via Settings → OpenAI API-sleutel.")

    docs = _documents(db, user.id)
    cached = {
        (row.kind, row.item_id): row
        for row in db.query(SearchEmbedding).filter(SearchEmbedding.user_id == user.id)
    }
    # Vectoren van verwijderde items opruimen.
    for key, row in cached.items():
        if key not in docs:
            db.delete(row)

    hashes = {key: hashlib.sha256(f"{EMBEDDING_MODEL}\n{doc['text']}".encode()).hexdigest() for key, doc in docs.items()}
    stale = [key for key in docs if key not in cached or cached[key].content_hash != hashes[key]]
    for start in range(0, len(stale), _BATCH):
        batch = stale[start : start + _BATCH]
        for key, vector in zip(batch, embed(user.openai_api_key, [docs[key]["text"] for key in batch])):
            row = cached.get(key)
            if row is None:
                row = SearchEmbedding(user_id=user.id, kind=key[0], item_id=key[1])
                db.add(row)
                cached[key] = row
            row.content_hash = hashes[key]
            row.vector = json.dumps(vector)
        db.commit()  # per batch: een latere fout gooit eerder werk niet weg
    db.commit()
    if not docs:
        return []

    query_vector = embed(user.openai_api_key, [query[:_MAX_CHARS]])[0]
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2]
    results = []
    for key, doc in docs.items():
        score = _cosine(query_vector, json.loads(cached[key].vector))
        # Kleine bonus voor letterlijke woorden, zodat exacte treffers bovenaan blijven.
        if words:
            lowered = doc["text"].lower()
            score += 0.1 * sum(word in lowered for word in words) / len(words)
        preview = doc["text"][len(doc["title"]) :].strip()
        results.append({**doc, "score": score, "preview": preview[:160] + ("…" if len(preview) > 160 else "")})
    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:MAX_RESULTS]

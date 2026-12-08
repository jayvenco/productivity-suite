import re

from app.services import ai_search


def _fake_embed(calls):
    def embed(api_key, texts):
        calls.append(list(texts))
        # Twee "onderwerpen": vervoer en de rest.
        return [[1.0, 0.0] if any(w in t.lower() for w in ("auto", "voertuig")) else [0.0, 1.0] for t in texts]

    return embed


def test_ai_search_requires_key(logged_in_client, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_search, "embed", _fake_embed(calls))
    logged_in_client.post("/account/openai-key/clear")
    page = logged_in_client.post("/search/ai", data={"q": "voertuig"}).text
    assert "OpenAI API-sleutel" in page
    assert calls == []


def test_ai_search_ranks_by_meaning_caches_and_skips_snippets(logged_in_client, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_search, "embed", _fake_embed(calls))
    logged_in_client.post("/account/openai-key", data={"openai_api_key": "sk-test"})
    logged_in_client.post("/notes", data={"title": "APK auto QQAI", "content": "<p>garage bellen</p>", "tags": ""})
    logged_in_client.post(
        "/snippets",
        data={"title": "GeheimSnippetQQAI", "filename": "a.py", "language": "python", "content": "x", "tags": ""},
    )
    try:
        page = logged_in_client.post("/search/ai", data={"q": "voertuig"}).text
        results = page[page.index("Meest relevant") :]
        assert "GeheimSnippetQQAI" not in results
        assert not any("GeheimSnippetQQAI" in text for batch in calls for text in batch)
        first = results.split('class="search-result-item"')[1]
        assert "APK auto QQAI" in first

        calls.clear()
        logged_in_client.post("/search/ai", data={"q": "voertuig"})
        assert calls == [["voertuig"]]  # niets gewijzigd: alleen de vraag opnieuw
    finally:
        logged_in_client.post("/account/openai-key/clear")
        # De testdatabase is gedeeld: het snippet weer opruimen.
        page = logged_in_client.get("/snippets").text
        for snippet_id in set(re.findall(r'data-snippet-id="(\d+)" data-snippet-title="GeheimSnippetQQAI"', page)):
            logged_in_client.post(f"/snippets/{snippet_id}/delete")


def test_normal_search_never_calls_ai(logged_in_client, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_search, "embed", _fake_embed(calls))
    logged_in_client.get("/search", params={"q": "auto"})
    assert calls == []

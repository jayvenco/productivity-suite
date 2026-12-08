from app.routers import ai


def _fake_completion(seen, answer):
    async def completion(user, messages, **kwargs):
        seen.append(messages)
        return answer

    return completion


def test_ai_text_returns_sanitized_html_and_strips_images(logged_in_client, monkeypatch):
    seen = []
    monkeypatch.setattr(
        ai, "_openai_chat_completion", _fake_completion(seen, '```html\n<p>Netjes</p><script>alert(1)</script>\n```')
    )
    response = logged_in_client.post(
        "/ai/text", data={"action": "grammar", "text": '<p>netjs<img src="data:image/png;base64,AAAA"></p>'}
    )
    assert response.status_code == 200
    result = response.json()["html"]
    assert "<p>Netjes</p>" in result
    assert "<script" not in result and "```" not in result
    assert "base64" not in seen[0][1]["content"]


def test_ai_text_plain_answer_becomes_paragraphs(logged_in_client, monkeypatch):
    monkeypatch.setattr(ai, "_openai_chat_completion", _fake_completion([], "Eerste\n\nTweede"))
    result = logged_in_client.post("/ai/text", data={"action": "summarize", "text": "iets"}).json()["html"]
    assert result == "<p>Eerste</p><p>Tweede</p>"


def test_ai_text_rejects_bad_input_without_calling_openai(logged_in_client, monkeypatch):
    seen = []
    monkeypatch.setattr(ai, "_openai_chat_completion", _fake_completion(seen, "x"))
    for data in (
        {"action": "bogus", "text": "a"},
        {"action": "grammar", "text": "  "},
        {"action": "custom", "text": "a"},
        {"action": "grammar", "text": "a" * (ai.MAX_CHARS + 1)},
    ):
        assert logged_in_client.post("/ai/text", data=data).status_code == 400
    assert seen == []


def test_ai_text_requires_openai_key(logged_in_client):
    logged_in_client.post("/account/openai-key/clear")
    response = logged_in_client.post("/ai/text", data={"action": "grammar", "text": "a"})
    assert response.status_code == 400
    assert "OpenAI" in response.json()["detail"]

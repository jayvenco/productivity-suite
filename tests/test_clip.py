import asyncio

import pytest

from app.database import SessionLocal
from app.models.note import Note
from app.models.task import Task
from app.services import web_clip

HTML = """<html><head><title>Oude titel</title>
<meta property="og:title" content="Een &amp; artikel">
<meta name="description" content="Korte omschrijving."></head>
<body><nav><p>menu</p></nav><script>var x = "<p>nee</p>";</script><p>Eerste <b>alinea</b>.</p></body></html>"""


def test_parse_page_takes_title_description_and_body_text():
    page = web_clip.parse_page(HTML)
    assert page.title == "Een & artikel"
    assert page.description == "Korte omschrijving."
    assert page.text == "Eerste alinea."


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://192.168.2.84:8887/", "http://169.254.169.254/x", "file:///etc/passwd"])
def test_fetch_refuses_local_addresses(url):
    with pytest.raises(ValueError):
        asyncio.run(web_clip.fetch_page(url))


@pytest.mark.parametrize("kind,model,field", [("note", Note, "content"), ("task", Task, "description")])
def test_clip_creates_item_with_web_tag(logged_in_client, monkeypatch, kind, model, field):
    async def fake_fetch(url):
        return web_clip.parse_page(HTML)

    monkeypatch.setattr(web_clip, "fetch_page", fake_fetch)
    result = logged_in_client.post("/clip", data={"url": "https://example.com/a?b=1&c=2", "kind": kind}).json()
    assert result["title"] == "Een & artikel"
    assert result["fetched"] is True and result["ai"] is False
    with SessionLocal() as db:
        item = db.get(model, result["id"])
        assert [t.name for t in item.tags] == ["web"]
        assert "Korte omschrijving." in getattr(item, field)
        assert 'href="https://example.com/a?b=1&amp;c=2"' in getattr(item, field)
        db.delete(item)
        db.commit()


def test_clip_keeps_link_when_page_cannot_be_fetched(logged_in_client):
    result = logged_in_client.post("/clip", data={"url": "http://127.0.0.1/pad", "kind": "note"}).json()
    assert result["fetched"] is False
    assert result["title"] == "127.0.0.1/pad"
    with SessionLocal() as db:
        db.delete(db.get(Note, result["id"]))
        db.commit()


def test_clip_rejects_non_web_links(logged_in_client):
    response = logged_in_client.post("/clip", data={"url": "javascript:alert(1)", "kind": "note"})
    assert response.status_code == 400

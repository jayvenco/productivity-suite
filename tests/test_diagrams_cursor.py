from app.database import SessionLocal
from app.models.user import User
from app.services.richtext import sanitize_note_html


def test_sanitizer_keeps_only_the_mermaid_class():
    html = '<pre class="mermaid">flowchart TD\n  A --&gt; B</pre><pre class="x" onclick="y()">c</pre>'
    assert sanitize_note_html(html) == '<pre class="mermaid">flowchart TD\n  A --&gt; B</pre><pre>c</pre>'


def test_block_cursor_setting(logged_in_client):
    form = {"font_family": "system", "font_size": 14, "density": "comfortable", "cursor_style": "block"}
    logged_in_client.post("/settings/appearance", data=form)
    assert 'data-cursor="block"' in logged_in_client.get("/notes").text
    logged_in_client.post("/settings/appearance", data={**form, "cursor_style": "default"})
    with SessionLocal() as db:
        assert db.query(User).filter(User.username == "admin").first().cursor_style == "default"

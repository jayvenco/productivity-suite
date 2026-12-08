import re
from datetime import UTC, datetime, timedelta

from app.database import SessionLocal
from app.models.note import Note


def test_notes_requires_login(client):
    response = client.get("/notes", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_create_and_list_note(logged_in_client):
    response = logged_in_client.post(
        "/notes",
        data={
            "title": "Vergaderverslag",
            "content": "<h2>Kop</h2><p>Een <strong>belangrijk</strong> punt.</p>",
            "tags": "werk, meeting",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303

    listing = logged_in_client.get("/notes")
    assert listing.status_code == 200
    assert "Vergaderverslag" in listing.text
    assert "werk" in listing.text
    assert "<strong>belangrijk</strong>" in listing.text


def test_note_html_is_sanitized(logged_in_client):
    logged_in_client.post(
        "/notes",
        data={
            "title": "Gevaarlijke notitie",
            "content": "<p>Hallo</p><script>alert('x')</script><img src=x onerror=alert(1)>",
            "tags": "",
        },
    )
    listing = logged_in_client.get("/notes").text
    assert "<script>" not in listing
    assert "onerror" not in listing
    assert "Hallo" in listing


def test_pasted_image_data_uri_is_preserved(logged_in_client):
    """Afbeeldingen die in de editor worden geplakt, komen als data-URI in de HTML
    terecht (zie app/static/js/notes.js) -- de sanitizer moet <img> met een
    data:-src dus doorlaten in plaats van te strippen."""
    data_uri = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    logged_in_client.post(
        "/notes",
        data={
            "title": "Notitie met afbeelding",
            "content": f'<p>Zie bijlage</p><img src="{data_uri}" alt="geplakte afbeelding">',
            "tags": "",
        },
    )
    listing = logged_in_client.get("/notes").text
    assert f'<img src="{data_uri}" alt="geplakte afbeelding">' in listing


def test_notes_list_shows_sort_and_view_controls(logged_in_client):
    page = logged_in_client.get("/notes").text
    assert 'name="sort"' in page
    assert 'data-view="grid"' in page
    assert 'data-view="list"' in page


def test_notes_can_be_sorted_by_title(logged_in_client):
    logged_in_client.post("/notes", data={"title": "ZZZ Sorteertest", "content": "", "tags": ""})
    logged_in_client.post("/notes", data={"title": "AAA Sorteertest", "content": "", "tags": ""})

    page = logged_in_client.get("/notes?sort=title").text
    assert page.index("AAA Sorteertest") < page.index("ZZZ Sorteertest")


def test_notes_default_sort_is_most_recently_updated(logged_in_client):
    """updated_at heeft in SQLite secondeprecisie, dus twee notities die binnen
    dezelfde seconde worden aangemaakt sorteren niet betrouwbaar op aanmaaktijd --
    de timestamps worden hier daarom direct gezet i.p.v. op een sleep te vertrouwen."""
    logged_in_client.post("/notes", data={"title": "Oudste sorteertest", "content": "", "tags": ""})
    logged_in_client.post("/notes", data={"title": "Nieuwste sorteertest", "content": "", "tags": ""})

    with SessionLocal() as db:
        oldest = db.query(Note).filter(Note.title == "Oudste sorteertest").first()
        newest = db.query(Note).filter(Note.title == "Nieuwste sorteertest").first()
        oldest.updated_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=1)
        newest.updated_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()

    page = logged_in_client.get("/notes").text
    assert page.index("Nieuwste sorteertest") < page.index("Oudste sorteertest")


def test_bare_url_in_note_is_auto_linked(logged_in_client):
    logged_in_client.post(
        "/notes",
        data={
            "title": "Linktest",
            "content": "<p>Kijk eens op www.mondschoon.nl voor meer info.</p>",
            "tags": "",
        },
    )
    listing = logged_in_client.get("/notes").text
    assert '<a href="http://www.mondschoon.nl"' in listing


def test_edit_note(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Origineel", "content": "<p>tekst</p>", "tags": ""})
    listing = logged_in_client.get("/notes").text
    match = re.search(r'/notes/(\d+)/edit"[^>]*>Origineel<', listing)
    assert match, "Notitie niet gevonden"
    note_id = match.group(1)

    update = logged_in_client.post(
        f"/notes/{note_id}",
        data={"title": "Bijgewerkt", "content": "<p>nieuwe tekst</p>", "tags": "belangrijk"},
        follow_redirects=False,
    )
    assert update.status_code == 303

    listing_after = logged_in_client.get("/notes").text
    assert "Bijgewerkt" in listing_after
    assert "Origineel" not in listing_after

    # Tags staan bewust niet meer in het overzicht (ruimtebesparing), maar wel in het
    # edit-formulier zelf.
    edit_page = logged_in_client.get(f"/notes/{note_id}/edit").text
    assert 'value="belangrijk"' in edit_page


def test_delete_note(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Te verwijderen", "content": "", "tags": ""})
    listing = logged_in_client.get("/notes").text
    match = re.search(r'/notes/(\d+)/edit"[^>]*>Te verwijderen<', listing)
    note_id = match.group(1)

    response = logged_in_client.post(f"/notes/{note_id}/delete", follow_redirects=False)
    assert response.status_code == 303

    listing_after = logged_in_client.get("/notes").text
    assert "Te verwijderen" not in listing_after


def test_bulk_delete_note_removes_orphaned_tag_associations(logged_in_client):
    """Regressietest: bulk-delete gebruikt Query.delete(), dat buiten de ORM om gaat.
    Zonder PRAGMA foreign_keys=ON (zie app/database.py) bleef een rij in note_tags
    achter nadat de notitie al weg was -- die kon later aan een nieuwe, ongerelateerde
    rij "vastplakken" zodra SQLite hetzelfde id hergebruikte."""
    from sqlalchemy import text

    from app.database import engine

    logged_in_client.post("/notes", data={"title": "Wees-tag-test", "content": "", "tags": "weestest"})
    listing = logged_in_client.get("/notes").text
    idx = listing.rindex("Wees-tag-test")
    note_id = re.findall(r'href="/notes/(\d+)/edit"', listing[:idx])[-1]

    logged_in_client.post("/notes/bulk-delete", data={"note_ids": [note_id]})

    with engine.connect() as conn:
        rows = conn.execute(text("SELECT * FROM note_tags WHERE note_id = :id"), {"id": note_id}).fetchall()
    assert rows == []


def test_filter_notes_by_tag(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Werknotitie", "content": "", "tags": "werk"})
    logged_in_client.post("/notes", data={"title": "Privenotitie", "content": "", "tags": "prive"})

    filtered = logged_in_client.get("/notes?tags=werk").text
    assert "Werknotitie" in filtered
    assert "Privenotitie" not in filtered


def test_filter_notes_by_multiple_tags_is_or(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Werknotitie", "content": "", "tags": "werk"})
    logged_in_client.post("/notes", data={"title": "Privenotitie", "content": "", "tags": "prive"})
    logged_in_client.post("/notes", data={"title": "Sportnotitie", "content": "", "tags": "sport"})

    filtered = logged_in_client.get("/notes?tags=werk&tags=prive").text
    assert "Werknotitie" in filtered
    assert "Privenotitie" in filtered
    assert "Sportnotitie" not in filtered


def test_note_tag_filter_checkboxes_listed_and_checked(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Werknotitie", "content": "", "tags": "werk"})

    page = logged_in_client.get("/notes?tags=werk").text
    assert 'name="tags" value="werk"' in page
    checkbox = re.search(r'<input type="checkbox" form="notes-tag-filter-form" name="tags" value="werk"[^>]*>', page).group(0)
    assert "checked" in checkbox


def test_note_card_has_no_tag_color_tint(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Geen tint", "content": "", "tags": "werk"})
    listing = logged_in_client.get("/notes").text
    assert not re.search(r'class="note-card"[^>]*style="[^"]*hsla', listing)


def _note_ids_for_titles(html: str, titles: list[str]) -> list[str]:
    ids = []
    for title in titles:
        match = re.search(rf'/notes/(\d+)/edit"[^>]*>{re.escape(title)}<', html)
        assert match, f"Notitie met titel {title!r} niet gevonden"
        ids.append(match.group(1))
    return ids


def test_bulk_delete_notes(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Bulk een", "content": "", "tags": ""})
    logged_in_client.post("/notes", data={"title": "Bulk twee", "content": "", "tags": ""})
    logged_in_client.post("/notes", data={"title": "Blijft staan", "content": "", "tags": ""})

    listing = logged_in_client.get("/notes").text
    ids = _note_ids_for_titles(listing, ["Bulk een", "Bulk twee"])

    response = logged_in_client.post(
        "/notes/bulk-delete", data={"note_ids": ids}, follow_redirects=False
    )
    assert response.status_code == 303

    listing_after = logged_in_client.get("/notes").text
    assert "Bulk een" not in listing_after
    assert "Bulk twee" not in listing_after
    assert "Blijft staan" in listing_after


def test_bulk_tag_notes(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Bulktag een", "content": "", "tags": ""})
    logged_in_client.post("/notes", data={"title": "Bulktag twee", "content": "", "tags": "bestaand"})

    listing = logged_in_client.get("/notes").text
    ids = _note_ids_for_titles(listing, ["Bulktag een", "Bulktag twee"])

    response = logged_in_client.post(
        "/notes/bulk-tag", data={"note_ids": ids, "tag": "gedeeld"}, follow_redirects=False
    )
    assert response.status_code == 303

    filtered = logged_in_client.get("/notes?tags=gedeeld").text
    assert "Bulktag een" in filtered
    assert "Bulktag twee" in filtered

    # Bestaande tag van de tweede notitie moet behouden blijven.
    edit_page = logged_in_client.get(f"/notes/{ids[1]}/edit").text
    assert "bestaand" in edit_page


def test_create_temp_note_shows_badge(logged_in_client):
    logged_in_client.post(
        "/notes", data={"title": "Tijdelijke notitie", "content": "", "tags": "", "is_temp": "true"}
    )
    listing = logged_in_client.get("/notes").text
    assert "Tijdelijke notitie" in listing
    assert "TEMP" in listing


def test_note_without_temp_checkbox_has_no_badge(logged_in_client):
    logged_in_client.post("/notes", data={"title": "Gewone notitie", "content": "", "tags": ""})
    listing = logged_in_client.get("/notes").text
    title_pos = listing.index("Gewone notitie")
    header_start = listing.rindex('class="note-card-header"', 0, title_pos)
    header_end = listing.index("</div>", title_pos)
    header_html = listing[header_start:header_end]
    assert "TEMP" not in header_html


def test_expired_temp_note_is_deleted_on_list_visit(logged_in_client):
    logged_in_client.post(
        "/notes", data={"title": "Verlopen tijdelijke notitie", "content": "", "tags": "", "is_temp": "true"}
    )
    with SessionLocal() as db:
        note = db.query(Note).filter(Note.title == "Verlopen tijdelijke notitie").one()
        note.created_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=8)
        db.commit()

    listing = logged_in_client.get("/notes").text
    assert "Verlopen tijdelijke notitie" not in listing


def test_recent_temp_note_survives_list_visit(logged_in_client):
    logged_in_client.post(
        "/notes", data={"title": "Verse tijdelijke notitie", "content": "", "tags": "", "is_temp": "true"}
    )
    listing = logged_in_client.get("/notes").text
    assert "Verse tijdelijke notitie" in listing


def test_note_card_shows_date_but_not_tags(logged_in_client):
    """Tags staan bewust niet meer op de notitiekaart in het overzicht (ruimtebesparing bij
    veel notities) -- alleen nog zichtbaar/aanpasbaar in het edit-formulier zelf."""
    from datetime import date

    logged_in_client.post("/notes", data={"title": "Kaartstijl-notitie", "content": "", "tags": "werk"})
    listing = logged_in_client.get("/notes").text
    assert 'class="note-card-date"' in listing
    assert date.today().isoformat() in listing
    assert '<a class="tag"' not in listing
    assert 'class="note-card-tags"' not in listing

    idx = listing.rindex("Kaartstijl-notitie")
    note_id = re.findall(r'href="/notes/(\d+)/edit"', listing[:idx])[-1]
    edit_page = logged_in_client.get(f"/notes/{note_id}/edit").text
    assert 'value="werk"' in edit_page

    logged_in_client.post("/notes/bulk-delete", data={"note_ids": note_id})


def test_note_card_exposes_tag_hue_for_themes_like_bubbles(logged_in_client):
    """row_tint_style zet --tag-hue op de kaart zelf (gebruikt door het "bubbles"-thema
    voor een volle kleur) -- ook al zijn tags zelf niet zichtbaar op de kaart (zie
    test_note_card_shows_date_but_not_tags), de variabele staat er wel als de notitie een
    tag heeft."""
    logged_in_client.post("/notes", data={"title": "Notitie met tag-hue", "content": "", "tags": "hue-test"})
    logged_in_client.post("/notes", data={"title": "Notitie zonder tag-hue", "content": "", "tags": ""})
    listing = logged_in_client.get("/notes").text

    idx = listing.index("Notitie met tag-hue")
    card_start = listing.rindex('<div class="note-card"', 0, idx)
    card_end = listing.index(">", card_start)
    assert "--tag-hue" in listing[card_start:card_end]

    idx2 = listing.index("Notitie zonder tag-hue")
    card_start2 = listing.rindex('<div class="note-card"', 0, idx2)
    card_end2 = listing.index(">", card_start2)
    assert "--tag-hue" not in listing[card_start2:card_end2]

    ids = re.findall(r'href="/notes/(\d+)/edit"', listing)
    logged_in_client.post("/notes/bulk-delete", data={"note_ids": ids})


def test_note_title_is_optional_and_taken_from_first_line(logged_in_client):
    logged_in_client.post("/notes", data={"title": "", "content": "<p>Idee uit eerste regel</p><p>meer</p>", "tags": ""})
    assert "Idee uit eerste regel</a>" in logged_in_client.get("/notes").text

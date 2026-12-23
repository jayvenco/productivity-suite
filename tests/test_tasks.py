import re
from datetime import UTC, date, datetime, timedelta

from app.database import SessionLocal
from app.models.task import Task


def test_create_and_list_task(logged_in_client):
    response = logged_in_client.post(
        "/tasks",
        data={"title": "Test taak", "description": "Iets doen", "deadline": "", "tags": "werk, later"},
        follow_redirects=False,
    )
    assert response.status_code == 303

    listing = logged_in_client.get("/tasks")
    assert listing.status_code == 200
    assert "Test taak" in listing.text
    assert "werk" in listing.text


def test_bare_url_in_description_is_auto_linked(logged_in_client):
    """De rich-text-editor stuurt HTML; kale URL's worden bij het opslaan aanklikbaar gemaakt."""
    logged_in_client.post(
        "/tasks",
        data={
            "title": "Linktest taak",
            "description": "<p>Zie www.mondschoon.nl voor meer info</p>",
            "deadline": "",
            "tags": "",
        },
    )
    with SessionLocal() as db:
        task = db.query(Task).filter(Task.title == "Linktest taak").order_by(Task.id.desc()).first()
        assert '<a href="http://www.mondschoon.nl"' in task.description
        db.delete(task)
        db.commit()


def test_task_requires_login(client):
    response = client.get("/tasks", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_priority_task_shown_and_sorted_first(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Normale taak", "description": "", "deadline": "", "tags": ""})
    logged_in_client.post(
        "/tasks",
        data={"title": "Belangrijke taak", "description": "", "deadline": "", "tags": "", "priority": "true"},
    )

    listing = logged_in_client.get("/tasks").text
    assert "priority-star" in listing
    assert listing.index("Belangrijke taak") < listing.index("Normale taak")


def test_daily_task_gets_daily_card_class(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Gewone taak", "description": "", "deadline": "", "tags": ""})
    logged_in_client.post(
        "/tasks",
        data={"title": "Dagelijkse taak", "description": "", "deadline": "", "tags": "", "daily_task": "true"},
    )

    listing = logged_in_client.get("/tasks").text
    assert "task-card-daily" in listing
    assert "daily-task-badge" not in listing  # geen ster meer; het afvinkrondje pulseert via CSS

    idx = listing.rindex("Dagelijkse taak")
    task_id = re.findall(r'href="/tasks/(\d+)/edit"', listing[:idx])[-1]
    edit_page = logged_in_client.get(f"/tasks/{task_id}/edit").text
    assert re.search(r'name="daily_task"[^>]*checked', edit_page)


def test_deadline_warning_badge_for_near_deadline(logged_in_client):
    near_deadline = (date.today() + timedelta(days=2)).isoformat()
    logged_in_client.post(
        "/tasks",
        data={"title": "Bijna deadline", "description": "", "deadline": near_deadline, "tags": ""},
    )
    listing = logged_in_client.get("/tasks").text
    assert "badge-warning" in listing


def test_task_card_shows_description_preview(logged_in_client):
    logged_in_client.post(
        "/tasks",
        data={
            "title": "Met beschrijving",
            "description": "Dit is een langere beschrijving die afgekapt moet worden",
            "deadline": "",
            "tags": "",
        },
    )
    listing = logged_in_client.get("/tasks").text
    assert '<span class="task-card-preview">Dit is een langere b…</span>' in listing


def test_task_card_hides_preview_without_description(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Kaart zonder beschrijving", "description": "", "deadline": "", "tags": ""}
    )
    listing = logged_in_client.get("/tasks").text
    # Andere taken in dezelfde lijst kunnen wél een beschrijving (en dus preview)
    # hebben -- scope de check tot de kaart van déze taak, niet de hele pagina.
    title_idx = listing.index("Kaart zonder beschrijving")
    card_start = listing.rindex('<div class="task-card', 0, title_idx)
    next_card = listing.find('<div class="task-card', title_idx)
    card_html = listing[card_start : next_card if next_card != -1 else len(listing)]
    assert "task-card-preview" not in card_html


def test_sort_by_title(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Zebra", "description": "", "deadline": "", "tags": ""})
    logged_in_client.post("/tasks", data={"title": "Aap", "description": "", "deadline": "", "tags": ""})

    listing = logged_in_client.get("/tasks?sort=title").text
    assert listing.index("Aap") < listing.index("Zebra")


def test_group_by_tag_creates_group_headings(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Werktaak", "description": "", "deadline": "", "tags": "werk"}
    )
    logged_in_client.post(
        "/tasks", data={"title": "Privetaak", "description": "", "deadline": "", "tags": "prive"}
    )
    logged_in_client.post(
        "/tasks", data={"title": "Losse taak", "description": "", "deadline": "", "tags": ""}
    )

    listing = logged_in_client.get("/tasks?group_by=tag").text
    assert "task-group-heading" in listing
    assert "Werktaak" in listing
    assert "Privetaak" in listing
    assert "Zonder tag" in listing
    assert "Losse taak" in listing


def test_each_tag_gets_a_distinct_color(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Kleurtest", "description": "", "deadline": "", "tags": "alfa, beta"}
    )
    listing = logged_in_client.get("/tasks").text
    assert "hsl(" in listing
    # Twee verschillende tags -> minstens twee verschillende hue-waarden in de badges.
    hues = set(re.findall(r"hsl\((\d+),", listing))
    assert len(hues) >= 2


def test_tag_badge_exposes_hue_as_custom_property(logged_in_client):
    """badge_style zet --tag-hue i.p.v. een kant-en-klare background-color, zodat
    een thema (zoals anchor-solid) zelf de transparantie kan overschrijven."""
    logged_in_client.post("/tasks", data={"title": "Custom-property-test", "description": "", "deadline": "", "tags": "gamma"})
    listing = logged_in_client.get("/tasks").text
    assert "--tag-hue:" in listing


def test_filter_by_single_tag(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Werktaak", "description": "", "deadline": "", "tags": "werk"})
    logged_in_client.post("/tasks", data={"title": "Privetaak", "description": "", "deadline": "", "tags": "prive"})

    filtered = logged_in_client.get("/tasks?tags=werk").text
    assert "Werktaak" in filtered
    assert "Privetaak" not in filtered


def test_filter_by_multiple_tags_is_or(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Werktaak", "description": "", "deadline": "", "tags": "werk"})
    logged_in_client.post("/tasks", data={"title": "Privetaak", "description": "", "deadline": "", "tags": "prive"})
    logged_in_client.post("/tasks", data={"title": "Sporttaak", "description": "", "deadline": "", "tags": "sport"})

    filtered = logged_in_client.get("/tasks?tags=werk&tags=prive").text
    assert "Werktaak" in filtered
    assert "Privetaak" in filtered
    assert "Sporttaak" not in filtered


def test_tag_filter_checkboxes_listed_and_checked(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Werktaak", "description": "", "deadline": "", "tags": "werk"})

    page = logged_in_client.get("/tasks?tags=werk").text
    assert 'class="task-tag-filter"' in page
    assert 'name="tags" value="werk"' in page
    checkbox = re.search(r'<input type="checkbox" name="tags" value="werk"[^>]*>', page).group(0)
    assert "checked" in checkbox


def test_task_card_has_no_tag_color_tint(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Geen tint", "description": "", "deadline": "", "tags": "werk"}
    )
    listing = logged_in_client.get("/tasks").text
    # De kaart zelf mag geen inline achtergrondkleur krijgen op basis van de tag --
    # de tag-badge en de filter-checkbox mogen wel gekleurd zijn.
    assert not re.search(r'class="task-card[^"]*"[^>]*style="[^"]*hsla', listing)


def test_task_group_headings_are_toggle_buttons(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Werktaak", "description": "", "deadline": "", "tags": "werk"})

    listing = logged_in_client.get("/tasks?group_by=tag").text
    assert 'data-group-toggle="werk"' in listing
    assert 'data-group-block="werk"' in listing


def _task_id_for_title(html: str, title: str) -> str:
    """Zoekt het taak-id horend bij deze titel. Zoekt terug vanaf de titel naar de
    dichtstbijzijnde voorgaande edit-link, i.p.v. voorwaarts (dat zou per ongeluk
    het id van een eerdere kaart kunnen pakken als er meerdere zijn)."""
    idx = html.index(title)
    matches = list(re.finditer(r'href="/tasks/(\d+)/edit"', html[:idx]))
    assert matches, f"Taak met titel {title!r} niet gevonden"
    return matches[-1].group(1)


def test_toggle_done_marks_task_done_and_back(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Snel afvinken", "description": "", "deadline": "", "tags": ""})
    listing = logged_in_client.get("/tasks").text
    task_id = _task_id_for_title(listing, "Snel afvinken")

    response = logged_in_client.post(f"/tasks/{task_id}/toggle-done", follow_redirects=False)
    assert response.status_code == 303

    after_done = logged_in_client.get("/tasks").text
    assert "task-card-done" in after_done

    logged_in_client.post(f"/tasks/{task_id}/toggle-done")
    after_reopen = logged_in_client.get("/tasks").text
    assert "task-card-done" not in after_reopen


def test_toggle_done_preserves_sort_and_group_by(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Behoud filter", "description": "", "deadline": "", "tags": "werk"}
    )
    listing = logged_in_client.get("/tasks?sort=title&group_by=tag").text
    task_id = _task_id_for_title(listing, "Behoud filter")

    response = logged_in_client.post(
        f"/tasks/{task_id}/toggle-done",
        data={"sort": "title", "group_by": "tag"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    location = response.headers["location"]
    assert "sort=title" in location
    assert "group_by=tag" in location

    # Terugzetten voor eventuele volgende tests in deze module.
    logged_in_client.post(f"/tasks/{task_id}/toggle-done")


def test_task_card_whole_card_is_clickable_to_edit(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Klikbare kaart", "description": "", "deadline": "", "tags": ""})
    listing = logged_in_client.get("/tasks").text
    task_id = _task_id_for_title(listing, "Klikbare kaart")
    assert f'data-href="/tasks/{task_id}/edit"' in listing


def test_open_task_shows_pomodoro_focus_button(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Focustaak", "description": "", "deadline": "", "tags": ""})
    listing = logged_in_client.get("/tasks").text
    task_id = _task_id_for_title(listing, "Focustaak")
    assert f'data-task-id="{task_id}"' in listing

    edit_page = logged_in_client.get(f"/tasks/{task_id}/edit").text
    assert "Pomodoro starten" in edit_page


def test_done_task_hides_pomodoro_focus_button(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Afgeronde taak", "description": "", "deadline": "", "tags": ""})
    listing = logged_in_client.get("/tasks").text
    task_id = _task_id_for_title(listing, "Afgeronde taak")
    logged_in_client.post(f"/tasks/{task_id}/toggle-done")

    listing_after = logged_in_client.get("/tasks").text
    title_pos = listing_after.index("Afgeronde taak")
    card_start = listing_after.rindex('class="task-card ', 0, title_pos)
    card_end = listing_after.index("</div>\n</div>\n", title_pos)
    card_html = listing_after[card_start:card_end]
    assert f'data-task-id="{task_id}"' not in card_html

    edit_page = logged_in_client.get(f"/tasks/{task_id}/edit").text
    assert "Pomodoro starten" not in edit_page

    # Terugzetten voor eventuele volgende tests in deze module.
    logged_in_client.post(f"/tasks/{task_id}/toggle-done")


def test_toggle_done_sets_and_clears_completed_at(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Completed-at test", "description": "", "deadline": "", "tags": ""}
    )
    listing = logged_in_client.get("/tasks").text
    task_id = _task_id_for_title(listing, "Completed-at test")

    logged_in_client.post(f"/tasks/{task_id}/toggle-done")
    with SessionLocal() as db:
        task = db.get(Task, int(task_id))
        assert task.completed_at is not None

    logged_in_client.post(f"/tasks/{task_id}/toggle-done")
    with SessionLocal() as db:
        task = db.get(Task, int(task_id))
        assert task.completed_at is None


def _make_done_task(client, title, completed_ago, archived_ago=None):
    client.post("/tasks", data={"title": title, "description": "", "deadline": "", "tags": ""})
    task_id = _task_id_for_title(client.get("/tasks").text, title)
    client.post(f"/tasks/{task_id}/toggle-done")
    now = datetime.now(UTC).replace(tzinfo=None)
    with SessionLocal() as db:
        task = db.get(Task, int(task_id))
        task.completed_at = now - completed_ago
        if archived_ago is not None:
            task.archived_at = now - archived_ago
        db.commit()
    return task_id


def test_done_task_older_than_8_hours_is_archived_not_deleted(logged_in_client):
    task_id = _make_done_task(logged_in_client, "Oude afgeronde taak", timedelta(hours=9))

    assert "Oude afgeronde taak" not in logged_in_client.get("/tasks").text
    assert "Oude afgeronde taak" in logged_in_client.get("/tasks/archive").text
    with SessionLocal() as db:
        assert db.get(Task, int(task_id)).archived_at is not None

    logged_in_client.post(f"/tasks/{task_id}/delete")


def test_done_task_within_8_hours_is_kept(logged_in_client):
    task_id = _make_done_task(logged_in_client, "Net afgeronde taak", timedelta(hours=2))

    assert "Net afgeronde taak" in logged_in_client.get("/tasks").text
    assert "Net afgeronde taak" not in logged_in_client.get("/tasks/archive").text

    # Opruimen: niet laten liggen als "recent done", anders vervuilt dat brede
    # "task-card-done"-asserts in andere tests in deze gedeelde testrun.
    logged_in_client.post(f"/tasks/{task_id}/delete")


def test_archived_task_older_than_30_days_is_purged(logged_in_client):
    task_id = _make_done_task(
        logged_in_client, "Verlopen archieftaak", timedelta(days=40), archived_ago=timedelta(days=31)
    )

    assert "Verlopen archieftaak" not in logged_in_client.get("/tasks/archive").text
    with SessionLocal() as db:
        assert db.get(Task, int(task_id)) is None


def test_restore_archived_task(logged_in_client):
    task_id = _make_done_task(logged_in_client, "Terug te halen taak", timedelta(hours=10))
    assert "Terug te halen taak" in logged_in_client.get("/tasks/archive").text

    response = logged_in_client.post(f"/tasks/{task_id}/restore", follow_redirects=False)
    assert response.status_code == 303

    assert "Terug te halen taak" not in logged_in_client.get("/tasks/archive").text
    assert "Terug te halen taak" in logged_in_client.get("/tasks").text
    with SessionLocal() as db:
        task = db.get(Task, int(task_id))
        assert task.archived_at is None
        assert task.completed_at is None

    logged_in_client.post(f"/tasks/{task_id}/delete")


def test_task_not_touched_in_7_days_gets_stale_class(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Oude niet-aangeraakte taak", "description": "", "deadline": "", "tags": ""}
    )
    listing = logged_in_client.get("/tasks").text
    task_id = _task_id_for_title(listing, "Oude niet-aangeraakte taak")

    with SessionLocal() as db:
        task = db.get(Task, int(task_id))
        task.updated_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=8)
        db.commit()

    listing_after = logged_in_client.get("/tasks").text
    title_pos = listing_after.index("Oude niet-aangeraakte taak")
    card_start = listing_after.rindex('class="task-card ', 0, title_pos)
    card_end = listing_after.index(">", card_start)
    assert "task-card-stale" in listing_after[card_start:card_end]

    logged_in_client.post(f"/tasks/{task_id}/delete")


def test_recently_touched_task_is_not_marked_stale(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Verse taak", "description": "", "deadline": "", "tags": ""}
    )
    listing = logged_in_client.get("/tasks").text
    title_pos = listing.index("Verse taak")
    card_start = listing.rindex('class="task-card ', 0, title_pos)
    card_end = listing.index(">", card_start)
    assert "task-card-stale" not in listing[card_start:card_end]

    task_id = _task_id_for_title(listing, "Verse taak")
    logged_in_client.post(f"/tasks/{task_id}/delete")


def test_ticker_requires_login(client):
    response = client.get("/tasks/ticker", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_ticker_only_includes_priority_tasks(logged_in_client):
    logged_in_client.post(
        "/tasks",
        data={"title": "Ticker prioriteit taak", "description": "", "deadline": "", "tags": "", "priority": "true"},
    )
    logged_in_client.post(
        "/tasks", data={"title": "Ticker gewone taak", "description": "", "deadline": "", "tags": ""}
    )
    listing = logged_in_client.get("/tasks").text
    done_id = _task_id_for_title(listing, "Ticker gewone taak")

    response = logged_in_client.get("/tasks/ticker")
    assert response.status_code == 200
    titles = [t["title"] for t in response.json()]
    assert "Ticker prioriteit taak" in titles
    assert "Ticker gewone taak" not in titles

    priority_id = _task_id_for_title(listing, "Ticker prioriteit taak")
    logged_in_client.post(f"/tasks/{priority_id}/delete")
    logged_in_client.post(f"/tasks/{done_id}/delete")


def test_ticker_excludes_done_priority_tasks(logged_in_client):
    logged_in_client.post(
        "/tasks",
        data={"title": "Ticker afgeronde prioriteit", "description": "", "deadline": "", "tags": "", "priority": "true"},
    )
    listing = logged_in_client.get("/tasks").text
    task_id = _task_id_for_title(listing, "Ticker afgeronde prioriteit")
    logged_in_client.post(f"/tasks/{task_id}/toggle-done")

    response = logged_in_client.get("/tasks/ticker")
    titles = [t["title"] for t in response.json()]
    assert "Ticker afgeronde prioriteit" not in titles

    # Opruimen: een afgeronde taak zou anders pas na 4 dagen vanzelf verdwijnen (zie de
    # eerdere done-task-cleanup-tests), en zou tot die tijd brede "task-card-done"-checks
    # in andere tests in deze gedeelde testrun kunnen laten falen.
    logged_in_client.post(f"/tasks/{task_id}/delete")


def test_task_card_exposes_tag_hue_for_themes_like_bubbles(logged_in_client):
    """row_tint_style zet --tag-hue op de kaart zelf (gebruikt door het "bubbles"-thema
    voor een volle kleur) -- de standaard-thema's doen er zelf niets zichtbaars mee, maar
    de variabele moet er wel staan zodra de taak een tag heeft."""
    logged_in_client.post(
        "/tasks", data={"title": "Taak met tag-hue", "description": "", "deadline": "", "tags": "hue-test"}
    )
    logged_in_client.post(
        "/tasks", data={"title": "Taak zonder tag-hue", "description": "", "deadline": "", "tags": ""}
    )
    listing = logged_in_client.get("/tasks").text

    idx = listing.index("Taak met tag-hue")
    card_start = listing.rindex('class="task-card ', 0, idx)
    card_end = listing.index(">", card_start)
    assert "--tag-hue" in listing[card_start:card_end]

    idx2 = listing.index("Taak zonder tag-hue")
    card_start2 = listing.rindex('class="task-card ', 0, idx2)
    card_end2 = listing.index(">", card_start2)
    assert "--tag-hue" not in listing[card_start2:card_end2]

    for title in ("Taak met tag-hue", "Taak zonder tag-hue"):
        listing = logged_in_client.get("/tasks").text
        task_id = _task_id_for_title(listing, title)
        logged_in_client.post(f"/tasks/{task_id}/delete")


def test_tasks_split_into_daily_and_rest_columns_grouped_by_first_tag(logged_in_client):
    logged_in_client.post(
        "/tasks",
        data={"title": "Kolom-dagtaak", "description": "", "deadline": "", "tags": "zzz, kolomtag", "daily_task": "true"},
    )
    logged_in_client.post(
        "/tasks", data={"title": "Kolom-overig", "description": "", "deadline": "", "tags": "kolomtag"}
    )
    page = logged_in_client.get("/tasks").text

    daily_col = page[page.index("Dagtaken <span"): page.index("Overig <span")]
    rest_col = page[page.index("Overig <span"):]
    assert "Kolom-dagtaak" in daily_col and "Kolom-dagtaak" not in rest_col
    assert "Kolom-overig" in rest_col and "Kolom-overig" not in daily_col
    # onder de eerste tag (alfabetisch) en niet dubbel onder "zzz"
    assert 'data-group-toggle="daily:kolomtag"' in daily_col
    assert 'data-group-toggle="daily:zzz"' not in daily_col

    for title in ["Kolom-dagtaak", "Kolom-overig"]:
        task_id = _task_id_for_title(page, title)
        logged_in_client.post(f"/tasks/{task_id}/delete")


def test_priority_task_gets_priority_card_class(logged_in_client):
    logged_in_client.post(
        "/tasks", data={"title": "Prio-lint-taak", "description": "", "deadline": "", "tags": "", "priority": "true"}
    )
    logged_in_client.post("/tasks", data={"title": "Geen-prio-lint-taak", "description": "", "deadline": "", "tags": ""})
    page = logged_in_client.get("/tasks").text

    def card_classes(title):
        start = page.rindex('<div class="task-card ', 0, page.index(title))
        return page[start: page.index(">", start)]

    assert "task-card-priority" in card_classes("Prio-lint-taak")
    assert "task-card-priority" not in card_classes("Geen-prio-lint-taak")
    for title in ["Prio-lint-taak", "Geen-prio-lint-taak"]:
        idx = page.index(title)
        task_id = re.findall(r'href="/tasks/(\d+)/edit"', page[:idx])[-1]
        logged_in_client.post(f"/tasks/{task_id}/delete")


def test_done_tasks_are_grouped_below_divider(logged_in_client):
    logged_in_client.post("/tasks", data={"title": "Nog open XYZ", "description": "", "deadline": "", "tags": ""})
    logged_in_client.post("/tasks", data={"title": "Klaar ABC", "description": "", "deadline": "", "tags": ""})
    task_id = _task_id_for_title(logged_in_client.get("/tasks").text, "Klaar ABC")
    logged_in_client.post(f"/tasks/{task_id}/toggle-done")

    page = logged_in_client.get("/tasks").text
    assert "task-done-divider" in page
    divider = page.index("task-done-divider")
    assert page.index("Nog open XYZ") < divider < page.index("Klaar ABC")


def test_task_preview_shows_full_sanitized_description(logged_in_client):
    logged_in_client.post(
        "/tasks",
        data={"title": "Preview-taak", "description": "<p>Begin en een heel lang einde-van-de-preview</p><script>x()</script>"},
    )
    listing = logged_in_client.get("/tasks").text
    assert 'class="task-preview"' in listing
    task_id = re.findall(r'href="/tasks/(\d+)/edit"', listing[: listing.rindex("Preview-taak")])[-1]
    preview = logged_in_client.get(f"/tasks/{task_id}/preview").text
    assert "einde-van-de-preview" in preview and "<script>" not in preview
    logged_in_client.post(f"/tasks/{task_id}/delete")
    assert logged_in_client.get(f"/tasks/{task_id}/preview").status_code == 404

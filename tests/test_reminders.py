from datetime import date, datetime, timedelta

from app.database import SessionLocal
from app.models.reminder import Reminder
from app.models.user import User
from app.services import reminders as service


def _create(client, **data):
    form = {"title": "Tandarts bellen", "on": "2099-03-05", "at": "14:30", "tz": "Europe/Amsterdam",
            "repeat": "none", "send_email": "true", **data}
    return client.post("/reminders", data=form, follow_redirects=False)


def _only_reminder(db):
    return db.query(Reminder).order_by(Reminder.id.desc()).first()


def test_next_fire_handles_timezone_dst_and_month_end():
    start = datetime(2027, 1, 31, 9, 0)
    assert service.next_fire_utc(start, "none", "Europe/Amsterdam", datetime(2027, 1, 1)) == datetime(2027, 1, 31, 8, 0)
    assert service.next_fire_utc(start, "monthly", "Europe/Amsterdam", datetime(2027, 2, 1)) == datetime(2027, 2, 28, 8, 0)
    # zomertijd: zelfde lokale tijd, een uur eerder in UTC
    assert service.next_fire_utc(start, "daily", "Europe/Amsterdam", datetime(2027, 7, 1)) == datetime(2027, 7, 1, 7, 0)
    assert service.next_fire_utc(start, "none", "Europe/Amsterdam", datetime(2027, 2, 1)) is None


def test_reminder_shows_on_calendar_and_fires_popup_and_mail(logged_in_client, monkeypatch):
    sent = []
    monkeypatch.setattr(service, "send_mail", lambda user, subject, body: sent.append((subject, body)))
    assert _create(logged_in_client).status_code == 303
    assert "Tandarts bellen" in logged_in_client.get("/calendar?year=2099&month=3").text

    with SessionLocal() as db:
        user = db.query(User).filter(User.username == "admin").first()
        user.smtp_user, user.smtp_password = "a@example.com", "x"
        db.commit()
        service.process_due(db, datetime(2099, 3, 5, 13, 0))
        assert sent == []  # 14:30 in Amsterdam is 13:30 UTC
        service.process_due(db, datetime(2099, 3, 5, 13, 30))
        service.process_due(db, datetime(2099, 3, 5, 13, 31))
        item_id = _only_reminder(db).id
    assert len(sent) == 1 and "Tandarts bellen" in sent[0][0]
    popups = logged_in_client.get("/reminders/due").json()
    assert popups == [{"id": item_id, "title": "Tandarts bellen", "message": "", "when": "05-03-2099 14:30"}]

    logged_in_client.post(f"/reminders/{item_id}/snooze", data={"minutes": 10})
    assert logged_in_client.get("/reminders/due").json() == []
    with SessionLocal() as db:
        service.process_due(db, service.utc_now() + timedelta(minutes=11))
    assert len(logged_in_client.get("/reminders/due").json()) == 1
    logged_in_client.post(f"/reminders/{item_id}/dismiss")
    assert logged_in_client.get("/reminders/due").json() == []

    logged_in_client.post(f"/reminders/{item_id}/delete")
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == "admin").first()
        user.smtp_user = user.smtp_password = None
        db.commit()


def test_weekly_reminder_appears_on_every_week_and_past_one_off_is_refused(logged_in_client):
    assert _create(logged_in_client, on="2000-01-01").status_code == 400
    _create(logged_in_client, on="2099-03-05", repeat="weekly")
    with SessionLocal() as db:
        item = _only_reminder(db)
        assert service.dates_between(item, date(2099, 3, 1), date(2099, 3, 31)) == [
            date(2099, 3, day) for day in (5, 12, 19, 26)
        ]
        item_id = item.id
    logged_in_client.post(f"/reminders/{item_id}/delete")


def test_mail_password_is_never_sent_back_to_the_browser(logged_in_client):
    logged_in_client.post("/account/reminder-mail", data={"smtp_user": "a@example.com", "smtp_password": "abcd efgh ijkl mnop"})
    page = logged_in_client.get("/account").text
    assert "a@example.com" in page and "abcdefgh" not in page and "abcd efgh" not in page
    with SessionLocal() as db:
        assert db.query(User).filter(User.username == "admin").first().smtp_password == "abcdefghijklmnop"
    logged_in_client.post("/account/reminder-mail/clear")

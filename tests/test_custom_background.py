from app.services import backgrounds

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def test_upload_use_and_remove_own_background(logged_in_client):
    response = logged_in_client.post("/settings/background/upload", files={"image": ("x.png", PNG, "image/png")})
    assert response.status_code == 200
    page = logged_in_client.get("/notes").text
    assert 'data-background="custom"' in page and "--custom-background: url('/settings/background/image?v=" in page
    assert logged_in_client.get("/settings/background/image").content == PNG

    logged_in_client.post("/settings/background/remove")
    assert 'data-background="none"' in logged_in_client.get("/notes").text
    assert logged_in_client.get("/settings/background/image").status_code == 404


def test_upload_refuses_svg_and_too_large_files(logged_in_client, monkeypatch):
    svg = {"image": ("x.png", b"<svg onload='alert(1)'/>", "image/png")}
    assert logged_in_client.post("/settings/background/upload", files=svg).status_code == 400
    monkeypatch.setattr(backgrounds, "MAX_BYTES", 10)
    big = {"image": ("x.png", PNG, "image/png")}
    assert logged_in_client.post("/settings/background/upload", files=big).status_code == 400


def test_background_image_requires_login(client):
    response = client.get("/settings/background/image", follow_redirects=False)
    assert response.status_code != 200

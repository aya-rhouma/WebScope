from fastapi.testclient import TestClient

from server_app import app


client = TestClient(app)


def test_home() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_real_html_assets() -> None:
    page = client.get("/tests")
    assert page.status_code == 200
    assert "Cas de test HTTP réel" in page.text
    assert "public, max-age=30" in page.headers["cache-control"]

    css = client.get("/tests/assets/style.css")
    assert css.status_code == 200
    assert "text/css" in css.headers["content-type"]
    assert "public, max-age=30" in css.headers["cache-control"]

    javascript = client.get("/tests/assets/app.js")
    assert javascript.status_code == 200
    assert "javascript" in javascript.headers["content-type"]

    image = client.get("/tests/assets/link.svg")
    assert image.status_code == 200
    assert "image/svg+xml" in image.headers["content-type"]

    text = client.get("/tests/assets/sample.txt")
    assert text.status_code == 200
    assert "text/plain" in text.headers["content-type"]
    assert "texte brut" in text.text

    json_asset = client.get("/tests/assets/sample.json")
    assert json_asset.status_code == 200
    assert "application/json" in json_asset.headers["content-type"]
    assert json_asset.json()["project"] == "WebScope"

    xml_asset = client.get("/tests/assets/sample.xml")
    assert xml_asset.status_code == 200
    assert "xml" in xml_asset.headers["content-type"]
    assert "WebScope" in xml_asset.text


def test_proxy_test_page_and_assets() -> None:
    protected = client.get("/tests/proxy")
    assert protected.status_code == 403
    assert "Connexion requise" in protected.text

    login_page = client.get("/tests/proxy/login")
    assert login_page.status_code == 200
    assert "Connexion requise" in login_page.text

    login = client.post(
        "/api/login",
        json={"username": "demo", "password": "proxy123"},
    )
    assert login.status_code == 200

    page = client.get("/tests/proxy")
    assert page.status_code == 200
    assert "Vérification du proxy" in page.text
    assert "public, max-age=30" in page.headers["cache-control"]

    css = client.get("/tests/proxy/assets/style.css")
    assert css.status_code == 200
    assert "text/css" in css.headers["content-type"]

    javascript = client.get("/tests/proxy/assets/app.js")
    assert javascript.status_code == 200
    assert "javascript" in javascript.headers["content-type"]

    svg = client.get("/tests/proxy/assets/proxy.svg")
    assert svg.status_code == 200
    assert "image/svg+xml" in svg.headers["content-type"]


def test_get_products() -> None:
    response = client.get("/api/products")
    assert response.status_code == 200
    assert "products" in response.json()


def test_crud_product() -> None:
    created = client.post(
        "/api/products",
        json={"name": "Produit test", "price": 12.5},
    )
    assert created.status_code == 201
    product = created.json()
    product_id = product["id"]

    updated = client.put(
        f"/api/products/{product_id}",
        json={"name": "Produit modifié", "price": 15.0},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Produit modifié"

    deleted = client.delete(f"/api/products/{product_id}")
    assert deleted.status_code == 204

    missing = client.get(f"/api/products/{product_id}")
    assert missing.status_code == 404


def test_not_found_endpoint() -> None:
    response = client.get("/not-found")
    assert response.status_code == 404
    assert "introuvable" in response.json()["detail"]


def test_login_cookie_session_and_logout() -> None:
    login = client.post(
        "/api/login",
        json={"username": "demo", "password": "proxy123"},
    )
    assert login.status_code == 200
    assert login.json()["authenticated"] is True
    assert "myhttp_session" in login.cookies
    assert "X-MyHTTP-Set-Cookie" in login.headers
    assert "cookie_file" not in login.json()

    session = client.get("/api/session")
    assert session.status_code == 200
    assert session.json()["username"] == "demo"

    logout = client.post("/api/logout")
    assert logout.status_code == 200
    assert logout.json()["authenticated"] is False

    forbidden = client.get("/api/session")
    assert forbidden.status_code == 403


def test_proxy_auth_requires_authentication() -> None:
    missing = client.get("/api/proxy-auth")
    assert missing.status_code == 407
    assert "Proxy-Authenticate" in missing.headers

    accepted = client.get(
        "/api/proxy-auth",
        headers={"Proxy-Authorization": "Basic ZGVtbzpwcm94eTEyMw=="},
    )
    assert accepted.status_code == 200

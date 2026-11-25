"""Serveur FastAPI local utilisé pour les démonstrations HTTP."""

from pathlib import Path
import json
import secrets

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel


app = FastAPI(title="WebScope Local Server")
TEST_ASSETS_DIR = Path(__file__).parent / "tests" / "demo" / "assets"
TEST_PAGE = Path(__file__).parent / "tests" / "demo" / "index.html"
PROXY_TEST_DIR = Path(__file__).parent / "tests" / "proxy"
PROXY_TEST_ASSETS_DIR = PROXY_TEST_DIR / "assets"
PROXY_TEST_PAGE = PROXY_TEST_DIR / "index.html"
PROXY_LOGIN_PAGE = PROXY_TEST_DIR / "login.html"
COOKIE_DIR = Path(__file__).parent / "tests" / "cookies"
COOKIE_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/tests/assets", StaticFiles(directory=TEST_ASSETS_DIR), name="test-assets")
app.mount("/tests/proxy/assets", StaticFiles(directory=PROXY_TEST_ASSETS_DIR), name="proxy-test-assets")

products = [
    {"id": 1, "name": "Clavier", "price": 79.90},
    {"id": 2, "name": "Souris", "price": 39.90},
]


@app.middleware("http")
async def add_test_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/tests/proxy" and not response.headers.get("set-cookie"):
        response.headers["Cache-Control"] = "no-store"
        return response
    if request.method == "GET" and (
        request.url.path == "/"
        or request.url.path == "/tests"
        or request.url.path == "/tests/proxy"
        or request.url.path.startswith("/tests/proxy/")
        or request.url.path.startswith("/tests/assets/")
        or request.url.path == "/favicon.ico"
    ):
        response.headers["Cache-Control"] = "public, max-age=30"
        response.headers["X-MyHTTP-Demo-Cacheable"] = "true"
    return response


class ProductCreate(BaseModel):
    name: str
    price: float


class ProductUpdate(BaseModel):
    name: str | None = None
    price: float | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


@app.get("/", response_class=HTMLResponse)
def home() -> str:
    return """
    <!doctype html>
    <html lang="fr">
      <head><meta charset="utf-8"><title>MyHTTP Local Server</title></head>
      <body style="font-family:system-ui;padding:24px">
        <h1>Serveur local MyHTTP</h1>
        <p>Endpoints disponibles : <code>/api/products</code></p>
      </body>
    </html>
    """


@app.get("/tests")
def test_page() -> FileResponse:
    return FileResponse(TEST_PAGE, media_type="text/html")


@app.get("/tests/proxy")
def proxy_test_page(request: Request) -> FileResponse:
    token = request.cookies.get("myhttp_session")
    if not token:
        raise HTTPException(
            status_code=403,
            detail="Connexion requise: ouvrir /tests/proxy/login",
        )
    cookie_file = COOKIE_DIR / f"{token}.json"
    if not cookie_file.is_file():
        raise HTTPException(status_code=403, detail="Session invalide ou expirée")
    return FileResponse(PROXY_TEST_PAGE, media_type="text/html")


@app.get("/tests/proxy/login")
def proxy_login_page() -> FileResponse:
    return FileResponse(PROXY_LOGIN_PAGE, media_type="text/html")


@app.get("/favicon.ico")
def favicon() -> FileResponse:
    return FileResponse(
        TEST_ASSETS_DIR / "link.svg",
        media_type="image/svg+xml",
    )


@app.get("/api/products")
def get_products() -> JSONResponse:
    return JSONResponse({"products": products}, headers={"Cache-Control": "public, max-age=30"})


@app.post("/api/products", status_code=201)
def create_product(product: ProductCreate) -> dict:
    created = {"id": max((item["id"] for item in products), default=0) + 1,
               "name": product.name, "price": product.price}
    products.append(created)
    return created


@app.get("/api/products/{product_id}")
def get_product(product_id: int) -> dict:
    for product in products:
        if product["id"] == product_id:
            return product
    raise HTTPException(status_code=404, detail="Produit introuvable")


@app.put("/api/products/{product_id}")
def update_product(product_id: int, update: ProductUpdate) -> dict:
    for product in products:
        if product["id"] == product_id:
            if update.name is not None:
                product["name"] = update.name
            if update.price is not None:
                product["price"] = update.price
            return product
    raise HTTPException(status_code=404, detail="Produit introuvable")


@app.delete("/api/products/{product_id}", status_code=204)
def delete_product(product_id: int) -> None:
    for index, product in enumerate(products):
        if product["id"] == product_id:
            del products[index]
            return
    raise HTTPException(status_code=404, detail="Produit introuvable")


@app.get("/api/etag")
def get_etag(request: Request) -> JSONResponse:
    etag = '"myhttp-etag-v1"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "public, max-age=30"})
    return JSONResponse(
        {"message": "Réponse contrôlée par ETag"},
        headers={"ETag": etag, "Cache-Control": "public, max-age=30"},
    )


@app.get("/not-found")
def not_found() -> None:
    raise HTTPException(status_code=404, detail="Ressource locale introuvable")


@app.post("/api/login")
def login(credentials: LoginRequest) -> JSONResponse:
    if credentials.username != "demo" or credentials.password != "proxy123":
        return JSONResponse(
            status_code=401,
            content={"detail": "Identifiants incorrects"},
        )

    token = secrets.token_hex(16)
    cookie_file = COOKIE_DIR / f"{token}.json"
    cookie_file.write_text(
        json.dumps({
            "username": credentials.username,
            "token": token,
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    response = JSONResponse({
        "authenticated": True,
        "username": credentials.username,
    })
    response.set_cookie(
        "myhttp_session",
        token,
        max_age=3600,
        httponly=True,
        samesite="lax",
        path="/",
    )
    set_cookie_value = f"myhttp_session={token}; Max-Age=3600; HttpOnly; SameSite=lax; Path=/"
    response.headers["X-MyHTTP-Set-Cookie"] = set_cookie_value
    response.headers["X-MyHTTP-Cookie-Name"] = "myhttp_session"
    response.headers["X-MyHTTP-Cookie-Value"] = token
    response.headers["X-MyHTTP-Cookie-Domain"] = "127.0.0.1"
    response.headers["X-MyHTTP-Cookie-Path"] = "/"
    response.headers["X-MyHTTP-Cookie-Max-Age"] = "3600"
    response.headers["X-MyHTTP-Cookie-HttpOnly"] = "true"
    response.headers["X-MyHTTP-Cookie-Secure"] = "false"
    response.headers["X-MyHTTP-Cookie-SameSite"] = "lax"
    return response


@app.get("/api/session")
def session(request: Request) -> JSONResponse:
    token = request.cookies.get("myhttp_session")
    if not token:
        raise HTTPException(status_code=403, detail="Connexion requise")

    cookie_file = COOKIE_DIR / f"{token}.json"
    if not cookie_file.is_file():
        raise HTTPException(status_code=403, detail="Session invalide ou expirée")

    data = json.loads(cookie_file.read_text(encoding="utf-8"))
    return JSONResponse({
        "authenticated": True,
        "username": data["username"],
    })


@app.post("/api/logout")
def logout(request: Request) -> JSONResponse:
    token = request.cookies.get("myhttp_session")
    if token:
        cookie_file = COOKIE_DIR / f"{token}.json"
        if cookie_file.is_file():
            cookie_file.unlink()

    response = JSONResponse({
        "authenticated": False,
        "message": "Session supprimée",
    })
    response.delete_cookie("myhttp_session", path="/")
    response.headers["X-MyHTTP-Set-Cookie"] = "myhttp_session=; expires=Thu, 01 Jan 1970 00:00:00 GMT; HttpOnly; SameSite=lax; Path=/"
    response.headers["X-MyHTTP-Cookie-Name"] = "myhttp_session"
    response.headers["X-MyHTTP-Cookie-Value"] = ""
    response.headers["X-MyHTTP-Cookie-Domain"] = "127.0.0.1"
    response.headers["X-MyHTTP-Cookie-Path"] = "/"
    response.headers["X-MyHTTP-Cookie-Max-Age"] = "0"
    response.headers["X-MyHTTP-Cookie-HttpOnly"] = "true"
    response.headers["X-MyHTTP-Cookie-Secure"] = "false"
    response.headers["X-MyHTTP-Cookie-SameSite"] = "lax"
    return response


@app.get("/api/proxy-auth")
def proxy_auth(request: Request) -> JSONResponse:
    proxy_authorization = request.headers.get("proxy-authorization")
    authorization = request.headers.get("authorization")
    if not proxy_authorization and not authorization:
        return JSONResponse(
            status_code=407,
            content={"detail": "Authentification proxy requise"},
            headers={"Proxy-Authenticate": 'Basic realm="MyHTTP Proxy Demo"'},
        )
    return JSONResponse({
        "authenticated": True,
        "method": "Proxy-Authorization" if proxy_authorization else "Authorization",
    })

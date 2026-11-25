const result = document.querySelector("#proxy-result");
const exchangeLog = document.querySelector("#exchange-log");
const cacheSummary = document.querySelector("#cache-summary");
const cookieStatus = document.querySelector("#cookie-status");

async function proxyRequest(name, url, options = {}) {
  const started = performance.now();
  result.textContent = `Chargement ${name}...`;

  try {
    const response = await fetch(url, options);
    const elapsed = Math.round(performance.now() - started);
    const body = await response.text();
    const cacheStatus =
      response.headers.get("x-myhttp-cache") ||
      "absent";
    const origin =
      response.headers.get("x-myhttp-origin") ||
      "serveur";
    const proxy =
      response.headers.get("x-myhttp-proxy") ||
      "non transmis";

    cacheSummary.textContent = cacheStatus;

    const details = [
      `Scénario: ${name}`,
      `URL: ${url}`,
      `Statut: HTTP ${response.status} ${response.statusText}`,
      `Durée navigateur: ${elapsed} ms`,
      `Durée proxy: ${response.headers.get("x-myhttp-duration-ms") || "indisponible"} ms`,
      `Cache: ${cacheStatus}`,
      `Origine: ${origin}`,
      `Proxy: ${proxy}`,
      `Content-Type: ${response.headers.get("content-type") || "aucun"}`,
      `Cache-Control: ${response.headers.get("cache-control") || "aucun"}`,
      `ETag: ${response.headers.get("etag") || "aucun"}`,
      `Set-Cookie visible: ${response.headers.get("x-myhttp-set-cookie") || "aucun"}`,
      "",
      body || "(corps vide)",
    ].join("\n");

    result.textContent = details;

    const exchange = document.createElement("article");
    exchange.className = `exchange${response.ok ? "" : " error"}`;
    exchange.innerHTML =
      `<strong>${response.status}</strong>` +
      `<span>${name}<br><small>${url}</small></span>` +
      `<b>${cacheStatus} · ${elapsed} ms</b>`;
    exchangeLog.prepend(exchange);
  } catch (error) {
    cacheSummary.textContent = "Erreur réseau";
    result.textContent = `Erreur réseau: ${error.message}`;
  }
}

const tests = {
  html: () => proxyRequest("HTML", "/tests"),
  css: () => proxyRequest("CSS", "/tests/proxy/assets/style.css"),
  javascript: () => proxyRequest("JavaScript", "/tests/proxy/assets/app.js"),
  json: () => proxyRequest("JSON", "/tests/proxy/assets/sample.json"),
  svg: () => proxyRequest("SVG", "/tests/proxy/assets/proxy.svg"),
  products: () => proxyRequest("Produits", "/api/products"),
  missing: () => proxyRequest("Erreur 404", "/404-proxy-test"),
  "no-store": () => proxyRequest(
    "Contournement du cache",
    "/api/products",
    { headers: { "Cache-Control": "no-store" } },
  ),
  login: () => proxyRequest(
    "Connexion",
    "/api/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: "demo", password: "proxy123" }),
    },
  ).then(() => {
    cookieStatus.textContent = "Cookie myhttp_session envoyé par le navigateur.";
  }),
  session: () => proxyRequest("Session avec cookie", "/api/session"),
  logout: () => proxyRequest("Déconnexion", "/api/logout", { method: "POST" })
    .then(() => {
      cookieStatus.textContent = "Cookie myhttp_session supprimé.";
    }),
  "proxy-auth": () => proxyRequest(
    "Authentification proxy",
    "/api/proxy-auth",
  ),
};

document.querySelectorAll("[data-test]").forEach((button) => {
  button.addEventListener("click", () => tests[button.dataset.test]?.());
});

document.querySelector("#clear-log").addEventListener("click", () => {
  exchangeLog.replaceChildren();
  result.textContent = "Historique effacé.";
  cacheSummary.textContent = "À vérifier";
});

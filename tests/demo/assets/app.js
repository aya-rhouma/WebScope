const result = document.querySelector("#result");
const status = document.querySelector("#status");
const duration = document.querySelector("#duration");
let createdProductId = null;
let currentEtag = null;

async function showRequest(url, options = {}) {
  result.textContent = "Chargement...";
  status.textContent = "Chargement";
  status.className = "status";
  duration.textContent = "";
  const started = performance.now();
  try {
    const response = await fetch(url, options);
    const text = await response.text();
    const elapsed = Math.round(performance.now() - started);
    status.textContent = `HTTP ${response.status} ${response.statusText}`;
    status.className = response.ok ? "status status-success" : "status status-error";
    duration.textContent = `${elapsed} ms`;

    if (response.headers.get("etag")) {
      currentEtag = response.headers.get("etag");
    }

    if (response.status === 201 && text) {
      const created = JSON.parse(text);
      createdProductId = created.id;
    }

    const selectedHeaders = [
      "Content-Type",
      "Cache-Control",
      "ETag",
      "Content-Length",
      "X-MyHTTP-Cache",
    ].map((name) => [name, response.headers.get(name.toLowerCase())])
      .filter(([, value]) => value)
      .map(([name, value]) => `${name}: ${value}`)
      .join("\n");

    result.textContent =
      (selectedHeaders ? `${selectedHeaders}\n\n` : "") +
      (text || "(corps vide)");
  } catch (error) {
    status.textContent = "Erreur réseau";
    status.className = "status status-error";
    duration.textContent = `${Math.round(performance.now() - started)} ms`;
    result.textContent = `Erreur réseau: ${error.message}`;
  }
}

const actions = {
  "html": () => showRequest("/tests"),
  "text": () => showRequest("/tests/assets/sample.txt"),
  "json": () => showRequest("/tests/assets/sample.json"),
  "xml": () => showRequest("/tests/assets/sample.xml"),
  "get-products": () => showRequest("/api/products"),
  "post-product": () => showRequest("/api/products", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: `Produit navigateur ${Date.now()}`,
      price: 25.5,
    }),
  }),
  "put-product": () => createdProductId
    ? showRequest(`/api/products/${createdProductId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: "Produit navigateur modifié", price: 30 }),
      })
    : (status.textContent = "Créez d'abord un produit",
       status.className = "status status-error"),
  "delete-product": () => createdProductId
    ? showRequest(`/api/products/${createdProductId}`, { method: "DELETE" })
    : (status.textContent = "Créez d'abord un produit",
       status.className = "status status-error"),
  "etag": () => showRequest("/api/etag"),
  "etag-cached": () => showRequest("/api/etag", {
    headers: currentEtag ? { "If-None-Match": currentEtag } : {},
  }),
  "missing-route": () => showRequest("/404-test"),
  "missing-product": () => showRequest("/api/products/999999"),
  "invalid-product": () => showRequest("/api/products", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: '{"name":',
  }),
};

document.querySelectorAll("[data-action]").forEach((button) => {
  button.addEventListener("click", () => actions[button.dataset.action]?.());
});

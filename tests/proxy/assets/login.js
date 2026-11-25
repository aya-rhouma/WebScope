const form = document.querySelector("#login-form");

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const data = new FormData(form);

  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: data.get("username"),
        password: data.get("password"),
      }),
    });
    if (response.ok) {
      window.location.href = "/tests/proxy";
    } else {
      window.location.reload();
    }
  } catch (_error) {
    window.location.reload();
  }
});

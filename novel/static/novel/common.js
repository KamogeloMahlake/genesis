// Shared by every page. Loaded from layout.html before the page scripts.

function getCookie(name) {
  const match = document.cookie.split("; ").find(row => row.startsWith(name + "="));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : "";
}

// fetch() that adds Django's CSRF token to requests that change data.
// Views used to be @csrf_exempt so plain fetch worked; now the token is checked.
function csrfFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const method = (options.method || "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers.set("X-CSRFToken", getCookie("csrftoken"));
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
  }
  return fetch(url, { ...options, headers, credentials: "same-origin" });
}

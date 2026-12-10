(() => {
  const selector = "details[data-spime-url]";
  const requests = new WeakSet();

  async function load(details) {
    const content = details.querySelector(":scope > [data-spime-content]");
    if (!content || content.dataset.loaded || requests.has(details)) return;
    requests.add(details);
    content.setAttribute("aria-busy", "true");
    try {
      const url = new URL(details.dataset.spimeUrl, location.href);
      if (url.origin !== location.origin) throw new Error("History is on another origin");
      const response = await fetch(url, { cache: "no-store", redirect: "error" });
      if (!response.ok) throw new Error("History is unavailable");
      const data = await response.json();
      if (typeof data.html !== "string") throw new Error("Invalid history response");
      content.innerHTML = data.html;
      content.dataset.loaded = "true";
    } catch {
      const message = document.createElement("p");
      message.setAttribute("role", "status");
      message.textContent = details.closest(".spime").dataset.spimeError;
      const retry = document.createElement("button");
      retry.type = "button";
      retry.textContent = details.querySelector(":scope > summary").textContent;
      retry.addEventListener("click", () => load(details));
      content.replaceChildren(message, retry);
    } finally {
      requests.delete(details);
      content.removeAttribute("aria-busy");
    }
  }

  document.addEventListener("toggle", ({ target }) => {
    if (target.open && target.matches(selector)) load(target);
  }, true);
  document.querySelectorAll(selector + "[open]").forEach(load);
})();

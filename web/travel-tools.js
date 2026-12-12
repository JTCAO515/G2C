/* Native disclosures keep their open state when the visitor changes language. */
(() => {
  const section = document.getElementById("travel-tools");
  const icons = {
    train: "M5 15V6q0-4 7-4t7 4v9q0 3-3 3H8q-3 0-3-3ZM5 11h14M12 2v9M9 14.5h.1m5.8 0h.1M8 18l-3 4m11-4 3 4",
    taxi: "M4 10 6 5q.4-1 2-1h8q1.6 0 2 1l2 5M2 9l2 1h16l2-1M4 10l-1 3v5h18v-5l-1-3M6.5 14H8m8 0h1.5M5 18v2m14-2v2",
    hotel: "M3 20V5M3 16h18v4m0-4v-5a3 3 0 0 0-3-3h-5v8M7.8 8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 1 0 0-4.4Z",
    language: "M2 5h12M8 2v3m4 0Q10 13 3 16M5 8q1.5 4 6 6m1 7 5-12 5 12m-8-4h6",
    local: "M4 10a8 8 0 1 1 16 0q0 4-8 12-8-8-8-12ZM9 10a3 3 0 1 0 6 0 3 3 0 0 0-6 0Z",
    help: "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20Zm0 6a4 4 0 1 0 0 8 4 4 0 1 0 0-8ZM5 5l4 4m6 6 4 4M5 19l4-4m6-6 4-4",
  };

  const heading = document.createElement("h2");
  heading.id = "travel-tools-title";
  section.setAttribute("aria-labelledby", heading.id);
  const intro = document.createElement("p");
  intro.className = "lede";
  const photo = document.createElement("img");
  photo.alt = "";
  photo.loading = "lazy";
  photo.src = "/assets/travel/train.webp";
  const list = document.createElement("div");
  list.className = "travel-list";
  const planned = document.createElement("small");
  const rows = Object.entries(icons).map(([key, path]) => {
    const details = document.createElement("details");
    details.setAttribute("name", "travel-scenarios");
    details.open = key === "train";
    const summary = document.createElement("summary");
    summary.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
    const label = document.createElement("span");
    const title = document.createTextNode("");
    label.append(title);
    if (key === "help") label.append(planned);
    summary.append(label);
    const body = document.createElement("p");
    details.append(summary, body);
    list.append(details);
    return { key, title, body };
  });
  const content = document.createElement("div");
  content.className = "travel-content";
  content.append(photo, list);
  section.append(heading, intro, content);

  window.renderTravelTools = (lang) => {
    const copy = window.G2C.travel[lang];
    heading.textContent = copy.title;
    intro.textContent = copy.intro;
    planned.textContent = copy.planned;
    for (const { key, title, body } of rows) {
      [title.data, body.textContent] = copy[key];
    }
  };
})();

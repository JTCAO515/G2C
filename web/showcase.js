// Archived iOS screens, with the same Chinese driver card in every locale.
(() => {
  const $ = (id) => document.getElementById(id);
  const rail = $("screens");
  const preview = $("preview");
  const order = ["tools", "driver", "canvas", "today", "chat", "questions", "showcard", "passport"];
  const arrows = ["tour-back", "tour-forward", "screen-back", "screen-forward"];
  const icon = (path) => `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${path}"/></svg>`;
  const tiles = order.map((id, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-haspopup", "dialog");
    button.innerHTML = `<span class="glass"><img loading="lazy" decoding="async" alt="" width="1206" height="2622"></span>
      <strong></strong><span class="caption"></span>${icon("M13 4h7v7M20 4l-7 7M4 13v7h7M4 20l7-7")}`;
    button.addEventListener("click", () => {
      show(index);
      preview.showModal();
    });
    rail.append(button);
    return button;
  });

  let selected = 0;
  function show(index) {
    selected = (index + tiles.length) % tiles.length;
    const tile = tiles[selected];
    $("screen-image").src = tile.querySelector("img").src;
    $("screen-image").alt = tile.querySelector(".caption").textContent;
    $("screen-title").textContent = tile.querySelector("strong").textContent;
  }

  function updateArrows() {
    const start = Math.abs(rail.scrollLeft);
    $("tour-back").disabled = start < 2;
    $("tour-forward").disabled = start + rail.clientWidth >= rail.scrollWidth - 2;
  }
  function step(direction) {
    const stride = Math.abs(tiles[1].offsetLeft - tiles[0].offsetLeft);
    rail.scrollBy({ left: (document.dir === "rtl" ? -1 : 1) * direction * stride });
  }
  arrows.forEach((name, i) => {
    const direction = i % 2 ? 1 : -1;
    $(name).innerHTML = icon(direction === 1 ? "M4 12h16m-7-7 7 7-7 7" : "M20 12H4m7-7-7 7 7 7");
    $(name).addEventListener("click", () => i < 2 ? step(direction) : show(selected + direction));
  });
  rail.addEventListener("scroll", updateArrows, { passive: true });
  new ResizeObserver(updateArrows).observe(rail);
  $("preview-close").innerHTML = icon("M5 5l14 14M19 5L5 19");
  $("preview-close").addEventListener("click", () => preview.close());
  preview.addEventListener("click", (event) => { if (event.target === preview) preview.close(); });
  preview.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      show(selected + ((event.key === "ArrowRight") !== (document.dir === "rtl") ? 1 : -1));
    }
  });

  window.renderShowcase = (lang) => {
    const copy = window.G2C.showcase[lang];
    for (const key of ["title", "intro", "note"]) $("tour-" + key).textContent = copy[key];
    arrows.forEach((name, i) => $(name).setAttribute("aria-label", i % 2 ? copy.next : copy.previous));
    $("preview-close").setAttribute("aria-label", copy.close);
    tiles.forEach((tile, i) => {
      const id = order[i];
      const suffix = id === "driver" ? "" : lang === "zh" ? "-zh" : "-en";
      const [title, caption] = copy.screens[id];
      tile.querySelector("img").src = `assets/app/${id}${suffix}.png`;
      tile.querySelector("strong").textContent = title;
      tile.querySelector(".caption").textContent = caption;
      tile.setAttribute("aria-label", title + ". " + caption + " " + copy.expand);
    });
    rail.scrollLeft = 0;
    updateArrows();
  };
})();

// Keep original work titles, author names, licence names and source URLs verbatim.
(() => {
  "use strict";
  const { T } = window.G2C;
  const browser = navigator.language.toLowerCase().split("-")[0];
  let lang = Object.hasOwn(T, browser) ? browser : "en";
  try {
    const saved = localStorage.getItem("g2c-lang");
    if (Object.hasOwn(T, saved)) lang = saved;
  } catch { /* Use the browser language without storage. */ }

  const { credits, photoGuide } = T[lang];
  document.documentElement.lang = lang === "zh" ? "zh-CN" : lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  document.title = credits + " — go2china.space";
  document.querySelector("#heading").textContent = credits;
  document.querySelector("#intro").textContent = photoGuide.intro;
  document.querySelector("#rights").textContent = photoGuide.rights;
  document.querySelectorAll("th").forEach((cell, i) => { cell.textContent = photoGuide.columns[i]; });
  document.querySelectorAll("tbody td:last-child a").forEach((link) => { link.textContent = photoGuide.original; });
})();

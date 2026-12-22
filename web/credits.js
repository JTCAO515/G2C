// Keep original work titles, author names, licence names and source URLs verbatim.
(() => {
  "use strict";
  const { T } = window.G2C;
  const browser = (navigator.language || "en").toLowerCase().split("-")[0];
  let lang = Object.hasOwn(T, browser) ? browser : "en";
  try {
    const saved = localStorage.getItem("g2c-lang");
    if (Object.hasOwn(T, saved)) lang = saved;
  } catch { /* Use the browser language without storage. */ }

  const { credits, photoGuide } = T[lang];
  document.documentElement.lang = lang === "zh" ? "zh-CN" : lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  if (lang === "ja") {
    document.documentElement.style.setProperty(
      "--font",
      '"Onest", "Hiragino Sans", "Hiragino Kaku Gothic ProN", "Yu Gothic UI", "Yu Gothic", "Noto Sans JP", "Noto Sans CJK JP", "Meiryo", system-ui, sans-serif'
    );
  } else if (lang === "ko") {
    document.documentElement.style.setProperty(
      "--font",
      '"Onest", "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", "Noto Sans CJK KR", system-ui, sans-serif'
    );
  }
  document.title = credits + " — go2china.space";
  document.querySelector("#heading").textContent = credits;
  document.querySelector("#intro").textContent = photoGuide.intro;
  document.querySelector("#rights").textContent = photoGuide.rights;
  document.querySelectorAll("th").forEach((cell, i) => { cell.textContent = photoGuide.columns[i]; });
  document.querySelectorAll("tbody td:last-child a").forEach((link) => { link.textContent = photoGuide.original; });
})();

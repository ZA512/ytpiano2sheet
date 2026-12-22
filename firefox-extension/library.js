"use strict";

(() => {
  const section = document.querySelector('[data-symplethesia-bridge="1"]');
  if (!section || section.dataset.symplethesiaReady === "1") return;
  section.dataset.symplethesiaReady = "1";

  window.addEventListener("message", async ({ origin, source, data }) => {
    if (source !== window || origin !== location.origin ||
        data?.type !== "piano-family:symplethesia:play" || typeof data.request !== "string") return;

    let result;
    try {
      result = await browser.runtime.sendMessage(data);
    } catch (error) {
      result = { ok: false, error: "Le module Firefox est indisponible. Recharge la bibliothèque." };
    }
    window.postMessage({
      type: "piano-family:symplethesia:result",
      request: data.request,
      result,
    }, location.origin);
  });
})();

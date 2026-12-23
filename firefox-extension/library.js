"use strict";

(async () => {
  if (window !== window.top) return;
  const section = document.querySelector('[data-symplethesia-bridge="1"]');
  if (!section || section.dataset.symplethesiaReady === "1") return;
  const allowed = await browser.runtime.sendMessage({ type: "piano-family:symplethesia:ready" }).catch(() => false);
  if (!allowed || section.dataset.symplethesiaReady === "1") return;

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
  section.dataset.symplethesiaReady = "1";
})();

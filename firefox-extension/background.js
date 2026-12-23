"use strict";

const playerUrl = "https://app.symplethesia.com/";
const additionalScripts = "piano-family-origins";
const loopback = new Set(["127.0.0.1", "localhost"]);

function configuredLibrary(origin) {
  return configuredLibraryHost === origin.host && ["http:", "https:"].includes(origin.protocol);
}

async function libraryAllowed(sender) {
  if (!sender.url || (sender.frameId !== undefined && sender.frameId !== 0)) return false;
  const origin = new URL(sender.url);
  if (configuredLibraryHost) return configuredLibrary(origin);
  if (origin.protocol === "http:" && loopback.has(origin.hostname)) return true;
  const { origins = [] } = await browser.storage.local.get("origins");
  return origins.includes(origin.origin);
}

async function launch(message, sender) {
  if (!await libraryAllowed(sender)) {
    return { ok: false, error: "Cette adresse n’est pas activée dans le module Firefox." };
  }
  const { midi } = message;
  if (!midi || typeof midi.filename !== "string" || midi.filename.length > 240 ||
      typeof midi.title !== "string" || !midi.title.trim() || midi.title.length > 180 ||
      typeof midi.base64 !== "string" || !midi.base64.startsWith("TVRoZ") || midi.base64.length > 8_000_000) {
    return { ok: false, error: "Le MIDI est invalide ou trop volumineux pour le module." };
  }

  const tab = await browser.tabs.create({ url: playerUrl, active: true });
  await new Promise((resolve, reject) => {
    const finish = error => {
      clearTimeout(timer);
      browser.tabs.onUpdated.removeListener(updated);
      browser.tabs.onRemoved.removeListener(removed);
      if (error) reject(error);
      else resolve();
    };
    const updated = (id, changes, current) => {
      if (id === tab.id && changes.status === "complete" && current.url === playerUrl) finish();
    };
    const removed = id => {
      if (id === tab.id) finish(new Error("L’onglet Symplethesia a été fermé."));
    };
    const timer = setTimeout(() => finish(new Error("Symplethesia ne répond pas.")), 15000);
    browser.tabs.onUpdated.addListener(updated);
    browser.tabs.onRemoved.addListener(removed);
    browser.tabs.get(tab.id).then(current => {
      if (current.status === "complete" && current.url === playerUrl) finish();
    }, finish);
  });

  const [response] = await browser.scripting.executeScript({
    target: { tabId: tab.id },
    world: "MAIN",
    func: playMidi,
    args: [midi],
  });
  return response?.result ?? { ok: false, error: "Le lecteur n’a pas confirmé l’ouverture." };
}

browser.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "piano-family:symplethesia:ready") {
    return libraryAllowed(sender);
  }
  if (message?.type !== "piano-family:symplethesia:play" || !sender.url) return;
  launch(message, sender).then(sendResponse, error => sendResponse({ ok: false, error: error.message }));
  return true;
});

async function enableLibrary(tab, url, pattern, permission) {
  if (!await permission) throw new Error("Autorise cette adresse pour ouvrir les MIDI dans Symplethesia.");
  const [page] = await browser.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => Boolean(document.querySelector('[data-symplethesia-bridge="1"]')),
  });
  if (!page?.result) throw new Error("Ouvre la page Bibliothèque de Piano en famille avant d’activer le module.");

  if (!configuredLibrary(url)) {
    const { origins = [] } = await browser.storage.local.get("origins");
    if (!origins.includes(url.origin)) {
      await browser.storage.local.set({ origins: [...origins, url.origin] });
    }
    const [registered] = await browser.scripting.getRegisteredContentScripts({ ids: [additionalScripts] });
    if (!registered) {
      await browser.scripting.registerContentScripts([{
        id: additionalScripts, matches: [pattern], js: ["library.js"], runAt: "document_idle",
      }]);
    } else if (!registered.matches.includes(pattern)) {
      await browser.scripting.updateContentScripts([{ id: additionalScripts, matches: [...registered.matches, pattern] }]);
    }
  }
  await browser.scripting.executeScript({ target: { tabId: tab.id }, files: ["library.js"] });
  await browser.action.setBadgeText({ tabId: tab.id, text: "OK" });
  await browser.action.setTitle({ tabId: tab.id, title: "Symplethesia activé pour cette bibliothèque" });
}

browser.action.onClicked.addListener(tab => {
  if (!tab.url) return;
  const url = new URL(tab.url);
  if (!["http:", "https:"].includes(url.protocol)) return;
  if (configuredLibraryHost && !configuredLibrary(url)) return;
  const pattern = `${url.protocol}//${url.hostname}/*`;
  const permission = configuredLibrary(url) || browser.permissions.request({ origins: [pattern] });
  enableLibrary(tab, url, pattern, permission).catch(error => {
    browser.action.setBadgeText({ tabId: tab.id, text: "!" });
    browser.action.setTitle({ tabId: tab.id, title: error.message });
  });
});

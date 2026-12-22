"use strict";

// This function runs in the Symplethesia tab. It uses its file picker and import controls.
async function playMidi(midi) {
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const deadline = Date.now() + 33000;
  const shown = selector => {
    const element = document.querySelector(selector);
    return element?.getClientRects().length && getComputedStyle(element).visibility === "visible" ? element : null;
  };
  const button = selector => {
    const element = shown(selector);
    return element && !element.disabled ? element : null;
  };
  function dismissTip() {
    const overlay = shown(".onboarding-overlay");
    const dismiss = Array.from(overlay?.querySelectorAll("button") ?? [])
      .find(element => element.textContent.trim() === "Got it");
    dismiss?.click();
  }
  async function waitFor(get, message) {
    while (Date.now() < deadline) {
      dismissTip();
      const result = get();
      if (result) return result;
      await pause(120);
    }
    throw new Error(message);
  }
  try {
    if (location.origin !== "https://app.symplethesia.com") {
      throw new Error("L’onglet Symplethesia a changé de page.");
    }
    const decoded = atob(midi.base64);
    if (!decoded.startsWith("MThd")) throw new Error("Le fichier reçu n’est pas un MIDI valide.");
    const bytes = Uint8Array.from(decoded, char => char.charCodeAt(0));
    const file = new File([bytes], midi.filename, { type: "audio/midi" });
    let menuOpened = false;
    const opener = await waitFor(() => {
      const open = button("#btnHomeImport") || button('#hamburgerMenu [data-hm="open"]');
      if (open) return open;
      const menu = button("#btnHamburger");
      if (menu && !menuOpened) {
        menuOpened = true;
        menu.click();
      }
      return null;
    }, "Le bouton d’import de Symplethesia est introuvable.");
    const originalClick = HTMLInputElement.prototype.click;
    let importedFile = false;
    function supplyFile() {
      if (this.type !== "file" || !this.accept.includes(".mid")) return originalClick.call(this);
      HTMLInputElement.prototype.click = originalClick;
      const transfer = new DataTransfer();
      transfer.items.add(file);
      this.files = transfer.files;
      importedFile = true;
      this.dispatchEvent(new Event("change", { bubbles: true }));
    }
    try {
      HTMLInputElement.prototype.click = supplyFile;
      opener.click();
    } finally {
      if (HTMLInputElement.prototype.click === supplyFile) HTMLInputElement.prototype.click = originalClick;
    }
    if (!importedFile) throw new Error("Symplethesia a changé son sélecteur de fichiers.");

    const artist = await waitFor(() => shown("#wizardArtist"), "L’assistant d’import n’a pas reçu le MIDI.");
    const title = await waitFor(() => shown("#wizardTitle"), "Le champ de titre est introuvable.");
    if (!artist.value.trim()) {
      artist.value = "Artiste inconnu";
      artist.dispatchEvent(new Event("input", { bubbles: true }));
    }
    title.value = midi.title;
    title.dispatchEvent(new Event("input", { bubbles: true }));
    button("#wizardMetaNext")?.click();

    // Keep the app's default track choices and decline its optional community result.
    let continued = false;
    let next;
    const imported = () => document.querySelector("#statusActivity")?.textContent.trim() === `Imported: ${midi.title}`;
    do {
      next = await waitFor(() => (
        button("#apSkip") || button("#wizardChannelsNext") || button("#wizardDominantNext") ||
        (continued && !shown("#importWizard") && imported() && button("#btnPlay"))
      ), "L’import de Symplethesia n’a pas abouti.");
      if (next.id !== "btnPlay") {
        next.click();
        if (next.id === "wizardChannelsNext" || next.id === "wizardDominantNext") continued = true;
        await pause(200);
      }
    } while (next.id !== "btnPlay");

    const play = await waitFor(() => !shown("#analysisModal") && button("#btnPlay"),
      "L’analyse de Symplethesia n’est pas terminée.");
    const elapsed = () => document.querySelector("#dawTime")?.textContent;
    const before = elapsed();
    if (play.getAttribute("aria-label") === "Play") play.click();
    for (let attempt = 0; attempt < 12; attempt++) {
      await pause(120);
      if (elapsed() !== before) {
        return { ok: true, playing: true };
      }
    }
    if (play.getAttribute("aria-label") === "Pause") play.click();
    play.focus();
    return { ok: true, playing: false };
  } catch (error) {
    return { ok: false, error: error.message };
  }
}

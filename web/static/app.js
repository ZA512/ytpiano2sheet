"use strict";

const csrf = document.querySelector('meta[name="csrf-token"]').content;

const messages = JSON.parse(document.body.dataset.messages || "{}");
const t = message => Object.hasOwn(messages, message) ? messages[message] : message;
const countText = (count, singular, plural) => t(count === 1 ? singular : plural).replace("{count}", count);

const conversion = document.querySelector("[data-convert]");
if (conversion) {
  const choices = conversion.querySelector("[data-choice]");
  choices.hidden = false;
  function chooseSource(source) {
    for (const button of choices.querySelectorAll("[data-source]")) {
      button.setAttribute("aria-pressed", String(button.dataset.source === source));
    }
    for (const field of conversion.querySelectorAll("[data-source-field]")) {
      field.hidden = field.dataset.sourceField !== source;
      for (const input of field.querySelectorAll("input, textarea")) {
        input.disabled = field.hidden;
        input.required = !field.hidden && input.type !== "checkbox";
      }
    }
  }
  choices.addEventListener("click", event => {
    const button = event.target.closest("[data-source]");
    if (button) chooseSource(button.dataset.source);
  });
  chooseSource("youtube");
  conversion.addEventListener("submit", () => {
    const progress = conversion.querySelector("[data-submit-status]");
    progress.textContent = t("Envoi en cours…");
    progress.hidden = false;
    conversion.querySelector('button[type="submit"]').disabled = true;
  });
}

const jobs = document.querySelector("[data-jobs]");
if (jobs) {
  let lastResult = "";
  let refreshing = false;
  async function refreshJobs() {
    if (document.hidden || refreshing) return;
    refreshing = true;
    try {
      const response = await fetch(jobs.dataset.jobs, { headers: { Accept: "text/html" } });
      if (!response.ok || response.redirected) return;
      const result = await response.text();
      if (result === lastResult) return;
      lastResult = result;
      const fragment = document.createElement("template");
      fragment.innerHTML = result;
      const next = Array.from(fragment.content.children);
      const current = Array.from(jobs.children);
      if (next.length === current.length && next.every((row, i) => row.dataset.jobId === current[i].dataset.jobId)) {
        next.forEach((row, i) => {
          if (!row.isEqualNode(current[i])) current[i].replaceWith(row);
        });
      } else {
        jobs.replaceChildren(fragment.content);
      }
    } catch (error) {
      // The next poll can recover from a temporary connection loss.
    } finally {
      refreshing = false;
    }
  }
  window.setInterval(refreshJobs, 2200);
}

const library = document.querySelector("[data-library-list]");
if (library && library.querySelector("[data-search]")) {
  const list = library.querySelector("[data-songs]");
  const results = library.querySelector("[data-results]");
  const entries = Array.from(list.children);
  const search = library.querySelector("[data-search]");
  const sort = library.querySelector("[data-sort]");
  const favorites = library.querySelector("[data-favorites]");
  const collator = new Intl.Collator(document.documentElement.lang, { sensitivity: "base" });
  const normalize = text => text.toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "");
  const compareRecent = (a, b) => Number(a.dataset.order) - Number(b.dataset.order);

  function renderList() {
    const query = normalize(search.value).trim();
    const onlyFavorites = favorites.getAttribute("aria-pressed") === "true";
    const orders = {
      recent: compareRecent,
      title: (a, b) => collator.compare(a.dataset.title, b.dataset.title),
      tested: (a, b) => Number(b.dataset.opens) - Number(a.dataset.opens) || compareRecent(a, b),
      family: (a, b) => Number(b.dataset.total) - Number(a.dataset.total) || compareRecent(a, b),
    };
    let shown = 0;
    const ordered = [...entries].sort(orders[sort.value]);
    for (const [index, entry] of ordered.entries()) {
      entry.hidden = !normalize(entry.dataset.title).includes(query) || (onlyFavorites && entry.dataset.favorite !== "1");
      shown += Number(!entry.hidden);
      if (list.children[index] !== entry) list.insertBefore(entry, list.children[index]);
    }
    results.hidden = shown === 0;
    library.querySelector("[data-count]").textContent = countText(shown, "{count} morceau", "{count} morceaux");
    const noResults = library.querySelector("[data-no-results]");
    if (noResults) noResults.hidden = shown !== 0;
  }
  search.addEventListener("input", renderList);
  sort.addEventListener("change", renderList);
  favorites.addEventListener("click", () => {
    favorites.setAttribute("aria-pressed", String(favorites.getAttribute("aria-pressed") !== "true"));
    renderList();
  });

  function status(entry, message) {
    const element = entry.querySelector("[data-action-status]");
    element.textContent = message;
    element.hidden = !message;
  }

  function showPlayerHelp(entry, player) {
    for (const help of entry.querySelectorAll("[data-player-help]")) {
      help.hidden = help.dataset.playerHelp !== player;
      entry.querySelector(`[aria-controls="${help.id}"]`).setAttribute("aria-expanded", String(!help.hidden));
    }
  }

  function recordOpen(entry) {
    const opens = Number(entry.dataset.opens) + 1;
    const total = Number(entry.dataset.total) + 1;
    entry.dataset.opens = opens;
    entry.dataset.total = total;
    entry.querySelector("[data-my-count]").textContent = opens;
    entry.querySelector("[data-family-count]").textContent = countText(
      total, "{count} ouverture dans la famille", "{count} ouvertures dans la famille",
    );
    const username = library.dataset.username;
    const activity = entry.querySelector("[data-activity]");
    let item = Array.from(activity.children).find(row => row.dataset.activityUser === username);
    if (!item) {
      item = activity.appendChild(document.createElement("li"));
      item.dataset.activityUser = username;
      item.textContent = username + " ";
      item.append(document.createElement("span"));
    }
    item.querySelector("span").textContent = opens;
    activity.hidden = false;
    if (["tested", "family"].includes(sort.value)) renderList();
  }

  async function getMidi(entry, share = false) {
    const form = entry.querySelector("[data-download-form]");
    const body = new FormData(form);
    if (share) body.set("share", "1");
    const response = await fetch(form.action, { method: "POST", body });
    if (!response.ok || response.redirected) throw new Error(t("Fichier indisponible."));
    return new File([await response.blob()], entry.dataset.filename, { type: "audio/midi" });
  }

  async function markOpened(entry) {
    const response = await fetch(entry.dataset.opened, { method: "POST", headers: { "X-CSRF-Token": csrf } });
    if (response.ok && !response.redirected) recordOpen(entry);
  }

  function toBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.addEventListener("load", () => resolve(reader.result.split(",", 2)[1]));
      reader.addEventListener("error", () => reject(new Error(t("Le MIDI n’a pas pu être lu."))));
      reader.readAsDataURL(file);
    });
  }

  let nextPlaybackRequest = 0;
  function launchPlayer(midi) {
    const request = String(++nextPlaybackRequest);
    return new Promise((resolve, reject) => {
      function finish(error, result) {
        window.clearTimeout(timer);
        window.removeEventListener("message", receive);
        if (error) reject(new Error(error));
        else resolve(result);
      }
      function receive({ source, origin, data }) {
        if (source !== window || origin !== location.origin ||
            data?.type !== "piano-family:symplethesia:result" || data.request !== request) return;
        const result = data.result;
        finish(result?.ok ? null : t(result?.error || "Symplethesia n’a pas confirmé l’ouverture."), result);
      }
      const timer = window.setTimeout(() => finish(t("Symplethesia ne répond pas.")), 55000);
      window.addEventListener("message", receive);
      window.postMessage({ type: "piano-family:symplethesia:play", request, midi }, location.origin);
    });
  }

  async function playInSymplethesia(entry, button) {
    status(entry, "");
    if (library.dataset.symplethesiaReady !== "1") {
      showPlayerHelp(entry, button.getAttribute("aria-expanded") === "true" ? null : "symplethesia");
      return;
    }
    showPlayerHelp(entry, null);
    button.disabled = true;
    status(entry, t("Ouverture dans Symplethesia…"));
    try {
      const file = await getMidi(entry, true);
      const result = await launchPlayer({ title: entry.dataset.title, filename: file.name, base64: await toBase64(file) });
      status(entry, result.playing ? "" : t("Morceau ouvert. Appuie sur Lecture dans l’onglet Symplethesia."));
      try {
        await markOpened(entry);
      } catch {
        // A failure to update the counter must not hide a successful import.
      }
    } catch (error) {
      status(entry, error.message);
      showPlayerHelp(entry, "symplethesia");
    } finally {
      button.disabled = false;
    }
  }

  const midianoAttempts = new WeakMap();

  async function waitForMidiano(path) {
    for (const delay of [750, 1500, 3000, 6000, 8000]) {
      await new Promise(resolve => window.setTimeout(resolve, delay));
      try {
        const response = await fetch(path);
        if (response.ok && !response.redirected && (await response.json()).fetched) return true;
      } catch {
        // Keep checking if the connection to the library briefly drops.
      }
    }
    return false;
  }

  async function playInMidiano(entry, button) {
    showPlayerHelp(entry, "midiano");
    const tab = window.open("about:blank", "_blank");
    if (!tab) {
      status(entry, t("Autorise l’ouverture d’un nouvel onglet et réessaie."));
      return;
    }
    tab.opener = null;
    const attempt = { manual: false };
    midianoAttempts.set(entry, attempt);
    button.disabled = true;
    status(entry, t("En attente de la récupération du MIDI par Midiano…"));
    try {
      const response = await fetch(button.dataset.midiano, { method: "POST", headers: { "X-CSRF-Token": csrf } });
      if (!response.ok || response.redirected) throw new Error(t("Impossible de préparer le MIDI pour Midiano."));
      const { path, status: statusPath } = await response.json();
      if (attempt.manual) return;
      const destination = new URL(library.dataset.midianoUrl);
      destination.searchParams.set("songUrl", new URL(path, location.href).href);
      destination.searchParams.set("songName", entry.dataset.title);
      tab.location.replace(destination.href);
      const fetched = await waitForMidiano(statusPath);
      if (fetched) recordOpen(entry);
      if (!attempt.manual) {
        status(entry, fetched ? "" : t(
          "Midiano n’a pas récupéré le MIDI. Si le navigateur demande l’accès au réseau local, autorise-le. Tu peux aussi importer le fichier manuellement.",
        ));
      }
    } catch {
      tab.close();
      if (!attempt.manual) status(entry, t("Impossible de préparer le MIDI pour Midiano."));
    } finally {
      button.disabled = false;
    }
  }

  function downloadMidi(file) {
    const url = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = url;
    link.download = file.name;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  async function download(entry, message = "") {
    try {
      downloadMidi(await getMidi(entry));
      recordOpen(entry);
      status(entry, message);
    } catch (error) {
      status(entry, t("Téléchargement impossible. Recharge la page et réessaie."));
    }
  }

  const shareSupported = navigator.share && navigator.canShare?.({
    files: [new File([new Uint8Array([0])], "test.mid", { type: "audio/midi" })],
  });
  for (const entry of entries) {
    for (const swatch of entry.querySelectorAll("[data-color]")) {
      if (/^#[0-9a-f]{6}$/.test(swatch.dataset.color)) swatch.style.backgroundColor = swatch.dataset.color;
    }
    const favorite = entry.querySelector("[data-favorite-form]");
    favorite.addEventListener("submit", async event => {
      event.preventDefault();
      const button = favorite.querySelector("button");
      button.disabled = true;
      try {
        const response = await fetch(favorite.action, {
          method: "POST", body: new FormData(favorite), headers: { Accept: "application/json" },
        });
        if (!response.ok || response.redirected) throw new Error(t("Impossible de modifier le favori."));
        const { favorite: selected } = await response.json();
        entry.dataset.favorite = selected ? "1" : "0";
        button.setAttribute("aria-pressed", String(selected));
        button.textContent = selected ? "★" : "☆";
        renderList();
      } catch (error) {
        status(entry, t("Impossible de modifier le favori."));
      } finally {
        button.disabled = false;
      }
    });
    const form = entry.querySelector("[data-download-form]");
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const button = form.querySelector("button");
      button.disabled = true;
      await download(entry);
      button.disabled = false;
    });
    const player = entry.querySelector("[data-player]");
    player.addEventListener("click", () => playInSymplethesia(entry, player));
    entry.querySelector("[data-symplethesia-manual]").addEventListener("click", () => {
      download(entry, t("MIDI téléchargé. Dans Symplethesia, clique sur Open file pour l’importer."));
    });
    const midiano = entry.querySelector("[data-midiano]");
    midiano.addEventListener("click", () => playInMidiano(entry, midiano));
    entry.querySelector("[data-midiano-manual]").addEventListener("click", () => {
      const attempt = midianoAttempts.get(entry);
      if (attempt) attempt.manual = true;
      download(entry, t("MIDI téléchargé. Dans Midiano, clique sur File pour l’ouvrir."));
    });

    const share = entry.querySelector("[data-share]");
    if (!shareSupported) continue;
    share.hidden = false;
    let preparedFile = null;
    share.addEventListener("click", async () => {
      share.disabled = true;
      try {
        preparedFile ??= await getMidi(entry, true);
        if (navigator.userActivation && !navigator.userActivation.isActive) {
          status(entry, t("Le MIDI est prêt. Touche de nouveau Partager."));
          return;
        }
        try {
          await navigator.share({ files: [preparedFile] });
        } catch (error) {
          if (error.name === "AbortError") return;
          await download(entry, t("Le fichier est téléchargé. Tu peux l’ouvrir depuis tes fichiers."));
          return;
        }
        await markOpened(entry);
        status(entry, "");
      } catch (error) {
        status(entry, t("Impossible de préparer le partage."));
      } finally {
        share.disabled = false;
      }
    });
  }
}

"use strict";

const csrf = document.querySelector('meta[name="csrf-token"]').content;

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
      field.querySelector("input").disabled = field.hidden;
      field.querySelector("input").required = !field.hidden;
    }
  }
  choices.addEventListener("click", event => {
    const button = event.target.closest("[data-source]");
    if (button) chooseSource(button.dataset.source);
  });
  chooseSource("youtube");
  conversion.addEventListener("submit", () => {
    const progress = conversion.querySelector("[data-submit-status]");
    progress.textContent = "Envoi en cours…";
    progress.hidden = false;
    conversion.querySelector('button[type="submit"]').disabled = true;
  });
}

const jobs = document.querySelector("[data-jobs]");
if (jobs) {
  let lastResult = "";
  async function refreshJobs() {
    if (document.hidden) return;
    try {
      const response = await fetch(jobs.dataset.jobs, { headers: { Accept: "application/json" } });
      if (!response.ok || response.redirected) return;
      const result = await response.text();
      if (result === lastResult) return;
      lastResult = result;
      const entries = JSON.parse(result);
      if (!entries.length) return;
      jobs.replaceChildren();
      for (const item of entries) {
        const row = jobs.appendChild(document.createElement("li"));
        const title = row.appendChild(document.createElement("span"));
        title.className = "job-title";
        title.textContent = item.title;
        const state = row.appendChild(document.createElement("span"));
        state.className = "job-state " + item.state;
        state.textContent = item.label;
        if (item.error || item.warning) row.appendChild(document.createElement("p")).textContent = item.error || item.warning;
        if (item.state === "ready") {
          const link = row.appendChild(document.createElement("a"));
          link.href = jobs.dataset.library + "#song-" + item.id;
          link.textContent = "Voir dans la bibliothèque";
        }
      }
    } catch (error) {
      // The next poll can recover from a temporary connection loss.
    }
  }
  window.setInterval(refreshJobs, 2200);
}

const library = document.querySelector("[data-library-list]");
if (library && library.querySelector("[data-search]")) {
  const list = library.querySelector("[data-songs]");
  const entries = Array.from(list.children);
  const search = library.querySelector("[data-search]");
  const sort = library.querySelector("[data-sort]");
  const favorites = library.querySelector("[data-favorites]");
  const collator = new Intl.Collator("fr", { sensitivity: "base" });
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
    for (const entry of [...entries].sort(orders[sort.value])) {
      entry.hidden = !normalize(entry.dataset.title).includes(query) || (onlyFavorites && entry.dataset.favorite !== "1");
      shown += Number(!entry.hidden);
      list.append(entry);
    }
    library.querySelector("[data-count]").textContent = shown + (shown === 1 ? " morceau" : " morceaux");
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

  function recordOpen(entry) {
    if (entry.dataset.opens !== undefined) {
      const opens = Number(entry.dataset.opens) + 1;
      const total = Number(entry.dataset.total) + 1;
      entry.dataset.opens = opens;
      entry.dataset.total = total;
      entry.querySelector("[data-my-count]").textContent = "Mes ouvertures : " + opens;
      entry.querySelector("[data-family-count]").textContent = total + " ouverture" + (total === 1 ? "" : "s") + " dans la famille";
    }
    if (["tested", "family"].includes(sort.value)) renderList();
  }

  async function getMidi(entry, share = false) {
    const form = entry.querySelector("[data-download-form]");
    const body = new FormData(form);
    if (share) body.set("share", "1");
    const response = await fetch(form.action, { method: "POST", body });
    if (!response.ok || response.redirected) throw new Error("Fichier indisponible.");
    return new File([await response.blob()], entry.dataset.filename, { type: "audio/midi" });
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
      status(entry, "Téléchargement impossible. Recharge la page et réessaie.");
    }
  }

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
        if (!response.ok || response.redirected) throw new Error("Favori indisponible.");
        const { favorite: selected } = await response.json();
        entry.dataset.favorite = selected ? "1" : "0";
        button.setAttribute("aria-pressed", String(selected));
        button.textContent = selected ? "★" : "☆";
        renderList();
      } catch (error) {
        status(entry, "Impossible de modifier le favori.");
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
    entry.querySelector("[data-player]").addEventListener("click", () => {
      download(entry, "Dans Symplethesia, importe le fichier MIDI téléchargé.");
    });

    const share = entry.querySelector("[data-share]");
    const probe = new File([new Uint8Array([0])], "test.mid", { type: "audio/midi" });
    if (!navigator.share || !navigator.canShare?.({ files: [probe] })) continue;
    share.hidden = false;
    let preparedFile = null;
    share.addEventListener("click", async () => {
      share.disabled = true;
      try {
        preparedFile ??= await getMidi(entry, true);
        if (navigator.userActivation && !navigator.userActivation.isActive) {
          status(entry, "Le MIDI est prêt. Touche de nouveau Partager.");
          return;
        }
        try {
          await navigator.share({ files: [preparedFile] });
        } catch (error) {
          if (error.name === "AbortError") return;
          await download(entry, "Le fichier est téléchargé. Tu peux l’ouvrir depuis tes fichiers.");
          return;
        }
        const response = await fetch(entry.dataset.opened, { method: "POST", headers: { "X-CSRF-Token": csrf } });
        if (response.ok && !response.redirected) recordOpen(entry);
        status(entry, "");
      } catch (error) {
        status(entry, "Impossible de préparer le partage.");
      } finally {
        share.disabled = false;
      }
    });
  }
}

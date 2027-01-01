import { PracticeTransport, bluetoothKeys, midiKey } from "./practice-engine.mjs?v=3";
import { BluetoothMidiInput, SystemMidiInput } from "./practice-midi.mjs";
import { PianoView, noteName } from "./practice-piano.mjs?v=4";
import { PracticeClock, nudgeTime } from "./practice-clock.mjs?v=3";

const root = document.querySelector("[data-practice]");
const select = name => root.querySelector(`[data-${name}]`);
const messages = JSON.parse(document.body.dataset.messages || "{}");
const t = message => Object.hasOwn(messages, message) ? messages[message] : message;
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const status = select("practice-status");
const inputStatus = select("input-status");
const COMPUTER_KEYS = "awsedftgyhujkolp";
const catalogSearch = select("catalog-search");
const catalogToggle = select("catalog-toggle");
const catalogPanel = select("catalog-panel");
const catalogKey = "piano-studio:catalog-expanded";
let openCatalog = !window.matchMedia("(max-width: 760px)").matches;
try {
  const saved = sessionStorage.getItem(catalogKey);
  if (saved !== null) openCatalog = saved === "true";
} catch { /* Use the layout default when browser storage is disabled. */ }
function setCatalog(open) {
  catalogPanel.hidden = !open;
  catalogToggle.setAttribute("aria-expanded", String(open));
}
setCatalog(openCatalog);
catalogToggle.addEventListener("click", () => {
  setCatalog(catalogPanel.hidden);
  try { sessionStorage.setItem(catalogKey, String(!catalogPanel.hidden)); }
  catch { /* The catalog can still be toggled for this page. */ }
});
catalogSearch.addEventListener("input", () => {
  const normalize = value => value.toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "");
  const query = normalize(catalogSearch.value.trim());
  for (const song of select("catalog").children) song.hidden = !normalize(song.textContent).includes(query);
});
const menus = [...root.querySelectorAll(".studio-menu")];
document.addEventListener("click", event => {
  for (const menu of menus) {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  }
});
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  const menu = menus.find(item => item.open);
  if (menu) {
    menu.open = false;
    menu.querySelector("summary").focus();
  }
});

class PianoAudio {
  constructor() {
    this.voices = new Map();
    this.songVoices = new Set();
    this.volume = .8;
  }

  enable() {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    this.context ??= new Audio();
    if (!this.output) {
      this.output = this.context.createDynamicsCompressor();
      this.master = this.context.createGain();
      this.master.gain.value = this.volume;
      this.output.connect(this.master).connect(this.context.destination);
    }
    if (this.context.state === "suspended") this.context.resume().catch(() => {});
  }

  setVolume(volume) {
    this.volume = volume;
    if (this.master) this.master.gain.setTargetAtTime(volume, this.context.currentTime, .02);
  }

  async loadClick(url) {
    if (!this.context) throw new Error();
    if (!this.sample) {
      const response = await fetch(url);
      if (!response.ok) throw new Error();
      this.sample = await this.context.decodeAudioData(await response.arrayBuffer());
    }
  }

  click(accent) {
    if (!this.sample || this.context.state !== "running") return;
    const source = this.context.createBufferSource();
    const gain = this.context.createGain();
    source.buffer = this.sample;
    gain.gain.value = accent ? .62 : .34;
    source.connect(gain).connect(this.output);
    source.onended = () => { source.disconnect(); gain.disconnect(); };
    source.start();
  }

  sound(pitch, velocity, duration, key = null) {
    if (this.context?.state !== "running") return;
    if (key !== null) this.silence(key);
    const ctx = this.context;
    const now = ctx.currentTime;
    const oscillator = ctx.createOscillator();
    const gain = ctx.createGain();
    oscillator.type = "triangle";
    oscillator.frequency.value = 440 * 2 ** ((pitch - 69) / 12);
    const volume = 0.1 * (velocity / 127) ** 1.4;
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(Math.max(volume, 0.001), now + 0.007);
    gain.gain.setTargetAtTime(0.0001, now + 0.007, 0.45);
    oscillator.connect(gain).connect(this.output);
    oscillator.start();
    const voice = { oscillator, gain };
    oscillator.onended = () => {
      oscillator.disconnect();
      gain.disconnect();
      this.songVoices.delete(voice);
      if (this.voices.get(key) === voice) this.voices.delete(key);
    };
    if (key === null) {
      this.songVoices.add(voice);
      this.releaseVoice(voice, now + duration);
    } else {
      this.voices.set(key, voice);
      oscillator.stop(now + 12);
    }
  }

  releaseVoice({ oscillator, gain }, at = this.context.currentTime) {
    gain.gain.setTargetAtTime(0.0001, at, 0.026);
    oscillator.stop(at + 0.13);
  }

  silence(key) {
    const voice = this.voices.get(key);
    if (voice) this.releaseVoice(voice);
    this.voices.delete(key);
  }

  stopSong() {
    for (const voice of this.songVoices) this.releaseVoice(voice);
    this.songVoices.clear();
  }
}

function timestamp(time, precise = false) {
  const seconds = Math.floor(time);
  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const fraction = Math.floor(time * 100) % 100;
  return precise ? `${clock}.${String(fraction).padStart(2, "0")}` : clock;
}

function connectKeyboard(audio, noteInput, releaseInput) {
  const picker = select("midi-port");
  const indicator = select("midi-indicator");
  const test = select("midi-test");
  const connect = select("connect");
  const bleButton = select("bluetooth");
  const key = "piano-studio:system-midi";
  let preferred;
  try { preferred = JSON.parse(localStorage.getItem(key)); } catch {}
  let bleStatus;
  let choices;
  let accessRequest;
  let readyPort;

  function remember(port) {
    try { localStorage.setItem(key, JSON.stringify(port)); } catch {}
  }

  function receive(source, note) {
    if (!note) return;
    if (note.velocity) {
      test.textContent = t("Dernière note : {note}").replace("{note}", noteName(note.pitch));
      test.hidden = false;
    }
    noteInput(source, note);
  }

  function clear(source) {
    test.hidden = true;
    releaseInput(`${source}:`);
  }

  const system = new SystemMidiInput({
    preferred,
    receive: event => {
      const note = midiKey(event.data);
      if (note?.velocity && system.preferred !== preferred) {
        preferred = system.preferred;
        remember(preferred);
      }
      receive("midi", note);
    },
    release: () => clear("midi"),
    update({ inputs, port, preferred, enabled, ready, failed }) {
      readyPort = ready ? port : null;
      if (!enabled) return;
      const next = JSON.stringify(inputs.map(input => [input.id, input.name]));
      if (next !== choices) {
        choices = next;
        const placeholder = new Option(t("Choisir l’entrée MIDI"), "");
        placeholder.disabled = true;
        picker.replaceChildren(placeholder, ...inputs.map(input => new Option(input.name || input.id, input.id)));
      }
      const selected = port?.id ?? "";
      if (picker.value !== selected) picker.value = selected;
      picker.hidden = !inputs.length;
      indicator.toggleAttribute("data-connected", ready);
      const name = port?.name || port?.id || preferred?.name || preferred?.id;
      if (ready) inputStatus.textContent = t("Entrée MIDI active : {name}").replace("{name}", name);
      else if (failed) inputStatus.textContent = t("Impossible d’ouvrir l’entrée MIDI : {name}").replace("{name}", name);
      else if (port) inputStatus.textContent = t("Ouverture de l’entrée MIDI…");
      else if (preferred) inputStatus.textContent = t("Entrée MIDI en attente : {name}").replace("{name}", name);
      else if (inputs.length) inputStatus.textContent = t("Choisis l’entrée de ton clavier et joue une note pour la tester.");
      else inputStatus.textContent = t("Aucune entrée MIDI détectée.");
    },
  });
  const ble = new BluetoothMidiInput({
    receive: event => {
      const value = event.target.value;
      for (const note of bluetoothKeys(new Uint8Array(value.buffer, value.byteOffset, value.byteLength))) {
        receive("bluetooth", note);
      }
    },
    release: () => clear("bluetooth"),
    update(state, device) {
      bleStatus = state;
      picker.hidden = true;
      indicator.toggleAttribute("data-connected", state === "ready");
      const labels = {
        connecting: "Connexion Bluetooth…",
        retrying: "Reconnexion Bluetooth en cours…",
        failed: "Impossible de reconnecter le clavier Bluetooth MIDI.",
        ready: "Bluetooth direct : {name}",
      };
      inputStatus.textContent = t(labels[state]).replace("{name}", device.name || "MIDI");
      bleButton.textContent = t(state === "failed" ? "Réessayer Bluetooth" : "Déconnecter Bluetooth");
    },
  });

  async function accessSystem() {
    if (system.access) return;
    accessRequest ??= navigator.requestMIDIAccess();
    try { system.use(await accessRequest); }
    finally { accessRequest = null; }
  }

  connect.addEventListener("click", async () => {
    audio.enable();
    if (!navigator.requestMIDIAccess) {
      inputStatus.textContent = t("Le clavier MIDI demande un navigateur compatible et une adresse HTTPS.");
      return;
    }
    connect.disabled = true;
    try {
      await accessSystem();
      ble.stop();
      bleButton.textContent = t("Bluetooth direct");
      system.enable(true);
      system.refresh(true);
    } catch {
      inputStatus.textContent = t("Impossible d’accéder aux entrées MIDI.");
    } finally {
      connect.disabled = false;
    }
  });

  picker.addEventListener("change", () => {
    const port = system.choose(picker.value);
    if (port) {
      preferred = port;
      remember(port);
    }
  });

  if (preferred?.id && navigator.requestMIDIAccess) void accessSystem().catch(() => {});

  if (!navigator.bluetooth) return;
  bleButton.hidden = false;
  bleButton.addEventListener("click", async () => {
    audio.enable();
    if (ble.device) {
      if (bleStatus === "failed") {
        void ble.connect(0);
        return;
      }
      ble.stop();
      indicator.removeAttribute("data-connected");
      bleButton.textContent = t("Bluetooth direct");
      inputStatus.textContent = t("Clavier Bluetooth déconnecté.");
      if (system.access) system.enable(true);
      return;
    }
    bleButton.disabled = true;
    try {
      const device = await ble.select(navigator.bluetooth);
      system.enable(false);
      void ble.start(device);
    } catch (error) {
      if (error.name !== "NotFoundError" && !readyPort) {
        inputStatus.textContent = t("Impossible de connecter le clavier Bluetooth MIDI.");
      }
    } finally {
      bleButton.disabled = false;
    }
  });
}

function setup(notes, timing, savedLoop) {
  const transport = new PracticeTransport(notes);
  const piano = new PianoView(select("piano"), notes);
  const audio = new PianoAudio();
  const inputs = new Map();
  const play = select("play");
  const position = select("position");
  const time = select("time");
  const mode = select("mode");
  const speed = select("speed");
  const loopButton = select("loop");
  const loopRange = select("loop-range");
  const loopBand = select("loop-band");
  const loopSaveStatus = select("loop-save-status");
  const markers = [...root.querySelectorAll("[data-marker]")];
  const bpm = select("bpm");
  const click = select("click");
  const clickStatus = select("click-status");
  const tempo = select("tempo");
  const meter = select("meter");
  const measure = select("measure");
  let clock = new PracticeClock(timing);
  let clicking = false;
  let lastPulse;
  let loopStart;
  let loopEnd;
  const loopSaveKey = `piano-studio:pending-loop:${JSON.stringify([root.dataset.account, root.dataset.loopSave])}`;
  let pendingLoop;
  let savingLoop = false;
  try {
    pendingLoop = sessionStorage.getItem(loopSaveKey);
    if (pendingLoop) savedLoop = JSON.parse(pendingLoop);
  } catch {
    pendingLoop = null;
  }

  function updateClock() {
    clock = new PracticeClock(timing, Number(bpm.value));
    tempo.title = clock.assumedTempo && clock.available ? t("Tempo par défaut") : t("Tempo à la vitesse de lecture");
    meter.title = clock.assumedMeter && clock.available ? t("Mesure par défaut") : "";
    lastPulse = undefined;
  }
  bpm.addEventListener("change", () => {
    if (bpm.value) bpm.value = Math.max(20, Math.min(300, Number(bpm.value)));
    updateClock();
  });
  updateClock();
  click.addEventListener("click", async () => {
    clicking = !clicking;
    click.setAttribute("aria-pressed", String(clicking));
    clickStatus.hidden = true;
    if (!clicking) return;
    if (!clock.available) {
      if (!bpm.value) bpm.value = 120;
      updateClock();
    }
    audio.enable();
    try {
      await audio.loadClick(root.dataset.clickSound);
    } catch {
      clicking = false;
      click.setAttribute("aria-pressed", "false");
      clickStatus.textContent = t("Clic du métronome indisponible.");
      clickStatus.hidden = false;
    }
  });
  select("volume").addEventListener("input", event => audio.setVolume(Number(event.target.value) / 100));
  select("ahead").addEventListener("change", event => { piano.ahead = Number(event.target.value); });
  select("note-labels").addEventListener("click", event => {
    piano.labels = !piano.labels;
    event.currentTarget.setAttribute("aria-pressed", String(piano.labels));
  });
  for (const control of root.querySelectorAll("[data-hand]")) {
    control.addEventListener("click", () => {
      const hand = control.dataset.hand;
      if (!transport.muted.delete(hand)) transport.muted.add(hand);
      control.setAttribute("aria-pressed", String(!transport.muted.has(hand)));
      seek(transport.position);
    });
  }

  function noteInput(source, { pitch, velocity }) {
    const id = `${source}:${pitch}`;
    if (velocity) {
      inputs.set(id, pitch);
      transport.press(pitch);
      audio.sound(pitch, velocity, null, id);
    } else {
      inputs.delete(id);
      if (![...inputs.values()].includes(pitch)) transport.release(pitch);
      audio.silence(id);
    }
  }

  function releaseInput(source) {
    for (const [id, pitch] of inputs) {
      if (id.startsWith(source)) noteInput(id.slice(0, id.lastIndexOf(":")), { pitch, velocity: 0 });
    }
  }

  connectKeyboard(audio, noteInput, releaseInput);

  play.addEventListener("click", () => {
    audio.enable();
    if (transport.playing) {
      transport.playing = false;
      audio.stopSong();
    } else {
      transport.play();
    }
  });

  function seek(target) {
    audio.stopSong();
    lastPulse = undefined;
    transport.seek(target);
  }

  position.addEventListener("input", () => {
    const target = Number(position.value);
    if (transport.loop && (target < transport.loop.start || target >= transport.loop.end)) transport.playing = false;
    seek(target);
  });
  for (const surface of [position, piano.canvas.parentElement]) {
    surface.addEventListener("wheel", event => {
      if (!event.deltaY || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      transport.playing = false;
      seek(nudgeTime(transport.position, Math.sign(event.deltaY), event.shiftKey));
    }, { passive: false });
  }
  mode.addEventListener("change", () => {
    transport.mode = mode.value;
    seek(transport.position);
  });
  speed.addEventListener("change", () => { transport.speed = Number(speed.value); });

  function setLoop(enabled) {
    transport.loop = enabled ? { start: loopStart, end: loopEnd } : null;
    loopButton.setAttribute("aria-pressed", String(enabled));
  }

  function updateLoopRange(enable = Boolean(transport.loop)) {
    const valid = loopEnd > loopStart;
    loopButton.disabled = !valid;
    const start = loopStart === undefined ? "—" : timestamp(loopStart, true);
    const end = loopEnd === undefined ? "—" : timestamp(loopEnd, true);
    loopRange.textContent = `A ${start} · B ${end}`;
    loopBand.hidden = !valid;
    if (valid) {
      loopBand.style.setProperty("--start", `${100 * loopStart / transport.duration}%`);
      loopBand.style.setProperty("--size", `${100 * (loopEnd - loopStart) / transport.duration}%`);
    }
    setLoop(valid && enable);
  }

  async function syncLoop() {
    if (savingLoop || !pendingLoop) return;
    savingLoop = true;
    const snapshot = pendingLoop;
    try {
      const response = await fetch(root.dataset.loopSave, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: snapshot,
        keepalive: true,
      });
      if (!response.ok || response.redirected) throw new Error();
      if (pendingLoop === snapshot) {
        pendingLoop = null;
        try { sessionStorage.removeItem(loopSaveKey); } catch {}
      }
      loopSaveStatus.hidden = true;
    } catch {
      loopSaveStatus.textContent = t("Sauvegarde de la boucle en attente.");
      loopSaveStatus.hidden = false;
    } finally {
      savingLoop = false;
      if (pendingLoop && pendingLoop !== snapshot) void syncLoop();
    }
  }

  function saveLoop() {
    pendingLoop = JSON.stringify({ start: loopStart, end: loopEnd ?? null, enabled: Boolean(transport.loop) });
    try { sessionStorage.setItem(loopSaveKey, pendingLoop); } catch {}
    void syncLoop();
  }

  if (Number.isFinite(savedLoop?.start) && savedLoop.start >= 0 && savedLoop.start < transport.duration) {
    loopStart = savedLoop.start;
    if (Number.isFinite(savedLoop.end) && savedLoop.end > loopStart) {
      loopEnd = Math.min(savedLoop.end, transport.duration);
    }
    updateLoopRange(savedLoop.enabled);
    seek(loopStart);
  }
  window.addEventListener("online", syncLoop);
  void syncLoop();

  select("loop-start").addEventListener("click", () => {
    loopStart = Math.min(transport.position, Math.max(0, transport.duration - .01));
    if (loopEnd <= loopStart) loopEnd = undefined;
    updateLoopRange(true);
    saveLoop();
  });
  select("loop-end").addEventListener("click", () => {
    if (loopStart === undefined) loopStart = 0;
    loopEnd = Math.min(transport.duration, transport.position > loopStart ? transport.position : loopStart + 1);
    updateLoopRange(true);
    if (loopEnd <= loopStart) {
      loopRange.textContent = t("Place B après A.");
      return;
    }
    saveLoop();
  });
  loopButton.addEventListener("click", () => {
    setLoop(!transport.loop);
    saveLoop();
  });

  function moveMarker(marker, value) {
    const time = Math.round(value * 100) / 100;
    if (marker.dataset.marker === "A") {
      loopStart = Math.max(0, Math.min(time, (loopEnd ?? transport.duration) - .01));
    } else {
      loopEnd = Math.min(transport.duration, Math.max(time, loopStart + .01));
    }
    updateLoopRange();
  }
  for (const marker of markers) {
    const value = () => marker.dataset.marker === "A" ? loopStart : loopEnd;
    let drag;
    marker.addEventListener("pointerdown", event => {
      if (event.button !== 0) return;
      transport.playing = false;
      audio.stopSong();
      drag = { time: value(), y: event.clientY, pointer: event.pointerId };
      marker.setPointerCapture(event.pointerId);
    });
    marker.addEventListener("pointermove", event => {
      if (drag?.pointer !== event.pointerId || !marker.hasPointerCapture(event.pointerId)) return;
      const position = transport.position;
      const time = drag.time + piano.timeOffset(drag.y - event.clientY);
      moveMarker(marker, Math.max(position, Math.min(position + piano.ahead, time)));
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      marker.addEventListener(type, event => {
        if (drag?.pointer !== event.pointerId) return;
        if (value() !== drag.time) saveLoop();
        drag = null;
      });
    }
    marker.addEventListener("keydown", event => {
      if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      transport.playing = false;
      audio.stopSong();
      moveMarker(marker, nudgeTime(value(), ["ArrowUp", "ArrowRight"].includes(event.key) ? 1 : -1, event.shiftKey));
      saveLoop();
    });
  }

  piano.canvas.addEventListener("pointerdown", event => {
    const pitch = piano.position(event);
    if (pitch === null) return;
    piano.canvas.setPointerCapture(event.pointerId);
    audio.enable();
    noteInput(`touch-${event.pointerId}`, { pitch, velocity: 90 });
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    piano.canvas.addEventListener(type, event => releaseInput(`touch-${event.pointerId}:`));
  }
  window.addEventListener("keydown", event => {
    if (event.repeat || event.altKey || event.ctrlKey || event.metaKey ||
        event.target.closest?.("button, input, select, textarea, a, summary")) return;
    const index = event.key.length === 1 ? COMPUTER_KEYS.indexOf(event.key.toLowerCase()) : -1;
    if (index < 0) return;
    audio.enable();
    noteInput(`key-${event.code}`, { pitch: 60 + index, velocity: 90 });
  });
  window.addEventListener("keyup", event => releaseInput(`key-${event.code}:`));
  window.addEventListener("blur", () => {
    releaseInput("key-");
    releaseInput("touch-");
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      transport.playing = false;
      audio.stopSong();
    }
  });

  let previous = performance.now();
  function output(element, value) {
    if (element.value !== value) element.value = value;
  }
  function frame(now) {
    const elapsed = Math.max(0, Math.min(0.1, (now - previous) / 1000));
    const { notes: sounding, looped } = transport.advance(elapsed);
    previous = now;
    if (looped) audio.stopSong();
    for (const note of sounding) audio.sound(note.pitch, note.velocity, (note.end - note.start) / transport.speed);
    const beat = clock.at(transport.position);
    const moved = transport.playing && !transport.expected.length;
    if (clicking && moved && beat && beat.pulse !== lastPulse && (!looped || beat.phase < .04)) {
      if (lastPulse !== undefined || beat.phase < .08) audio.click(beat.accent);
    }
    if (moved) lastPulse = beat?.pulse;
    else if (!transport.playing) lastPulse = undefined;
    click.classList.toggle("beat-active", clicking && moved && beat?.phase < .15);
    output(tempo, beat ? `${clock.assumedTempo ? "≈ " : ""}${Math.round(beat.bpm * transport.speed)} BPM` : "— BPM");
    output(meter, beat ? `${clock.assumedMeter ? "≈ " : ""}${beat.signature}` : "—");
    output(measure, beat ? t("Mesure {number}").replace("{number}", beat.measure) : "—");
    const grid = clock.grid(transport.position, transport.position + piano.ahead);
    piano.draw(transport.position, transport.pressed, transport.expected, transport.muted, grid);
    for (const marker of markers) {
      const point = marker.dataset.marker === "A" ? loopStart : loopEnd;
      const visible = point !== undefined && point >= transport.position - .005 &&
        point <= transport.position + piano.ahead;
      if (marker.hidden === visible) marker.hidden = !visible;
      if (visible) marker.style.setProperty("--marker-y", `${piano.markerY(point, transport.position)}px`);
    }
    position.value = transport.position;
    output(time, `${timestamp(transport.position, true)} / ${timestamp(transport.duration, true)}`);
    const label = t(transport.playing ? "Pause" : "Lecture");
    if (play.textContent !== label) play.textContent = label;
    play.toggleAttribute("data-playing", transport.playing);
    const hint = transport.expected.length
      ? t("Joue {notes} pour continuer.").replace("{notes}", transport.expected.map(noteName).join(" + "))
      : "";
    if (status.textContent !== hint) status.textContent = hint;
    window.requestAnimationFrame(frame);
  }

  position.max = transport.duration;
  for (const control of [play, position, select("loop-start"), select("loop-end")]) control.disabled = false;
  window.requestAnimationFrame(frame);
}

try {
  const response = await fetch(root.dataset.notes, { cache: "no-store" });
  if (!response.ok || response.redirected) throw new Error();
  const { notes, timing, loop, revision } = await response.json();
  if (notes.length) {
    setup(notes, timing, loop);
    if (revision) {
      const version = select("midi-version");
      version.textContent = t("Version MIDI {revision}").replace("{revision}", revision);
      version.hidden = false;
    }
    fetch(root.dataset.opened, { method: "POST", headers: { "X-CSRF-Token": csrf } }).catch(() => {});
  } else {
    status.textContent = t("Ce morceau ne contient aucune note jouable.");
  }
} catch {
  status.textContent = t("Impossible de lire ce MIDI.");
}

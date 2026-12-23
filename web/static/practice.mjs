import { PracticeTransport, bluetoothKeys, midiKey } from "./practice-engine.mjs";
import { PianoView, noteName } from "./practice-piano.mjs?v=2";

const root = document.querySelector("[data-practice]");
const select = name => root.querySelector(`[data-${name}]`);
const messages = JSON.parse(document.body.dataset.messages || "{}");
const t = message => Object.hasOwn(messages, message) ? messages[message] : message;
const status = select("practice-status");
const inputStatus = select("input-status");
const MIDI_SERVICE = "03b80e5a-ede8-4b33-a751-6ce34ec4c700";
const MIDI_CHARACTERISTIC = "7772e5db-3868-4112-a1a9-f2669d106bf3";
const COMPUTER_KEYS = "awsedftgyhujkolp";

class PianoAudio {
  constructor() {
    this.voices = new Map();
    this.songVoices = new Set();
  }

  enable() {
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    this.context ??= new Audio();
    if (!this.output) {
      this.output = this.context.createDynamicsCompressor();
      this.output.connect(this.context.destination);
    }
    if (this.context.state === "suspended") this.context.resume().catch(() => {});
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

function setup(notes) {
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
  const midiPort = select("midi-port");
  const bleButton = select("bluetooth");
  let loopStart;
  let loopEnd;
  let midiAccess;
  let port;
  let bleDevice;
  let blePort;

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

  function receiveMidi(event) {
    const note = midiKey(event.data);
    if (note) noteInput("midi", note);
  }

  function selectPort() {
    if (port) port.removeEventListener("midimessage", receiveMidi);
    releaseInput("midi:");
    port = midiAccess.inputs.get(midiPort.value);
    if (port && !blePort) port.addEventListener("midimessage", receiveMidi);
  }

  function updateMidiPorts() {
    const selected = midiPort.value;
    const connected = [...midiAccess.inputs.values()].filter(input => input.state === "connected");
    midiPort.replaceChildren(...connected.map(input => new Option(input.name || input.id, input.id)));
    if (connected.some(input => input.id === selected)) midiPort.value = selected;
    midiPort.hidden = !connected.length || Boolean(blePort);
    selectPort();
    if (!blePort) inputStatus.textContent = connected.length ? t("Clavier MIDI connecté.") : t("Aucune entrée MIDI détectée.");
  }

  select("connect").addEventListener("click", async () => {
    audio.enable();
    if (!navigator.requestMIDIAccess) {
      inputStatus.textContent = t("Le clavier MIDI demande un navigateur compatible et une adresse HTTPS.");
      return;
    }
    try {
      if (!midiAccess) {
        midiAccess = await navigator.requestMIDIAccess();
        midiAccess.addEventListener("statechange", updateMidiPorts);
      }
      bleDevice?.gatt.disconnect();
      updateMidiPorts();
    } catch {
      inputStatus.textContent = t("Impossible d’accéder aux entrées MIDI.");
    }
  });
  midiPort.addEventListener("change", selectPort);

  function receiveBluetooth(event) {
    const data = event.target.value;
    for (const note of bluetoothKeys(new Uint8Array(data.buffer, data.byteOffset, data.byteLength))) {
      noteInput("bluetooth", note);
    }
  }

  function bluetoothDisconnected(event) {
    if (event.target !== bleDevice) return;
    blePort?.removeEventListener("characteristicvaluechanged", receiveBluetooth);
    blePort = null;
    bleDevice = null;
    bleButton.textContent = t("Bluetooth MIDI");
    releaseInput("bluetooth:");
    if (midiAccess) updateMidiPorts();
    inputStatus.textContent = t("Clavier Bluetooth déconnecté.");
  }

  if (navigator.bluetooth) {
    bleButton.hidden = false;
    bleButton.addEventListener("click", async () => {
      audio.enable();
      if (bleDevice?.gatt.connected) {
        bleDevice.gatt.disconnect();
        return;
      }
      bleButton.disabled = true;
      try {
        bleDevice = await navigator.bluetooth.requestDevice({ filters: [{ services: [MIDI_SERVICE] }] });
        bleDevice.addEventListener("gattserverdisconnected", bluetoothDisconnected, { once: true });
        const server = await bleDevice.gatt.connect();
        const service = await server.getPrimaryService(MIDI_SERVICE);
        blePort = await service.getCharacteristic(MIDI_CHARACTERISTIC);
        await blePort.startNotifications();
        blePort.addEventListener("characteristicvaluechanged", receiveBluetooth);
        port?.removeEventListener("midimessage", receiveMidi);
        releaseInput("midi:");
        midiPort.hidden = true;
        bleButton.textContent = t("Déconnecter Bluetooth");
        inputStatus.textContent = bleDevice.name || t("Clavier Bluetooth connecté.");
      } catch {
        if (bleDevice?.gatt.connected) bleDevice.gatt.disconnect();
        inputStatus.textContent = t("Impossible de connecter le clavier Bluetooth MIDI.");
      } finally {
        bleButton.disabled = false;
      }
    });
  }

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
    transport.seek(target);
  }

  position.addEventListener("input", () => seek(Number(position.value)));
  mode.addEventListener("change", () => {
    transport.mode = mode.value;
    seek(transport.position);
  });
  speed.addEventListener("change", () => { transport.speed = Number(speed.value); });

  function setLoop(enabled) {
    transport.loop = enabled ? { start: loopStart, end: loopEnd } : null;
    loopButton.setAttribute("aria-pressed", String(enabled));
  }

  function updateLoopRange() {
    const valid = loopEnd > loopStart;
    loopButton.disabled = !valid;
    const start = loopStart === undefined ? "—" : timestamp(loopStart, true);
    const end = loopEnd === undefined ? "—" : timestamp(loopEnd, true);
    loopRange.textContent = `A ${start} · B ${end}`;
    setLoop(valid);
  }

  select("loop-start").addEventListener("click", () => {
    loopStart = transport.position;
    if (loopEnd <= loopStart) loopEnd = undefined;
    updateLoopRange();
  });
  select("loop-end").addEventListener("click", () => {
    if (loopStart === undefined) loopStart = 0;
    if (transport.position <= loopStart) {
      loopRange.textContent = t("Place B après A.");
      return;
    }
    loopEnd = transport.position;
    updateLoopRange();
  });
  loopButton.addEventListener("click", () => setLoop(!transport.loop));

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
        event.target.closest?.("button, input, select, textarea, a")) return;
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
  function frame(now) {
    const elapsed = Math.max(0, Math.min(0.1, (now - previous) / 1000));
    const { notes: sounding, looped } = transport.advance(elapsed);
    previous = now;
    if (looped) audio.stopSong();
    for (const note of sounding) audio.sound(note.pitch, note.velocity, (note.end - note.start) / transport.speed);
    piano.draw(transport.position, transport.pressed, transport.expected);
    position.value = transport.position;
    const currentTime = `${timestamp(transport.position)} / ${timestamp(transport.duration)}`;
    if (time.value !== currentTime) time.value = currentTime;
    const label = t(transport.playing ? "Pause" : "Lecture");
    if (play.textContent !== label) play.textContent = label;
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
  const response = await fetch(root.dataset.notes);
  if (!response.ok || response.redirected) throw new Error();
  const { notes } = await response.json();
  if (notes.length) {
    setup(notes);
    const csrf = document.querySelector('meta[name="csrf-token"]').content;
    fetch(root.dataset.opened, { method: "POST", headers: { "X-CSRF-Token": csrf } }).catch(() => {});
  } else {
    status.textContent = t("Ce morceau ne contient aucune note jouable.");
  }
} catch {
  status.textContent = t("Impossible de lire ce MIDI.");
}

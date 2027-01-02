const SAMPLE_ROOTS = [
  [21, "A0"], [27, "Ds1"], [33, "A1"], [39, "Ds2"], [45, "A2"], [51, "Ds3"],
  [57, "A3"], [63, "Ds4"], [69, "A4"], [75, "Ds5"], [81, "A5"], [87, "Ds6"],
  [93, "A6"], [99, "Ds7"], [105, "A7"], [108, "C8"],
];

export class PianoAudio {
  constructor(onInstrumentStatus = () => {}) {
    this.onInstrumentStatus = onInstrumentStatus;
    this.instrument = "grand";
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
    const resumed = this.context.state === "suspended" ? this.context.resume().catch(() => {}) : undefined;
    void this.prepareInstrument();
    return resumed;
  }

  setInstrument(instrument) {
    if (this.instrument === instrument) return;
    this.instrument = instrument;
    if (this.instrument === "grand" && this.failed) {
      this.failed = false;
      this.loadingPiano = null;
    }
    this.onInstrumentStatus("");
    void this.prepareInstrument();
  }

  async prepareInstrument() {
    if (!this.context || this.instrument !== "grand" || this.pianoBuffers) return;
    if (this.loadingPiano) return this.loadingPiano;
    this.onInstrumentStatus("loading");
    const signal = AbortSignal.timeout?.(15000);
    this.loadingPiano = Promise.all(SAMPLE_ROOTS.map(async ([pitch, filename]) => {
      const url = new URL(`./grand-piano/${filename}.mp3`, import.meta.url);
      const response = await fetch(url, { signal });
      if (!response.ok) throw new Error("Missing piano sample");
      const buffer = await this.context.decodeAudioData(await response.arrayBuffer());
      return { pitch, buffer };
    })).then(buffers => {
      this.pianoBuffers = buffers;
      if (this.instrument === "grand") this.onInstrumentStatus("");
    }).catch(() => {
      this.failed = true;
      if (this.instrument === "grand") this.onInstrumentStatus("fallback");
    });
    return this.loadingPiano;
  }

  setVolume(volume) {
    this.volume = volume;
    if (this.master) this.master.gain.setTargetAtTime(volume, this.context.currentTime, .02);
  }

  async loadClick(url) {
    if (!this.context) throw new Error();
    if (!this.clickSample) {
      const response = await fetch(url);
      if (!response.ok) throw new Error();
      this.clickSample = await this.context.decodeAudioData(await response.arrayBuffer());
    }
  }

  click(accent) {
    if (!this.clickSample || this.context.state !== "running") return;
    const source = this.context.createBufferSource();
    const gain = this.context.createGain();
    source.buffer = this.clickSample;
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
    const gain = ctx.createGain();
    const dynamics = (velocity / 127) ** 1.4;
    let source;
    let release;
    if (this.instrument === "grand" && this.pianoBuffers) {
      const closest = this.pianoBuffers.reduce((best, sample) =>
        Math.abs(sample.pitch - pitch) < Math.abs(best.pitch - pitch) ? sample : best);
      source = ctx.createBufferSource();
      source.buffer = closest.buffer;
      source.playbackRate.value = 2 ** ((pitch - closest.pitch) / 12);
      gain.gain.setValueAtTime(.68 * dynamics, now);
      release = .055;
    } else {
      source = ctx.createOscillator();
      source.type = "triangle";
      source.frequency.value = 440 * 2 ** ((pitch - 69) / 12);
      gain.gain.setValueAtTime(.0001, now);
      gain.gain.exponentialRampToValueAtTime(Math.max(.1 * dynamics, .001), now + .007);
      gain.gain.setTargetAtTime(.0001, now + .007, .45);
      release = .026;
    }
    source.connect(gain).connect(this.output);
    const voice = { source, gain, release };
    source.onended = () => {
      source.disconnect();
      gain.disconnect();
      this.songVoices.delete(voice);
      if (this.voices.get(key) === voice) this.voices.delete(key);
    };
    source.start();
    if (key === null) {
      this.songVoices.add(voice);
      this.releaseVoice(voice, now + duration);
    } else {
      this.voices.set(key, voice);
      source.stop(now + 12);
    }
  }

  releaseVoice({ source, gain, release }, at = this.context.currentTime) {
    gain.gain.cancelScheduledValues(at);
    gain.gain.setTargetAtTime(.0001, at, release);
    source.stop(at + 5 * release);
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

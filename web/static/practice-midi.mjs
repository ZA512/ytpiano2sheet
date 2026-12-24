const MIDI_SERVICE = "03b80e5a-ede8-4b33-a751-6ce34ec4c700";
const MIDI_CHARACTERISTIC = "7772e5db-3868-4112-a1a9-f2669d106bf3";
const ALSA_ADDRESS = /\s+\d+:\d+$/;

function portName(port) {
  return (port.name || "").trim().replace(ALSA_ADDRESS, "").toLowerCase();
}

export function selectMidiInput(inputs, preferred) {
  if (preferred) {
    const name = portName(preferred);
    const sameDevice = port => portName(port) === name &&
      (port.manufacturer || "") === (preferred.manufacturer || "");
    const exact = inputs.find(port => port.id === preferred.id && (!name || sameDevice(port)));
    if (exact) return exact;
    // A reconnected ALSA device may have been assigned a different client number.
    const sameName = name ? inputs.filter(sameDevice) : [];
    return sameName.length === 1 ? sameName[0] : null;
  }
  const keyboards = inputs.filter(port => !/midi through|webmidi input/i.test(port.name || ""));
  return keyboards.length === 1 ? keyboards[0] : null;
}

export class SystemMidiInput {
  constructor({ preferred, receive, release, update, delays = [600, 1500] }) {
    this.preferred = preferred;
    this.receive = receive;
    this.release = release;
    this.update = update;
    this.delays = delays;
    this.enabled = true;
  }

  use(access) {
    if (this.access) return;
    this.access = access;
    access.addEventListener("statechange", event => {
      if (event.port?.type !== "output") this.refresh();
    });
    this.refresh();
  }

  enable(enabled) {
    this.enabled = enabled;
    this.refresh();
  }

  choose(id) {
    const port = this.access?.inputs.get(id);
    if (port?.state !== "connected") return null;
    this.preferred = { id: port.id, name: port.name, manufacturer: port.manufacturer };
    this.refresh(true);
    return this.preferred;
  }

  refresh(retry = false) {
    this.inputs = [...(this.access?.inputs.values() ?? [])].filter(port => port.state === "connected");
    const next = this.enabled ? selectMidiInput(this.inputs, this.preferred) : null;
    if (next !== this.port) {
      const previous = this.port;
      this.port = next;
      clearTimeout(this.timer);
      this.timer = undefined;
      this.opening = null;
      this.failed = false;
      if (previous) {
        previous.removeEventListener("midimessage", this.receive);
        this.release();
        previous.close().catch(() => {});
      }
      if (next && !this.preferred) {
        this.preferred = { id: next.id, name: next.name, manufacturer: next.manufacturer };
      }
      if (next) this.open(next);
    } else if (next && !this.opening && this.timer === undefined &&
               (this.failed ? retry : next.connection === "closed")) {
      this.open(next);
    }
    this.report();
  }

  async open(port, attempt = 0) {
    this.failed = false;
    const opening = {};
    this.opening = opening;
    try {
      await port.open();
      if (this.port === port && this.opening === opening) port.addEventListener("midimessage", this.receive);
    } catch {
      if (this.port === port && this.opening === opening) {
        if (attempt < this.delays.length) {
          this.timer = setTimeout(() => {
            this.timer = undefined;
            if (this.port === port) void this.open(port, attempt + 1);
          }, this.delays[attempt]);
        } else {
          this.failed = true;
        }
      }
    } finally {
      if (this.opening === opening) {
        this.opening = null;
        this.report();
      }
    }
  }

  report() {
    this.update({
      inputs: this.inputs,
      port: this.port,
      preferred: this.preferred,
      enabled: this.enabled,
      ready: this.port?.connection === "open" && !this.opening && !this.failed,
      failed: this.failed,
    });
  }
}

export class BluetoothMidiInput {
  constructor({ receive, release, update, delays = [1000, 2000, 4000] }) {
    this.receive = receive;
    this.release = release;
    this.update = update;
    this.delays = delays;
    this.disconnected = event => {
      if (this.device !== event.target) return;
      this.detach();
      if (!this.pending && this.timer === undefined) this.retry(0);
    };
  }

  async select(bluetooth) {
    return bluetooth.requestDevice({ filters: [{ services: [MIDI_SERVICE] }] });
  }

  start(device) {
    this.stop();
    this.device = device;
    device.addEventListener("gattserverdisconnected", this.disconnected);
    return this.connect(0);
  }

  stop() {
    clearTimeout(this.timer);
    this.timer = undefined;
    if (!this.device) return;
    const device = this.device;
    this.device = null;
    this.pending = null;
    device.removeEventListener("gattserverdisconnected", this.disconnected);
    this.detach();
    device.gatt.disconnect();
  }

  detach() {
    if (!this.characteristic) return;
    this.characteristic.removeEventListener("characteristicvaluechanged", this.receive);
    this.characteristic = null;
    this.release();
  }

  retry(index) {
    if (index >= this.delays.length) {
      this.update("failed", this.device);
      return;
    }
    const device = this.device;
    this.update("retrying", device);
    this.timer = setTimeout(() => {
      this.timer = undefined;
      if (this.device === device) void this.connect(index + 1);
    }, this.delays[index]);
  }

  async connect(attempt) {
    const device = this.device;
    const pending = {};
    this.pending = pending;
    const current = () => this.device === device && this.pending === pending;
    this.update(attempt ? "retrying" : "connecting", device);
    try {
      const server = await device.gatt.connect();
      if (!current()) {
        if (this.device !== device && server.connected) server.disconnect();
        return;
      }
      const service = await server.getPrimaryService(MIDI_SERVICE);
      if (!current()) return;
      const characteristic = await service.getCharacteristic(MIDI_CHARACTERISTIC);
      if (!current()) return;
      await characteristic.startNotifications();
      if (!current()) return;
      if (!server.connected) throw new Error("Bluetooth connection closed");
      this.characteristic = characteristic;
      characteristic.addEventListener("characteristicvaluechanged", this.receive);
      this.update("ready", device);
    } catch {
      if (current()) {
        if (device.gatt.connected) device.gatt.disconnect();
        this.retry(attempt);
      }
    } finally {
      if (current()) this.pending = null;
    }
  }
}

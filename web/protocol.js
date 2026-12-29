// WebHID port of openajazz/protocol.py + openajazz/control.py.  See PROTOCOL.md.
import { DATA } from "./data.js";

export const VENDOR_ID = 0x1a2c;
export const PRODUCTS = { 0xa036: "AK820 Max Plus, USB", 0x8fff: "AK820 Max Plus, 2.4G" };
const MAGIC = [0xaa, 0x55, 0xcc, 0x33];
const LEN = 64, CHUNK = 54, LED_SLOTS = 108;
const CMD = {
  KEY_CHUNK0: 0x00, REMAP: 0x04, LIGHT: 0x07, FACTORY_RESET: 0x08, STREAM_BEGIN: 0x09,
  CUSTOM_BEGIN: 0x0b, SLEEP: 0x0c, RESPONSE: 0x0d, STATUS: 0x0e, RESET_KEYS: 0x0f,
  FN_SWITCH: 0x10, FRAME_BASE: 0xf0, CUSTOM_BASE: 0xf6,
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export const BOARDS = {
  maxPlus: { ...DATA.boards.maxPlus, modes: DATA.modes },
  pro: { ...DATA.boards.pro, modes: DATA.pro.modes },
};
// `mode` if the board has it as a stored effect, else its static effect
export const fitMode = (board, mode) =>
  (mode !== 22 && mode !== 23 && board.modes.some((m) => m.mode === mode) ? mode : board.staticMode);

export const hidSupported = () => "hid" in navigator;

// -- keys ------------------------------------------------------------------
export function keyCode(name) {
  const n0 = name.trim().toLowerCase();
  if (n0.startsWith("0x")) return parseInt(n0, 16);
  const n = DATA.aliases[n0] ?? n0;
  if (n === "fn") return DATA.fnCode;
  if (n in DATA.hid) return DATA.hid[n];
  throw new Error(`unknown key '${name}'`);
}
export function targetCode(name) {
  const n = DATA.aliases[name.trim().toLowerCase()] ?? name.trim().toLowerCase();
  return n in DATA.media ? DATA.media[n] : keyCode(name);
}
export function codeName(code) {
  for (const table of [DATA.hid, DATA.media])
    for (const [n, c] of Object.entries(table)) if (c === code) return n;
  return code === DATA.fnCode ? "fn" : "0x" + code.toString(16).padStart(2, "0");
}

// Macro timing byte, mirrors sub_4232d0 (see encode_delay in protocol.py).
export function encodeDelay(release, ms) {
  const d = Math.min(Math.max(ms, 0), 31000);
  let hi = 0, lo = 0, count;
  if (d <= 10) count = 1;
  else if (d <= 310) count = Math.floor(d / 10);
  else if (d <= 1550) { count = Math.floor(d / 50); lo = 1; }
  else if (d <= 3100) { count = Math.floor(d / 100); lo = 1; }
  else { count = Math.floor(d / 1000); hi = 1; lo = 1; }
  return ((release ? 1 : 0) << 7) | (hi << 6) | (lo << 5) | (count & 0x1f);
}

export function parseMacroEvents(text, defaultDelay = 10) {
  const events = [];
  for (const tok of text.trim().split(/\s+/).filter(Boolean)) {
    const [body, delayStr] = tok.split("@");
    const delay = delayStr ? parseInt(delayStr, 10) : defaultDelay;
    if ((body[0] === "+" || body[0] === "-") && body.length > 1) {
      events.push([keyCode(body.slice(1)), body[0] === "-", delay]);
    } else {
      const c = keyCode(body);
      events.push([c, false, defaultDelay], [c, true, delay]);
    }
  }
  return events;
}

// -- transport -------------------------------------------------------------
export class Keyboard {
  constructor(device, { log = () => {}, simulated = false } = {}) {
    this.device = device;
    this.board = BOARDS.maxPlus;
    this.simulated = simulated;
    this.log = log;
    this.replies = [];
    this.waiters = [];
    this.queue = Promise.resolve();
    this.onInput = (e) => this._input(new Uint8Array(e.data.buffer));
  }

  static filters() {
    return [{ vendorId: VENDOR_ID, usagePage: 0xff02, usage: 0x02 }];
  }

  static isControl(device) {
    return device.collections.some((c) => c.usagePage === 0xff02 && c.usage === 0x02);
  }

  static async open(device, opts) {
    if (!device.opened) await device.open();
    const kb = new Keyboard(device, opts);
    device.addEventListener("inputreport", kb.onInput);
    return kb;
  }

  get name() {
    if (this.simulated) return "simulated keyboard";
    return PRODUCTS[this.device.productId] ?? this.device.productName ?? "keyboard";
  }

  async close() {
    if (this.device) {
      this.device.removeEventListener("inputreport", this.onInput);
      await this.device.close().catch(() => {});
    }
  }

  _input(data) {
    if (data.length < 5 || MAGIC.some((b, i) => data[i] !== b)) return;
    const w = this.waiters.findIndex((x) => x.cmd === data[4]);
    if (w >= 0) this.waiters.splice(w, 1)[0].resolve(data);
  }

  _report(cmd, args = []) {
    const buf = new Uint8Array(LEN);
    buf.set(MAGIC, 0);
    buf[4] = cmd;
    buf.set(args.slice(0, LEN - 5), 5);
    return buf;
  }

  // Writes are serialised; WebHID doesn't like overlapping sendReport calls.
  _locked(fn) {
    const run = this.queue.then(fn, fn);
    this.queue = run.catch(() => {});
    return run;
  }

  async _write(buf) {
    if (!(buf[4] >= 0xf0 && buf[4] <= 0xf5)) {
      let end = buf.length;
      while (end > 5 && buf[end - 1] === 0) end--;
      this.log(Array.from(buf.slice(0, end), (b) => b.toString(16).padStart(2, "0")).join(" "));
    }
    if (this.simulated) return;
    await this.device.sendReport(0, buf);
  }

  send(cmd, args = [], { reply = false, timeout = 500 } = {}) {
    return this._locked(async () => {
      const buf = this._report(cmd, args);
      if (!reply) return this._write(buf);
      const waiting = new Promise((resolve) => {
        const waiter = { cmd, resolve };
        this.waiters.push(waiter);
        setTimeout(() => {
          const i = this.waiters.indexOf(waiter);
          if (i >= 0) { this.waiters.splice(i, 1); resolve(null); }
        }, 100 + timeout);
      });
      await this._write(buf);
      if (this.simulated) return Uint8Array.from([...MAGIC, CMD.STATUS, 87, 2]);
      return waiting;
    });
  }

  _ledBuffer(colors) {
    const buf = new Uint8Array(LED_SLOTS * 3);
    for (const [led, rgb] of Object.entries(colors)) {
      const i = Number(led);
      if (i >= 0 && i < LED_SLOTS) buf.set(rgb, i * 3);
    }
    return buf;
  }

  async _chunks(base, data, count, gapMs) {
    for (let i = 0; i < count; i++) {
      await this.send(base + i, Array.from(data.slice(i * CHUNK, (i + 1) * CHUNK)));
      if (gapMs) await sleep(gapMs);
    }
  }

  // -- commands --------------------------------------------------------------
  async status() {
    const r = await this.send(CMD.STATUS, [], { reply: true });
    if (!r) return null;
    const power = r[6];
    return {
      battery: r[5] <= 100 ? r[5] : null, power,
      powerName: DATA.powerStates[power] ?? `unknown (${power})`,
      online: power !== 0, onCharger: power === 1 || power === 3,
    };
  }

  async setLight(mode, brightness = 5, speed = 4, direction = 0, color = DATA.rainbow) {
    await this.send(CMD.LIGHT, [mode - 1, brightness - 1, speed - 1, direction, color]);
    await sleep(10);
  }

  async setCustomColors(colors, brightness = 5) {
    await this.setLight(DATA.customMode, brightness);
    await this.send(CMD.CUSTOM_BEGIN);
    await sleep(10);
    await this._chunks(CMD.CUSTOM_BASE, this._ledBuffer(colors), 6, 3);
  }

  lightsOff() { return this.setCustomColors({}, 1); }

  async enterLiveMode(mode = DATA.musicMode) {
    await this.setLight(mode, 5, 3);
    await this.send(CMD.STREAM_BEGIN);
    await sleep(50);
  }

  sendFrame(colors) {
    const data = this._ledBuffer(colors);
    return this._locked(async () => {
      for (let i = 0; i < 6; i++)
        await this._write(this._report(CMD.FRAME_BASE + i,
          Array.from(data.slice(i * CHUNK, (i + 1) * CHUNK))));
    });
  }

  setSleep(option) { return this.send(CMD.SLEEP, [option]); }
  setResponse(gear) { return this.send(CMD.RESPONSE, [gear]); }
  setFnSwitch(on) { return this.send(CMD.FN_SWITCH, [on ? 1 : 0]); }

  async remap(layer, src, dst) {
    await this.send(CMD.REMAP, [layer + 1, src, dst]);
    await sleep(200);
  }

  async setMacro(layer, src, events, repeat = 1) {
    if (events.length > 60) throw new Error("at most 60 macro events");
    const body = [layer + 1, src, repeat & 0xff, events.length];
    for (const [code, release, delay] of events) body.push(code, encodeDelay(release, delay));
    const data = new Uint8Array(3 * CHUNK);
    data.set(body);
    await this._chunks(CMD.KEY_CHUNK0, data, 3, 20);
    await sleep(150);
  }

  async resetKeys() { await this.send(CMD.RESET_KEYS); await sleep(100); }
  async factoryReset() { await this.send(CMD.FACTORY_RESET); await sleep(100); }
}

// -- AK820 Pro family (0c45:8009, HID page 0xFF13), port of openajazz/ak820pro.py --
// Protocol, key indices and effect list from the MIT-licensed igordev96/AJAZZ-AK820-Pro-Driver,
// deddroid/ak820-rs and hcristosm/ak820-linux. Notices: licenses.txt.
const PRO = {
  VENDOR_ID: 0x0c45, PRODUCT_IDS: [0x8009, 0x800a], PACKET: 64,
  BEGIN: 0x18, COMMIT: 0x02, SAVE: 0xf0, LIGHT: 0x13, KEY_COLORS: 0x23, LIVE: 0x20,
  OK: 0x01, PAUSE: 35, ANNOUNCE_PAUSE: 120, REPLY_TIMEOUT: 3000, FRAME_MS: 50,
};

export const proPackets = {
  control(cmd, count = 0) {
    const p = new Uint8Array(PRO.PACKET);
    p.set([0x04, cmd]); p[8] = count;
    return p;
  },
  light(effect, { rgb = [0, 0, 0], rainbow = false, brightness = 0, speed = 0, direction = 0 } = {}) {
    const p = new Uint8Array(PRO.PACKET);
    p[0] = effect;
    p.set(rgb, 1);
    p.set([rainbow ? 1 : 0, brightness, speed, direction], 8);
    p.set([0xaa, 0x55], 14);
    return p;
  },
  // the record for one of the family's effects, with our palette colours
  effect(mode, brightness = 5, speed = 4, direction = 0, color = DATA.rainbow) {
    const m = DATA.pro.modes.find((x) => x.mode === mode && mode !== DATA.customMode);
    if (!m) throw new Error(`effect ${mode} doesn't exist on this keyboard`);
    const rgb = DATA.palette[color].rgb;
    return proPackets.light(mode - DATA.pro.base, {
      rgb: rgb ?? [255, 0, 0], rainbow: !rgb && !!(m.attr & DATA.attr.color), brightness, speed,
      direction: m.attr & DATA.attr.direction ? direction : 0,
    });
  },
  // [index, rgb] for every key of the board, black unless it has a colour
  byKeyIndex: (colors) => Object.entries(DATA.pro.indexByLed)
    .map(([led, index]) => [index, colors[led] ?? [0, 0, 0]]).sort((a, b) => a[0] - b[0]),
  colorTable(colors) {
    const p = new Uint8Array(576);
    for (const [index, rgb] of proPackets.byKeyIndex(colors)) p.set([index, ...rgb], index * 4);
    p.set([0xaa, 0x55], 574);
    return p;
  },
  live(colors) {
    const p = new Uint8Array(512);
    proPackets.byKeyIndex(colors).forEach(([index, rgb], i) => p.set([index, ...rgb], i * 4));
    return p;
  },
};

// Not a subclass of Keyboard: an inherited method would send the wrong board's packets.
export class Ak820Pro {
  constructor(device, { log = () => {}, simulated = false } = {}) {
    this.device = device;
    this.board = BOARDS.pro;
    this.simulated = simulated;
    this.log = log;
    this.queue = Promise.resolve();
    this.nextFrame = 0;
    this.pendingFrame = null;
  }

  static filters() {
    return PRO.PRODUCT_IDS.map((productId) => ({ vendorId: PRO.VENDOR_ID, productId, usagePage: 0xff13, usage: 0x01 }));
  }

  // The same ids also ship with firmware that has no 0xFF13 page and another protocol.
  static isControl(device) {
    return device.vendorId === PRO.VENDOR_ID && PRO.PRODUCT_IDS.includes(device.productId)
      && device.collections.some((c) => c.usagePage === 0xff13 && c.usage === 0x01);
  }

  get name() { return this.simulated ? "simulated keyboard" : `${this.board.name}, USB`; }

  async close() { await this.device?.close().catch(() => {}); }

  // One session at a time: the firmware has a single reply slot.
  _locked(fn) {
    const run = this.queue.then(fn, fn);
    this.queue = run.catch(() => {});
    return run;
  }

  _pause(ms) { return this.simulated || ms <= 0 ? null : sleep(ms); }

  async _send(packet, log = true) {
    if (log) {
      let end = packet.length;
      while (end > 2 && packet[end - 1] === 0) end--;
      this.log(Array.from(packet.slice(0, end), (b) => b.toString(16).padStart(2, "0")).join(" "));
    }
    if (!this.simulated) await this.device.sendFeatureReport(0, packet);
  }

  // Until the firmware has handled a command, a read returns our own packet with status 0.
  async _command(cmd, count = 0) {
    await this._pause(PRO.PAUSE);
    await this._send(proPackets.control(cmd, count));
    if (this.simulated) return PRO.OK;
    const deadline = Date.now() + PRO.REPLY_TIMEOUT;
    while (Date.now() < deadline) {
      await sleep(PRO.PAUSE);
      const view = await this.device.receiveFeatureReport(0).catch(() => null);
      if (!view) continue;  // a failed read; the next one may work
      let r = new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
      if (r[0] === 0 && r[1] === 0x04) r = r.subarray(1);  // report id included
      if (r[1] === cmd && r[3]) return r[3];
    }
    return null;
  }

  async _expectOk(cmd, count) {
    const status = await this._command(cmd, count);
    if (status === PRO.OK) return;
    await this._send(proPackets.control(PRO.SAVE));  // closes the session, nothing was committed
    throw new Error(status === null ? "the keyboard didn't answer"
      : `the keyboard refused the change (command ${cmd.toString(16)}, status ${status.toString(16)})`);
  }

  async _session(cmd, data) {
    await this._expectOk(PRO.BEGIN);
    await this._expectOk(cmd, data.length / PRO.PACKET);
    await this._pause(PRO.ANNOUNCE_PAUSE);
    for (let i = 0; i < data.length; i += PRO.PACKET) {
      await this._pause(PRO.PAUSE);
      await this._send(data.slice(i, i + PRO.PACKET));
    }
    await this._expectOk(PRO.COMMIT);
    await this._command(PRO.SAVE);
  }

  // The battery isn't reported over the cable.
  async status() {
    return { battery: null, power: 4, powerName: DATA.powerStates[4], online: true, onCharger: false };
  }

  async setLight(...light) {
    const record = proPackets.effect(...light);
    return this._locked(() => this._session(PRO.LIGHT, record));
  }

  setCustomColors(colors, brightness = 5) {
    const table = proPackets.colorTable(colors);
    return this._locked(async () => {
      await this._session(PRO.LIGHT, proPackets.light(DATA.pro.customEffect, { brightness }));
      await this._session(PRO.KEY_COLORS, table);
    });
  }

  lightsOff() { return this._locked(() => this._session(PRO.LIGHT, proPackets.light(0))); }

  // Frames show right away, and the saved effect returns when they stop.
  async enterLiveMode() {}

  // Only the newest frame matters, so a frame that is still waiting is replaced.
  sendFrame(colors) {
    const waiting = this.pendingFrame !== null;
    this.pendingFrame = proPackets.live(colors);
    if (waiting) return this.frameDone;
    this.frameDone = this._locked(async () => {
      await this._pause(this.nextFrame - Date.now());
      this.nextFrame = Date.now() + PRO.FRAME_MS;
      const data = this.pendingFrame;
      this.pendingFrame = null;
      await this._pause(5);
      await this._send(proPackets.control(PRO.LIVE, data.length / PRO.PACKET), false);
      for (let i = 0; i < data.length; i += PRO.PACKET) {
        await this._pause(2);
        await this._send(data.slice(i, i + PRO.PACKET), false);
      }
      await this._pause(5);
      await this._send(proPackets.control(PRO.COMMIT), false);
      await this._pause(5);
      // nobody needs the reply, but reading it keeps the interface in step
      if (!this.simulated) await this.device.receiveFeatureReport(0).catch(() => {});
    });
    return this.frameDone;
  }

  async _unsupported() { throw new Error(`only lighting is supported on the ${this.board.name} so far`); }
  setSleep() { return this._unsupported(); }
  setResponse() { return this._unsupported(); }
  setFnSwitch() { return this._unsupported(); }
  remap() { return this._unsupported(); }
  setMacro() { return this._unsupported(); }
  resetKeys() { return this._unsupported(); }
  factoryReset() { return this._unsupported(); }
}

// -- keyboards of AJAZZ's web driver (0c45:xxxx), port of openajazz/webboard.py -----------
// Our own implementation. The protocol was read from AJAZZ's web driver for interoperability and
// checked against the MIT-licensed hcristosm/ak820-linux and chudoyoodo/ajazz-ak820-max-he.
// The same reports also carry firmware updates, calibration and resets, so only the commands in
// ALLOWED can be sent, and nothing is written before the keyboard has identified itself.
const WEB = {
  VENDOR_ID: 0x0c45, PAGES: [0xff68, 0xff80, 0xff60, 0xff00, 0xff01, 0xff1b], HEADER: 8,
  GET_INFO: 0x10, SET_EFFECT: 0x23, SET_KEY_COLORS: 0x24, TRIES: 3, TIMEOUT: 500, SLOW_TIMEOUT: 2000,
};
const ALLOWED = new Set([WEB.GET_INFO, 0x13, WEB.SET_EFFECT, WEB.SET_KEY_COLORS]);
const reportBytes = (reports) => Math.max(0, ...(reports ?? []).map((r) =>
  r.items.reduce((n, i) => n + i.reportSize * i.reportCount, 0) / 8));

export const webPackets = {
  // AA cmd length offset(2) 0 last 0, then the data, in reports of `size` bytes
  split(cmd, data, size) {
    if (!ALLOWED.has(cmd)) throw new Error(`command ${cmd.toString(16)} isn't allowed`);
    const step = size - WEB.HEADER, out = [];
    for (let at = 0; at < data.length; at += step) {
      const part = data.slice(at, at + step), p = new Uint8Array(size);
      p.set([0xaa, cmd, part.length, at & 0xff, at >> 8, 0, at + step >= data.length ? 1 : 0, 0]);
      p.set(part, WEB.HEADER);
      out.push(p);
    }
    return out;
  },
  effectData(record) {
    const d = record.slice(0, 16);
    d[4] = 0xff;  // AJAZZ's driver always sends this
    if (d[0] === DATA.webBoards.scrolling) d[11] = d[11] ? 2 : 3;  // up / down
    return d;
  },
  // openajazz LED numbers -> the whole table; keys without a colour are off
  colorTable(colors) {
    const d = new Uint8Array(512);
    for (let slot = 0; slot < 128; slot++) d[slot * 4] = slot;
    for (const [led, slot] of Object.entries(DATA.webBoards.slotByLed)) d.set(colors[led] ?? [0, 0, 0], slot * 4 + 1);
    for (const [iso, near] of Object.entries(DATA.webBoards.isoSlots)) d.set(d.slice(near * 4 + 1, near * 4 + 4), iso * 4 + 1);
    return d;
  },
};

export class WebBoard {
  constructor(device, { log = () => {}, simulated = false, product = "AK820MAX", size = 64 } = {}) {
    const b = DATA.webBoards.boards[product];
    this.device = device;
    this.board = { ...b, modes: DATA.pro.modes.filter((m) => m.mode !== DATA.customMode || b.can.includes("per-key")) };
    this.size = size;
    this.simulated = simulated;
    this.log = log;
    this.timeout = WEB.TIMEOUT;
    this.queue = Promise.resolve();
    this.waiter = null;
    this.onInput = (e) => {
      const r = new Uint8Array(e.data.buffer, e.data.byteOffset, e.data.byteLength);
      if (r[0] === 0x55 && r[1] === this.waiter?.cmd) this.waiter.resolve(r);
    };
    device?.addEventListener("inputreport", this.onInput);
  }

  static product(device) {
    const names = device.vendorId === WEB.VENDOR_ID ? DATA.webBoards.products[device.productId] ?? [] : [];
    // Chrome on Linux puts the manufacturer in front: "SONiX AK820MAX"
    const words = ` ${(device.productName ?? "").trim().toLowerCase()}`;
    return [...names].sort((a, b) => b.length - a.length).find((n) => words.endsWith(` ${n.toLowerCase()}`));
  }

  // The one interface that takes commands, as { device, product, size }. FF68 is the page seen on
  // tested keyboards; with any other there must be no doubt which one it is.
  static find(devices) {
    const found = [];
    for (const device of devices) {
      const product = WebBoard.product(device);
      if (!product || devices.some((d) => d.productId === device.productId && has(d, 0xff13, 0x01))) continue;
      for (const c of device.collections) {
        const size = reportBytes(c.outputReports);
        if (WEB.PAGES.includes(c.usagePage) && [32, 64].includes(size) && reportBytes(c.inputReports) === size)
          found.push({ device, product, size, page: c.usagePage });
      }
    }
    const sure = found.filter((f) => f.page === 0xff68), best = sure.length ? sure : found;
    return best.length === 1 ? best[0] : null;
  }

  get name() { return this.simulated ? "simulated keyboard" : `${this.board.name}, USB`; }

  async close() {
    this.device?.removeEventListener("inputreport", this.onInput);
    await this.device?.close().catch(() => {});
  }

  _locked(fn) {
    const run = this.queue.then(fn, fn);
    this.queue = run.catch(() => {});
    return run;
  }

  // Send one report until the keyboard answers it. Unrelated reports are skipped.
  async _exchange(packet, timeout) {
    try {
      for (let i = 0; i < WEB.TRIES; i++) {
        let id;
        const reply = new Promise((resolve) => { this.waiter = { cmd: packet[1], resolve }; });
        await this.device.sendReport(0, packet);
        const r = await Promise.race([reply, new Promise((res) => { id = setTimeout(() => res(null), timeout); })]);
        clearTimeout(id);
        if (r) return r;
      }
    } finally { this.waiter = null; }
    throw new Error("the keyboard didn't answer. Close other programs or tabs that use it, then unplug it and plug it back in");
  }

  async _command(cmd, data, timeout = this.timeout) {
    const out = [];
    for (const p of webPackets.split(cmd, data, this.size)) {
      let end = p.length;
      while (end > 2 && p[end - 1] === 0) end--;
      this.log(Array.from(p.slice(0, end), (b) => b.toString(16).padStart(2, "0")).join(" "));
      if (!this.simulated) out.push(...(await this._exchange(p, timeout)).slice(WEB.HEADER, this.size));
    }
    return out.slice(0, data.length);
  }

  identify() {
    return this._locked(async () => {
      const info = await this._command(WEB.GET_INFO, new Uint8Array(48));
      const hex = (v) => v.toString(16).padStart(4, "0");
      const vid = info[4] | info[5] << 8, pid = info[6] | info[7] << 8;
      this.log(`keyboard says it is ${hex(vid)}:${hex(pid)}, firmware ${hex(info[8] | info[9] << 8)}`);
      if (vid !== this.device.vendorId || pid !== this.device.productId)
        throw new Error(`the keyboard identified itself as ${hex(vid)}:${hex(pid)}, so nothing was changed`);
      if (info[32] === 1) throw new Error("the keyboard reports damaged firmware, so nothing was changed");
      if (info[30] === 1) this.timeout = WEB.SLOW_TIMEOUT;
    });
  }

  async status() {
    return { battery: null, power: 4, powerName: DATA.powerStates[4], online: true, onCharger: false };
  }

  async setLight(...light) {
    const data = webPackets.effectData(proPackets.effect(...light));
    return this._locked(() => this._command(WEB.SET_EFFECT, data));
  }

  async setCustomColors(colors, brightness = 5) {
    if (!this.board.can.includes("per-key")) throw new Error(`per-key colours aren't supported on the ${this.board.name} yet`);
    const table = webPackets.colorTable(colors);
    return this._locked(async () => {
      await this._command(WEB.SET_EFFECT, webPackets.effectData(
        proPackets.light(DATA.pro.customEffect, { rgb: [255, 255, 255], brightness })));
      await this._command(WEB.SET_KEY_COLORS, table, WEB.SLOW_TIMEOUT);
    });
  }

  lightsOff() { return this._locked(() => this._command(WEB.SET_EFFECT, webPackets.effectData(proPackets.light(0)))); }

  async _unsupported() { throw new Error(`only lighting is supported on the ${this.board.name} so far`); }
  enterLiveMode() { return this._unsupported(); }
  sendFrame() { return this._unsupported(); }
  setSleep() { return this._unsupported(); }
  setResponse() { return this._unsupported(); }
  setFnSwitch() { return this._unsupported(); }
  remap() { return this._unsupported(); }
  setMacro() { return this._unsupported(); }
  resetKeys() { return this._unsupported(); }
  factoryReset() { return this._unsupported(); }
}

// What a bug report about an unsupported keyboard needs
export function describeDevices(devices) {
  const hex = (v) => v.toString(16).padStart(4, "0");
  return devices.map((d) => `${hex(d.vendorId)}:${hex(d.productId)} "${d.productName}" ` + (d.collections.map((c) =>
    `${hex(c.usagePage)}:${hex(c.usage)} in ${reportBytes(c.inputReports)} out ${reportBytes(c.outputReports)} `
    + `feature ${reportBytes(c.featureReports)}`).join(", ") || "no collections"));
}

// -- connecting: picks the driver that fits the keyboard ----------------------
const has = (device, usagePage, usage) =>
  device.collections.some((c) => c.usagePage === usagePage && c.usage === usage);

export async function openFirst(devices, opts) {
  const max = devices.find((d) => d.vendorId === VENDOR_ID && Keyboard.isControl(d));
  if (max) return Keyboard.open(max, opts);
  const pro = devices.find(Ak820Pro.isControl), web = pro ? null : WebBoard.find(devices);
  if (web) {
    if (!web.device.opened) await web.device.open();
    const kb = new WebBoard(web.device, { ...opts, product: web.product, size: web.size });
    try { await kb.identify(); } catch (e) { await kb.close(); throw e; }
    return kb;
  }
  if (!pro) return null;
  if (!pro.opened) await pro.open();
  return new Ak820Pro(pro, opts);
}
export async function requestKeyboard(opts) {
  // The whole 0c45 vendor id: a keyboard we don't know yet can then at least describe itself.
  const devices = await navigator.hid.requestDevice({ filters: [...Keyboard.filters(), { vendorId: WEB.VENDOR_ID }] });
  const kb = await openFirst(devices, opts);
  if (devices.length && !kb) {
    opts.log("Unsupported keyboard. Please copy these lines into an issue:");
    describeDevices(devices).forEach((l) => opts.log(l));
    throw new Error("This keyboard isn't supported yet. Copy the packet log in Settings into a GitHub issue to get it added.");
  }
  return kb;
}
export const reconnectKeyboard = async (opts) =>
  (hidSupported() ? openFirst(await navigator.hid.getDevices(), opts) : null);

// -- state (localStorage), same shape as ~/.config/openajazz/state.json -------
const STATE_KEY = "openajazz-state";
const OLD_STATE_KEY = "ak820ctl-state";  // name before 0.4

export function defaultState() {
  return {
    light: { mode: 7, brightness: 5, speed: 4, direction: 0, color: DATA.rainbow },
    lights_off: false, colors: {}, remaps: {}, macros: {},
    settings: { sleep: 1, response: 1, fn: false },
  };
}

export function loadState() {
  const st = defaultState();
  try {
    const saved = JSON.parse(localStorage.getItem(STATE_KEY) || localStorage.getItem(OLD_STATE_KEY) || "{}");
    for (const [k, v] of Object.entries(saved)) {
      if (st[k] && typeof st[k] === "object" && typeof v === "object") Object.assign(st[k], v);
      else if (k in st) st[k] = v;
    }
  } catch { /* corrupt or blocked storage: start fresh */ }
  return st;
}

export function saveState(st) {
  try { localStorage.setItem(STATE_KEY, JSON.stringify(st)); } catch { /* ignore */ }
}

// -- high-level operations (control.py) ------------------------------------
export const control = {
  async applyLight(kb, st, light) {
    await kb.setLight(light.mode, light.brightness, light.speed, light.direction, light.color);
    st.light = { ...light }; st.lights_off = false;
  },
  async uploadCustom(kb, st, colors, brightness) {
    brightness = brightness || st.light.brightness;
    await kb.setCustomColors(colors, brightness);
    st.colors = { ...colors };
    st.light = { ...st.light, mode: DATA.customMode, brightness };
    st.lights_off = false;
  },
  async lightsOff(kb, st) { await kb.lightsOff(); st.lights_off = true; },
  async lightsOn(kb, st) {
    const l = st.light;
    // host-driven, or saved with another keyboard model
    if (fitMode(kb.board, l.mode) !== l.mode) await kb.setLight(kb.board.staticMode, l.brightness, l.speed, 0, DATA.rainbow);
    else if (l.mode === DATA.customMode) await kb.setCustomColors(st.colors, l.brightness);
    else await kb.setLight(l.mode, l.brightness, l.speed, l.direction, l.color);
    st.lights_off = false;
  },
  async remap(kb, st, layer, src, dst) {
    await kb.remap(layer, src, dst);
    st.remaps[`${layer}:${src}`] = dst;
    delete st.macros[`${layer}:${src}`];
  },
  async setMacro(kb, st, layer, src, raw, repeat) {
    await kb.setMacro(layer, src, parseMacroEvents(raw), repeat);
    st.macros[`${layer}:${src}`] = { events: raw, repeat };
    delete st.remaps[`${layer}:${src}`];
  },
  async replayKeys(kb, st) {
    await kb.resetKeys();
    for (const [key, dst] of Object.entries(st.remaps)) {
      const [layer, src] = key.split(":").map(Number);
      await kb.remap(layer, src, dst);
    }
    for (const [key, m] of Object.entries(st.macros)) {
      const [layer, src] = key.split(":").map(Number);
      await kb.setMacro(layer, src, parseMacroEvents(m.events), m.repeat);
    }
  },
  async restoreKey(kb, st, layer, src) {
    if (!kb.board.can.includes("keys")) await kb.resetKeys();  // throws, before the saved remaps are touched
    delete st.remaps[`${layer}:${src}`];
    delete st.macros[`${layer}:${src}`];
    await control.replayKeys(kb, st);
  },
  async resetKeys(kb, st) { await kb.resetKeys(); st.remaps = {}; st.macros = {}; },
  async applySettings(kb, st, sleepOpt, response, fn) {
    await kb.setSleep(sleepOpt); await kb.setResponse(response); await kb.setFnSwitch(fn);
    st.settings = { sleep: sleepOpt, response, fn };
  },
  async factoryReset(kb, st) {
    await kb.factoryReset();
    Object.assign(st, defaultState());
  },
};

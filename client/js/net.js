// Сетевой слой: WebSocket + RPC с очередью и переподключением.
"use strict";

const Net = {
  ws: null,
  seq: 0,
  pending: new Map(),     // seq -> {resolve}
  onPush: null,           // fn(push)
  onOpen: null,
  onClose: null,
  connected: false,

  connect() {
    const proto = location.protocol === "https:" ? "wss://" : "ws://";
    this.ws = new WebSocket(proto + location.host + "/ws");
    this.ws.onopen = () => { this.connected = true; if (this.onOpen) this.onOpen(); };
    this.ws.onmessage = (e) => {
      let m;
      try { m = JSON.parse(e.data); } catch { return; }
      if (m.push) { if (this.onPush) this.onPush(m.push); return; }
      const p = this.pending.get(m.seq);
      if (p) { this.pending.delete(m.seq); p.resolve(m); }
    };
    this.ws.onclose = () => {
      this.connected = false;
      for (const p of this.pending.values()) p.resolve({ ok: false, error: "Связь потеряна" });
      this.pending.clear();
      if (this.onClose) this.onClose();
      setTimeout(() => this.connect(), 2000);
    };
    this.ws.onerror = () => this.ws.close();
  },

  rpc(cmd, params = {}) {
    return new Promise((resolve) => {
      if (!this.connected) return resolve({ ok: false, error: "Нет связи с сервером" });
      const seq = ++this.seq;
      this.pending.set(seq, { resolve });
      this.ws.send(JSON.stringify(Object.assign({ cmd, seq }, params)));
      setTimeout(() => {
        if (this.pending.has(seq)) { this.pending.delete(seq); resolve({ ok: false, error: "Таймаут" }); }
      }, 15000);
    });
  },
};

// Логика приложения: авторизация, состояние, ввод, чат, таймеры.
"use strict";

const App = {
  me: null,
  static: null,
  state: { castles: [], marches: [], incoming: [], sci_queue: [], unread: {} },
  castleIdx: 0,
  view: "castle",
  timeOffset: 0,          // server_now - client_now
  chatChannel: "world",
  pmName: null,
  chatUnread: false,
  medals: {
    attack:  { name: "За доблесть", imgs: ["smallicon/bonus_status/medalbronze.png", "smallicon/bonus_status/medalsiver.png", "smallicon/bonus_status/medalgold.png"] },
    defense: { name: "За оборону", imgs: ["smallicon/bonus_status/Crossbronze.png", "smallicon/bonus_status/Crosssilver.png", "smallicon/bonus_status/Crossgold.png"] },
    economy: { name: "За хозяйство", imgs: ["smallicon/bonus_status/torbabronze.png", "smallicon/bonus_status/torbasilver.png", "smallicon/bonus_status/torbagold.png"] },
    rating:  { name: "Владыка", imgs: ["smallicon/bonus_status/coronalbronze.png", "smallicon/bonus_status/coronalsilver.png", "smallicon/bonus_status/coronalgold.png"] },
  },

  now() { return Date.now() / 1000 + this.timeOffset; },
  currentCastle() { return this.state.castles[this.castleIdx]; },

  buildingLevel(castle, bid) {
    let max = 0;
    for (const b of castle.buildings) if (b.bid === bid && b.level > max) max = b.level;
    return max;
  },
  buildCost(bid, lvl) {
    const base = this.static.buildings[bid].cost, k = Math.pow(1.6, lvl - 1), out = {};
    for (const r of ["wood", "stone", "iron", "food"]) out[r] = Math.floor(base[r] * k);
    return out;
  },
  sciCost(sid, lvl) {
    const base = this.static.sciences[sid].cost, k = Math.pow(1.7, lvl - 1), out = {};
    for (const r of ["wood", "stone", "iron", "food"]) out[r] = Math.floor(base[r] * k);
    return out;
  },
  sciTime(sid, lvl) { return this.static.sciences[sid].time * Math.pow(1.5, lvl - 1) / 4; },
  canAfford(castle, cost) {
    return ["wood", "stone", "iron", "food"].every((r) => castle.res[r] >= (cost[r] || 0));
  },

  // ---------------- запуск ----------------
  async start() {
    UI.el("srv-addr").textContent = location.host;
    Render.init(UI.el("cv"));
    this.bindAuth();
    this.bindGame();
    Net.onPush = (p) => this.onPush(p);
    Net.onOpen = async () => {
      const token = localStorage.getItem("tw_token");
      if (token) {
        const r = await Net.rpc("token_login", { token });
        if (r.ok) return this.enterGame(r);
        localStorage.removeItem("tw_token");
      }
      UI.el("auth").classList.remove("hidden");
    };
    Net.onClose = () => UI.toast("Переподключение...", false);
    Net.connect();
  },

  bindAuth() {
    const racePick = UI.el("race-pick");
    let race = null;
    racePick.querySelectorAll(".race").forEach((el) => {
      el.onclick = () => {
        racePick.querySelectorAll(".race").forEach((x) => x.classList.remove("on"));
        el.classList.add("on");
        race = el.dataset.race;
      };
    });
    UI.el("btn-login").onclick = async () => {
      const r = await Net.rpc("login", {
        name: UI.el("a-name").value, password: UI.el("a-pass").value });
      if (!r.ok) return (UI.el("auth-error").textContent = r.error);
      this.enterGame(r);
    };
    UI.el("btn-register").onclick = async () => {
      if (racePick.classList.contains("hidden")) {
        racePick.classList.remove("hidden");
        UI.el("auth-error").textContent = "Выберите расу и нажмите ещё раз";
        return;
      }
      const r = await Net.rpc("register", {
        name: UI.el("a-name").value, password: UI.el("a-pass").value, race });
      if (!r.ok) return (UI.el("auth-error").textContent = r.error);
      this.enterGame(r);
    };
  },

  async enterGame(r) {
    localStorage.setItem("tw_token", r.token);
    this.me = r.me;
    this.static = r.static;
    if (r.daily) this._daily = r.daily;
    UI.el("auth").classList.add("hidden");
    UI.el("game").classList.remove("hidden");
    Render.resize();
    // предзагрузка ключевых спрайтов
    const imgs = ["ground/grass.png", "ground/grass1.png", "ground/ground.png", "ground/water.png",
      "ground/wood.png", "ground/stone.png", "ground/mount.png", "ground/castle.png", "build/build.png"];
    for (const b of Object.values(this.static.buildings)) imgs.push(b.img);
    for (const u of Object.values(this.static.units)) { imgs.push(u.img); imgs.push(u.icon); }
    Assets.preload(imgs);
    await this.refresh();
    Render.center(this.static.castle_grid);
    const mine = this.currentCastle();
    if (mine) { Render.worldCam.x = mine.x; Render.worldCam.y = mine.y; }
    Render.fetchWorld();
    this.loadChat("world");
    requestAnimationFrame(() => this.frame());
    setInterval(() => this.everySecond(), 1000);
    setInterval(() => this.refresh(), 20000);
    if (this._daily) { this.showDaily(this._daily); this._daily = null; }
  },

  showDaily(d) {
    UI.open("Ежедневная награда", `<div class="card" style="text-align:center">
      <h3 style="justify-content:center"><img src="assets/${d.icon}" style="height:28px">
        День ${d.day} подряд!</h3>
      <div class="desc">Боги благоволят верным. Возвращайтесь каждый день —
        на 7-й день награда самая щедрая.</div>
      <div>+${UI.num(d.res / 4)} каждого ресурса в столицу</div>
      ${d.gold ? `<div class="gold">+${d.gold} золота</div>` : ""}
      <button class="btn" onclick="UI.close()">Забрать</button></div>`);
  },

  async refresh() {
    const r = await Net.rpc("state");
    if (!r.ok) return;
    this.me = r.me;
    this.state = r;
    this.timeOffset = r.now - Date.now() / 1000;
    if (this.castleIdx >= r.castles.length) this.castleIdx = 0;
    this.updateTopbar();
    this.updateCastleTabs();
    this.updateIncomingWarn();
    this.refreshDots();
  },

  refreshUnread() { this.refresh(); },

  updateTopbar() {
    const c = this.currentCastle();
    if (!c) return;
    for (const r of ["wood", "stone", "iron", "food"]) {
      const el = UI.el("r-" + r);
      el.textContent = UI.num(c.res[r]);
      el.className = c.res[r] >= c.cap * 0.95 ? "low" : "";
    }
    UI.el("r-pop").textContent = c.pop.used + "/" + c.pop.cap;
    UI.el("r-gold").textContent = this.me.gold;
  },

  updateCastleTabs() {
    const box = UI.el("castle-tabs");
    if (this.state.castles.length < 2) { box.innerHTML = ""; return; }
    box.innerHTML = this.state.castles.map((c, i) =>
      `<button class="${i === this.castleIdx ? "on" : ""}" data-i="${i}">${UI.esc(c.name)}</button>`).join("");
    box.querySelectorAll("button").forEach((b) => {
      b.onclick = () => { this.castleIdx = +b.dataset.i; this.updateTopbar(); };
    });
  },

  updateIncomingWarn() {
    const w = UI.el("incoming-warn");
    if (this.state.incoming.length) {
      const first = this.state.incoming[0];
      w.textContent = `⚠ Вражеские войска! Прибытие через ${UI.fmtTime(first.arrive_at - this.now())}`;
      w.classList.remove("hidden");
    } else w.classList.add("hidden");
  },

  refreshDots() {
    const u = this.state.unread || {};
    UI.el("menu-dot").classList.toggle("hidden", !(u.mail || u.reports || u.gifts));
    UI.el("chat-dot").classList.toggle("hidden", !this.chatUnread);
  },

  // ---------------- кадры и секунды ----------------
  frame() {
    Render.draw(this.state);
    requestAnimationFrame(() => this.frame());
  },

  everySecond() {
    this.updateTopbar();
    this.updateIncomingWarn();
    // обновляем таймеры в открытых панелях
    document.querySelectorAll(".tq-timer").forEach((el) => {
      el.textContent = UI.fmtTime(+el.dataset.done - this.now());
    });
    // локально доначисляем ресурсы между refresh'ами
    const c = this.currentCastle();
    if (c) for (const r of ["wood", "stone", "iron", "food"])
      c.res[r] = Math.max(0, Math.min(c.cap, c.res[r] + c.prod[r] / 3600));
    // если что-то должно было достроиться — обновляем состояние
    const t = this.now();
    const due = (q) => q.done_at <= t && q.done_at > t - 3;
    if (this.state.castles.some((cs) => cs.build_queue.some(due) || cs.train_queue.some(due)) ||
        this.state.marches.some((mm) => mm.arrive_at <= t && mm.arrive_at > t - 3))
      this.refresh();
  },

  // ---------------- пуши ----------------
  onPush(p) {
    switch (p.t) {
      case "chat": {
        const mine = (this.chatChannel === p.channel) ||
          (p.channel && p.channel.startsWith("pm:") && this.chatChannel === "pm");
        if (mine && !UI.el("chat").classList.contains("hidden")) this.appendChat(p);
        else { this.chatUnread = true; this.refreshDots(); }
        if (p.channel && p.channel.startsWith("pm:")) UI.toast("💬 " + p.from + ": " + p.text);
        break;
      }
      case "battle": UI.toast(p.text, !p.win); this.refresh(); break;
      case "built": case "trained": case "science": case "march_home":
      case "settled": case "expedition":
        UI.toast(p.text); this.refresh(); break;
      case "mail": case "gift": case "ally_invite": case "market":
      case "trade_in": case "support": case "spy":
        UI.toast(p.text); this.refresh(); break;
      default: if (p.text) UI.toast(p.text);
    }
  },

  // ---------------- действия ----------------
  async build(layer, slot, bid) {
    const r = await Net.rpc("build", { castle: this.currentCastle().id, layer, slot, bid });
    if (!r.ok) return UI.toast(r.error);
    UI.close();
    this.refresh();
  },
  async demolish(layer, slot) {
    if (!confirm("Снести здание?")) return;
    const r = await Net.rpc("demolish", { castle: this.currentCastle().id, layer, slot });
    if (!r.ok) return UI.toast(r.error);
    UI.close();
    this.refresh();
  },
  async train(uid) {
    const n = +document.getElementById("tn-" + uid).value || 1;
    const r = await Net.rpc("train", { castle: this.currentCastle().id, unit: uid, count: n });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Тренировка началась");
    await this.refresh();
    UI.openArmy("train");
  },
  async disband(uid) {
    const n = prompt("Сколько распустить?", "1");
    if (!n) return;
    const r = await Net.rpc("disband", { castle: this.currentCastle().id, unit: uid, count: +n });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openArmy("army");
  },
  async skillUp(sid) {
    const r = await Net.rpc("skill", { skill: sid });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openGeneral();
  },
  async research(sid) {
    const r = await Net.rpc("research", { sid });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openSciences();
  },
  async setReligion(rid) {
    const r = await Net.rpc("religion", { religion: rid });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openReligion();
  },
  async toggleArtifact(id, active) {
    const r = await Net.rpc("artifact", { id, active });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openArtifacts();
  },
  async sendExpedition() {
    const n = +document.getElementById("exp-n").value || 1;
    const r = await Net.rpc("march", { kind: "expedition", castle: this.currentCastle().id,
      units: { archeolog: n } });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Экспедиция отправилась в путь");
    UI.close();
    this.refresh();
  },
  async settle(x, y) {
    const r = await Net.rpc("march", { kind: "settle", castle: this.currentCastle().id,
      units: { settler: 3 }, x, y });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Путешественники отправились основывать замок");
    UI.close();
    this.refresh();
  },
  async sendArmy(kind, x, y) {
    const units = {};
    for (const uid of Object.keys(this.currentCastle().army)) {
      const el = document.getElementById("sa-" + uid);
      if (el && +el.value > 0) units[uid] = +el.value;
    }
    const params = { kind, castle: this.currentCastle().id, units, x, y };
    const form = document.getElementById("sa-formation");
    if (form) params.formation = form.value;
    const gen = document.getElementById("sa-general");
    if (gen && gen.checked) params.general = true;
    if (kind === "trade") {
      params.cargo = {};
      for (const res of ["wood", "stone", "iron", "food"])
        params.cargo[res] = +document.getElementById("sa-" + res).value || 0;
      if (document.getElementById("sa-gift").checked) params.kind = "gift_res";
    }
    const r = await Net.rpc("march", params);
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Войска выступили в поход");
    UI.close();
    this.refresh();
  },
  async recall(id) {
    const r = await Net.rpc("recall", { id });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openArmy("march");
  },
  async sendCaravan() {
    const to = document.getElementById("tr-to").value.trim();
    const cargo = {};
    for (const res of ["wood", "stone", "iron", "food"])
      cargo[res] = +document.getElementById("tr-" + res).value || 0;
    const gift = document.getElementById("tr-gift").checked;
    // ищем замок игрока
    const p = await Net.rpc("profile", { name: to });
    if (!p.ok) return UI.toast(p.error);
    const target = p.profile.castles[0];
    const traders = {};
    const need = Math.ceil(Object.values(cargo).reduce((a, b) => a + b, 0) / 500);
    if (!(this.currentCastle().army.trader >= need))
      return UI.toast(`Нужно торговцев: ${need}`);
    traders.trader = need;
    const r = await Net.rpc("march", { kind: gift ? "gift_res" : "trade",
      castle: this.currentCastle().id, units: traders, cargo,
      x: target.x, y: target.y, message: document.getElementById("tr-msg").value });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Караван отправлен к " + to);
    UI.close();
    this.refresh();
  },
  async marketPost() {
    const r = await Net.rpc("market_post", { castle: this.currentCastle().id,
      give_res: document.getElementById("mk-give").value,
      give_amount: +document.getElementById("mk-ga").value,
      want_res: document.getElementById("mk-want").value,
      want_amount: +document.getElementById("mk-wa").value });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openMarket("offers");
  },
  async marketAccept(id) {
    const r = await Net.rpc("market_accept", { id, castle: this.currentCastle().id });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Сделка совершена");
    await this.refresh();
    UI.openMarket("offers");
  },
  async marketCancel(id) {
    const r = await Net.rpc("market_cancel", { id });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openMarket("offers");
  },
  async sendMail() {
    const r = await Net.rpc("mail_send", { to: document.getElementById("ml-to").value,
      subject: document.getElementById("ml-subj").value,
      body: document.getElementById("ml-body").value });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Письмо отправлено");
    UI.openMail("out");
  },
  async delMail(id) {
    await Net.rpc("mail_delete", { id });
    UI.openMail("in");
  },
  async allyCreate() {
    const r = await Net.rpc("ally_create", { name: document.getElementById("al-name").value,
      tag: document.getElementById("al-tag").value });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openAlliance();
  },
  async allyInvite() {
    const r = await Net.rpc("ally_invite", { name: document.getElementById("al-inv").value });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Приглашение отправлено");
  },
  async allyJoin(id) {
    const r = await Net.rpc("ally_join", { id });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openAlliance();
  },
  async allyLeave() {
    if (!confirm("Покинуть альянс?")) return;
    const r = await Net.rpc("ally_leave");
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.close();
  },
  async allyKick(user_id) {
    const r = await Net.rpc("ally_kick", { user_id });
    if (!r.ok) return UI.toast(r.error);
    UI.openAlliance();
  },
  async allyRank(user_id, rank) {
    const r = await Net.rpc("ally_rank", { user_id, rank });
    if (!r.ok) return UI.toast(r.error);
    UI.openAlliance();
  },
  async allyAbout() {
    await Net.rpc("ally_about", { about: document.getElementById("al-about").value });
    UI.toast("Сохранено");
  },
  async setMotto() {
    await Net.rpc("set_motto", { motto: document.getElementById("pf-motto").value });
    UI.toast("Девиз сохранён");
    this.refresh();
  },
  async giftGold(name) {
    const r = await Net.rpc("gift_gold", { to: name,
      amount: +document.getElementById("gg-amount").value,
      message: document.getElementById("gg-msg").value });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Подарок отправлен!");
    await this.refresh();
    UI.close();
  },
  async finishNow(kind, id) {
    const r = await Net.rpc("finish", { kind, id });
    if (!r.ok) return UI.toast(r.error);
    UI.toast(`⚡ Готово! Потрачено ${r.gold_spent} золота`);
    UI.close();
    this.refresh();
  },
  async setStance(stance) {
    const r = await Net.rpc("stance", { castle: this.currentCastle().id, stance });
    if (!r.ok) return UI.toast(r.error);
    await this.refresh();
    UI.openStance();
  },
  async claimQuest(qid) {
    const r = await Net.rpc("quest_claim", { qid });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("🏆 Награда получена!");
    await this.refresh();
    UI.openQuests();
  },
  async merchant() {
    const r = await Net.rpc("merchant", { castle: this.currentCastle().id,
      want: document.getElementById("np-want").value,
      give: document.getElementById("np-give").value,
      amount: +document.getElementById("np-amount").value });
    if (!r.ok) return UI.toast(r.error);
    UI.toast(`Обмен совершён. Лимит на сегодня: ${r.left}`);
    this.refresh();
  },
  async renameCastle() {
    const name = prompt("Новое имя замка:", this.currentCastle().name);
    if (!name) return;
    const r = await Net.rpc("rename_castle", { castle: this.currentCastle().id, name });
    if (!r.ok) return UI.toast(r.error);
    UI.toast("Замок переименован");
    UI.close();
    this.refresh();
  },
  async diplomacy(target, action) {
    if (!target) return UI.toast("Укажите ID альянса из рейтинга");
    const labels = { war: "Объявить войну?", nap: "Предложить пакт о ненападении?",
      peace: "Разорвать отношения (нейтралитет)?" };
    if (!confirm(labels[action])) return;
    const r = await Net.rpc("ally_diplomacy", { target, action });
    if (!r.ok) return UI.toast(r.error);
    UI.openAlliance();
  },
  logout() {
    localStorage.removeItem("tw_token");
    location.reload();
  },

  // ---------------- виды и ввод ----------------
  setView(v) {
    this.view = v;
    Render.view = v;
    Render.sel = null;
    document.querySelectorAll("#navbar [data-view]").forEach((b) =>
      b.classList.toggle("on", b.dataset.view === v));
    if (v === "castle") { Render.scale = 1; Render.center(this.static.castle_grid); }
    else if (v === "lands") { Render.scale = 1; Render.center(this.static.lands_grid); }
    else {
      Render.scale = 1;
      const mine = this.currentCastle();
      if (mine) { Render.worldCam.x = mine.x; Render.worldCam.y = mine.y; }
      Render.fetchWorld();
    }
  },

  bindGame() {
    document.querySelectorAll("#navbar [data-view]").forEach((b) => {
      b.onclick = () => { UI.close(); this.setView(b.dataset.view); };
    });
    UI.el("nav-army").onclick = () => UI.openArmy("army");
    UI.el("nav-menu").onclick = () => UI.openMenu();
    UI.el("panel-close").onclick = () => UI.close();
    UI.el("nav-chat").onclick = () => this.toggleChat();
    UI.el("chat-close").onclick = () => this.toggleChat();
    UI.el("chat-send").onclick = () => this.sendChat();
    UI.el("chat-text").onkeydown = (e) => { if (e.key === "Enter") this.sendChat(); };
    UI.el("pm-open").onclick = () => this.openPmWith(UI.el("pm-name").value.trim());
    UI.el("chat-smile").onclick = () => {
      const row = UI.el("smile-row");
      if (row.classList.contains("hidden")) {
        row.innerHTML = this.static.smiles.map((s) =>
          `<img src="assets/smallicon/smiles/${s}.png" data-s="${s}">`).join("");
        row.querySelectorAll("img").forEach((im) => {
          im.onclick = () => { UI.el("chat-text").value += " :" + im.dataset.s + ":"; };
        });
      }
      row.classList.toggle("hidden");
    };
    document.querySelectorAll("#chat-tabs [data-ch]").forEach((b) => {
      b.onclick = () => {
        document.querySelectorAll("#chat-tabs [data-ch]").forEach((x) => x.classList.remove("on"));
        b.classList.add("on");
        UI.el("pm-with").classList.toggle("hidden", b.dataset.ch !== "pm");
        this.chatChannel = b.dataset.ch;
        if (b.dataset.ch !== "pm" || this.pmName) this.loadChat(b.dataset.ch);
        else UI.el("chat-log").innerHTML = '<div class="msg sys">Введите имя игрока выше</div>';
      };
    });

    // канва: тап и перетаскивание
    const cv = UI.el("cv");
    let drag = null, moved = false;
    const down = (x, y) => { drag = { x, y, camx: Render.cam.x, camy: Render.cam.y,
      wx: Render.worldCam.x, wy: Render.worldCam.y }; moved = false; };
    const move = (x, y) => {
      if (!drag) return;
      const dx = x - drag.x, dy = y - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 8) moved = true;
      if (!moved) return;
      const k = Render.scaleFactor() / devicePixelRatio;
      if (this.view === "world") {
        // переводим экранный сдвиг в изо-координаты
        const gx = (dx / (TILE_W / 2) + dy / (TILE_H / 2)) / 2;
        const gy = (dy / (TILE_H / 2) - dx / (TILE_W / 2)) / 2;
        Render.worldCam.x = Math.max(0, Math.min(this.static.world_w - 1, drag.wx - gx * devicePixelRatio / (Render.scaleFactor() / 1)));
        Render.worldCam.y = Math.max(0, Math.min(this.static.world_h - 1, drag.wy - gy * devicePixelRatio / (Render.scaleFactor() / 1)));
      } else {
        Render.cam.x = drag.camx + dx * devicePixelRatio / Render.scaleFactor();
        Render.cam.y = drag.camy + dy * devicePixelRatio / Render.scaleFactor();
      }
    };
    const up = (x, y) => {
      if (!drag) return;
      const wasMoved = moved;
      drag = null;
      if (wasMoved) { if (this.view === "world") Render.fetchWorld(); return; }
      const g = Render.pick(x, y);
      this.tap(g.gx, g.gy);
    };
    cv.addEventListener("mousedown", (e) => down(e.clientX, e.clientY));
    cv.addEventListener("mousemove", (e) => move(e.clientX, e.clientY));
    cv.addEventListener("mouseup", (e) => up(e.clientX, e.clientY));
    cv.addEventListener("touchstart", (e) => { const t = e.touches[0]; down(t.clientX, t.clientY); }, { passive: true });
    cv.addEventListener("touchmove", (e) => { const t = e.touches[0]; move(t.clientX, t.clientY); e.preventDefault(); }, { passive: false });
    cv.addEventListener("touchend", (e) => { const t = e.changedTouches[0]; up(t.clientX, t.clientY); });
  },

  tap(gx, gy) {
    if (this.view === "world") {
      if (gx < 0 || gy < 0 || gx >= this.static.world_w || gy >= this.static.world_h) return;
      Render.sel = { gx, gy };
      UI.openWorldCell(gx, gy);
      return;
    }
    const grid = this.view === "castle" ? this.static.castle_grid : this.static.lands_grid;
    if (gx < 0 || gy < 0 || gx >= grid || gy >= grid) { Render.sel = null; return; }
    Render.sel = { gx, gy };
    UI.openSlot(this.view, gy * grid + gx);
  },

  // ---------------- чат ----------------
  toggleChat() {
    const c = UI.el("chat");
    c.classList.toggle("hidden");
    if (!c.classList.contains("hidden")) {
      this.chatUnread = false;
      this.refreshDots();
      this.loadChat(this.chatChannel === "pm" && !this.pmName ? "world" : this.chatChannel);
    }
  },
  openPmWith(name) {
    this.pmName = name;
    UI.close();
    const c = UI.el("chat");
    c.classList.remove("hidden");
    document.querySelectorAll("#chat-tabs [data-ch]").forEach((x) =>
      x.classList.toggle("on", x.dataset.ch === "pm"));
    UI.el("pm-with").classList.remove("hidden");
    UI.el("pm-name").value = name;
    this.chatChannel = "pm";
    this.loadChat("pm");
  },
  async loadChat(ch) {
    const channel = ch === "pm" ? (this.pmName ? "pm:" + this.pmName : null) : ch;
    if (!channel) return;
    const r = await Net.rpc("chat_history", { channel });
    const log = UI.el("chat-log");
    if (!r.ok) { log.innerHTML = `<div class="msg sys">${UI.esc(r.error)}</div>`; return; }
    log.innerHTML = r.messages.map((m) => this.chatMsgHtml(m.user_name, m.text, m.created)).join("");
    log.scrollTop = log.scrollHeight;
  },
  chatMsgHtml(from, text, created) {
    const d = new Date(created * 1000);
    const t = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    return `<div class="msg"><span class="time">${t}</span><b onclick="UI.openProfile('${UI.esc(from)}')">${UI.esc(from)}:</b> ${UI.smileText(text)}</div>`;
  },
  appendChat(p) {
    const log = UI.el("chat-log");
    log.insertAdjacentHTML("beforeend", this.chatMsgHtml(p.from, p.text, p.created));
    log.scrollTop = log.scrollHeight;
  },
  async sendChat() {
    const input = UI.el("chat-text");
    const text = input.value.trim();
    if (!text) return;
    let channel = this.chatChannel;
    if (channel === "pm") {
      if (!this.pmName) return UI.toast("Укажите имя игрока");
      channel = "pm:" + this.pmName;
    }
    const r = await Net.rpc("chat_send", { channel, text });
    if (!r.ok) return UI.toast(r.error);
    input.value = "";
    UI.el("smile-row").classList.add("hidden");
  },
};

App.start();

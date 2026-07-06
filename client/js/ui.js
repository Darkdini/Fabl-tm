// Панели интерфейса. Каждая open*() рисует содержимое в #panel.
"use strict";

const UI = {
  el(id) { return document.getElementById(id); },
  esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  },
  fmtTime(sec) {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
    return (h ? h + ":" : "") + String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
  },
  fmtDate(ts) {
    const d = new Date(ts * 1000);
    return d.toLocaleDateString("ru") + " " + d.toLocaleTimeString("ru").slice(0, 5);
  },
  num(n) { return Math.floor(n).toLocaleString("ru"); },

  toast(text, war) {
    const d = document.createElement("div");
    d.className = "toast" + (war ? " war" : "");
    d.textContent = text;
    this.el("event-toast").appendChild(d);
    setTimeout(() => d.remove(), 4200);
  },

  open(title, html) {
    this.el("panel-title").textContent = title;
    this.el("panel-body").innerHTML = html;
    this.el("panel").classList.remove("hidden");
  },
  close() { this.el("panel").classList.add("hidden"); },

  costHtml(cost, res) {
    const icons = { wood: "res/wood.png", stone: "res/stone.png", iron: "res/iron.png", food: "res/food.png" };
    let h = '<div class="cost">';
    for (const r of ["wood", "stone", "iron", "food"]) {
      if (!cost[r]) continue;
      const no = res && res[r] < cost[r];
      h += `<span class="${no ? "no" : ""}"><img src="assets/${icons[r]}">${this.num(cost[r])}</span>`;
    }
    return h + "</div>";
  },

  smileText(text) {
    // :smile: -> картинка
    return this.esc(text).replace(/:([a-zA-Z]+):/g, (m, name) =>
      App.static.smiles.includes(name)
        ? `<img class="smile" src="assets/smallicon/smiles/${name}.png">` : m);
  },

  // ================= СТРОЙКА =================
  openSlot(layer, slot) {
    const castle = App.currentCastle();
    const b = castle.buildings.find((x) => x.layer === layer && x.slot === slot && x.level > 0);
    const q = castle.build_queue.find((x) => x.layer === layer && x.slot === slot);
    if (q) {
      const info = App.static.buildings[q.bid];
      this.open(info.name, `<div class="card"><h3><img src="assets/${info.img}">${info.name} → ур.${q.to_level}</h3>
        <div class="desc">Строится. Осталось <b class="tq-timer" data-done="${q.done_at}">${this.fmtTime(q.done_at - App.now())}</b></div>
        ${this.finishBtn("build", q.id, q.done_at)}</div>`);
      return;
    }
    if (b) return this.openBuilding(layer, slot, b);
    return this.openBuildMenu(layer, slot);
  },

  finishBtn(kind, id, doneAt) {
    const cost = Math.max(1, Math.ceil(Math.max(0, doneAt - App.now()) / 600)) *
      App.static.gold_finish_per_10min;
    return `<button class="btn small" onclick="App.finishNow('${kind}', ${id})">
      ⚡ Завершить сейчас (<img src="assets/smallicon/coin_gold.png" style="height:12px"> ${cost})</button>`;
  },

  openBuildMenu(layer, slot) {
    const castle = App.currentCastle();
    let h = "";
    const list = Object.entries(App.static.buildings)
      .filter(([, i]) => i.layer === layer)
      .sort((a, b) => a[1].cost.wood + a[1].cost.stone - b[1].cost.wood - b[1].cost.stone);
    for (const [bid, info] of list) {
      const reqs = Object.entries(info.req || {});
      const unmet = reqs.filter(([rb, rl]) => App.buildingLevel(castle, rb) < rl);
      const cost = App.buildCost(bid, 1);
      const can = unmet.length === 0 && App.canAfford(castle, cost);
      h += `<div class="card">
        <h3><img src="assets/${info.img}">${info.name}</h3>
        <div class="desc">${info.desc}</div>
        ${this.costHtml(cost, castle.res)}
        ${unmet.length ? `<div class="red">Нужно: ${unmet.map(([rb, rl]) =>
          App.static.buildings[rb].name + " ур." + rl).join(", ")}</div>` : ""}
        <button class="btn small" ${can ? "" : "disabled"}
          onclick="App.build('${layer}',${slot},'${bid}')">Строить</button>
      </div>`;
    }
    this.open(layer === "castle" ? "Строительство в замке" : "Освоение земель", h);
  },

  openBuilding(layer, slot, b) {
    const castle = App.currentCastle();
    const info = App.static.buildings[b.bid];
    const cost = App.buildCost(b.bid, b.level + 1);
    const maxed = b.level >= info.max;
    let extra = "";
    if (info.prod) {
      const per = castle.prod[info.prod];
      extra = `<div class="green">Добыча всего: ${this.num(per)} /ч</div>`;
    }
    if (b.bid === "storage") extra = `<div class="green">Вместимость: ${this.num(castle.cap)}</div>`;
    let actions = "";
    if (b.bid === "barracks" || b.bid === "stables" || b.bid === "magacademy" ||
        b.bid === "workshop" || b.bid === "portal" || b.bid === "townhall" ||
        b.bid === "archcamp" || b.bid === "market" || b.bid === "sagehouse")
      actions += `<button class="btn small" onclick="UI.openArmy('train')">Тренировка</button> `;
    if (b.bid === "market") actions += `<button class="btn small" onclick="UI.openMarket()">Рынок</button> `;
    if (b.bid === "university") actions += `<button class="btn small" onclick="UI.openSciences()">Науки</button> `;
    if (b.bid === "embassy") actions += `<button class="btn small" onclick="UI.openAlliance()">Альянс</button> `;
    if (b.bid === "expedition") actions += `<button class="btn small" onclick="UI.openExpedition()">Экспедиция</button> `;
    if (b.bid === "arttower") actions += `<button class="btn small" onclick="UI.openArtifacts()">Артефакты</button> `;
    if (b.bid === "temple") actions += `<button class="btn small" onclick="UI.openReligion()">Религия</button> `;
    if (b.bid === "traveler") actions += `<button class="btn small" onclick="UI.toast('Выберите свободную клетку на карте мира и отправьте 3 путешественников')">Как основать замок?</button> `;
    if (b.bid === "townhall") actions += `<button class="btn small" onclick="App.renameCastle()">Переименовать замок (${App.static.gold_rename} зол.)</button> `;
    if (b.bid === "warhq" || b.bid === "fence") actions += `<button class="btn small" onclick="UI.openStance()">Стойка обороны</button> `;
    this.open(info.name + " ур." + b.level, `<div class="card">
      <h3><img src="assets/${info.img}">${info.name} — уровень ${b.level}</h3>
      <div class="desc">${info.desc}</div>${extra}
      ${maxed ? '<div class="gold">Максимальный уровень</div>' : `
        <div class="muted">Улучшить до ур.${b.level + 1}:</div>
        ${this.costHtml(cost, castle.res)}
        <button class="btn small" ${App.canAfford(castle, cost) ? "" : "disabled"}
          onclick="App.build('${layer}',${slot},'${b.bid}')">Улучшить</button>`}
      ${actions ? '<div class="row">' + actions + "</div>" : ""}
      ${b.bid !== "townhall" ? `<button class="btn small danger" onclick="App.demolish('${layer}',${slot})">Снести</button>` : ""}
    </div>`);
  },

  // ================= АРМИЯ =================
  openArmy(tab = "army") {
    const castle = App.currentCastle();
    let h = `<div class="tabs">
      <button class="${tab === "army" ? "on" : ""}" onclick="UI.openArmy('army')">Гарнизон</button>
      <button class="${tab === "train" ? "on" : ""}" onclick="UI.openArmy('train')">Тренировка</button>
      <button class="${tab === "march" ? "on" : ""}" onclick="UI.openArmy('march')">Походы</button>
      <button onclick="UI.openGeneral()">Генерал</button>
    </div>`;
    if (tab === "army") {
      const rows = Object.entries(castle.army);
      h += rows.length ? '<table class="tbl"><tr><th></th><th>Юнит</th><th>Кол-во</th><th>Атк/Защ</th><th></th></tr>' : '<div class="muted">Гарнизон пуст. Тренируйте войска в казарме.</div>';
      for (const [uid, n] of rows) {
        const u = App.static.units[uid];
        h += `<tr><td><img class="uicon" src="assets/${u.icon}"></td><td>${u.name}</td>
          <td>${n}</td><td class="muted">${u.attack}/${u.defense}</td>
          <td><button class="btn small danger" onclick="App.disband('${uid}')">−</button></td></tr>`;
      }
      if (rows.length) h += "</table>";
      if (castle.train_queue.length) {
        h += '<div class="card"><h3>Тренируются</h3>';
        for (const q of castle.train_queue)
          h += `<div class="row"><img class="uicon" src="assets/${App.static.units[q.unit].icon}">
            ${App.static.units[q.unit].name} x${q.count}
            <span class="muted tq-timer" data-done="${q.done_at}">${this.fmtTime(q.done_at - App.now())}</span>
            ${this.finishBtn("train", q.id, q.done_at)}</div>`;
        h += "</div>";
      }
      h += `<div class="card"><h3>Стойка обороны: ${App.static.stances[castle.stance].name}</h3>
        <div class="muted">${App.static.stances[castle.stance].desc}</div>
        <button class="btn small" onclick="UI.openStance()">Сменить</button></div>`;
    } else if (tab === "train") {
      const clsNames = { inf: "Пехота", pike: "Копейщики", cav: "Кавалерия", range: "Стрелки",
        mage: "Маги", siege: "Осадные", fly: "Летающие", civ: "Мирные" };
      for (const [uid, u] of Object.entries(App.static.units)) {
        const unmet = Object.entries(u.req || {}).filter(([rb, rl]) => App.buildingLevel(castle, rb) < rl);
        const anti = Object.entries(u.anti || {}).map(([c, v]) =>
          `+${Math.round(v * 100)}% против: ${clsNames[c]}`).join(", ");
        h += `<div class="card"><h3><img class="bigicon" src="assets/${u.img}">${u.name}
            <span class="muted" style="font-size:11px">${clsNames[u.cls] || ""}</span></h3>
          <div class="muted">Атака ${u.attack} · Защита ${u.defense} · Маг ${u.matk}/${u.mdef} ·
            Скорость ${u.speed} · Несёт ${u.carry} · Ест ${u.upkeep}/ч
            ${u.siege_power ? ` · 💥 Осада ${u.siege_power}` : ""}</div>
          ${anti ? `<div class="green" style="font-size:11px">${anti}</div>` : ""}
          ${this.costHtml(u.cost, castle.res)}
          ${unmet.length ? `<div class="red">Нужно: ${unmet.map(([rb, rl]) =>
            App.static.buildings[rb].name + " ур." + rl).join(", ")}</div>`
          : `<div class="row"><input type="number" id="tn-${uid}" min="1" max="500" value="1">
             <button class="btn small" onclick="App.train('${uid}')">Тренировать</button></div>`}
        </div>`;
      }
    } else {
      h += this.marchesHtml();
    }
    this.open("Армия — " + castle.name, h);
  },

  marchesHtml() {
    let h = "";
    const kinds = { attack: "⚔ Штурм", raid: "💰 Набег", spy: "👁 Разведка", support: "🛡 Подмога",
      trade: "🐎 Караван", return: "↩ Возврат", expedition: "🏺 Экспедиция", settle: "🏰 Поселение" };
    if (!App.state.marches.length && !App.state.incoming.length)
      return h + '<div class="muted">Все войска дома.</div>';
    for (const mm of App.state.marches) {
      const units = Object.entries(mm.units).map(([u, n]) => App.static.units[u].name + " x" + n).join(", ");
      h += `<div class="card"><h3>${kinds[mm.kind] || mm.kind} → (${mm.to_x}, ${mm.to_y})</h3>
        <div class="muted">${units}</div>
        <div>Прибытие через <b class="tq-timer" data-done="${mm.arrive_at}">${this.fmtTime(mm.arrive_at - App.now())}</b></div>
        ${mm.kind !== "return" ? `<button class="btn small" onclick="App.recall(${mm.id})">Отозвать</button>` : ""}
      </div>`;
    }
    for (const inc of App.state.incoming) {
      h += `<div class="card" style="border-color:#a04040"><h3 class="red">⚠ Вражеский ${inc.kind === "raid" ? "набег" : "штурм"}!</h3>
        ${inc.from ? `<div>Нападает: <b>${this.esc(inc.from)}</b></div>` : ""}
        <div>Прибудет через <b class="tq-timer" data-done="${inc.arrive_at}">${this.fmtTime(inc.arrive_at - App.now())}</b></div></div>`;
    }
    return h;
  },

  // ================= СТОЙКА ОБОРОНЫ =================
  openStance() {
    const castle = App.currentCastle();
    let h = `<div class="muted" style="margin-bottom:8px">Как гарнизон ${this.esc(castle.name)} встречает атаку:</div>`;
    for (const [sid, s] of Object.entries(App.static.stances)) {
      const cur = castle.stance === sid;
      h += `<div class="card" ${cur ? 'style="border-color:#a2802f"' : ""}>
        <h3>${s.name}${cur ? ' <span class="green">— выбрана</span>' : ""}</h3>
        <div class="desc">${s.desc}</div>
        ${cur ? "" : `<button class="btn small" onclick="App.setStance('${sid}')">Выбрать</button>`}
      </div>`;
    }
    this.open("Стойка обороны", h);
  },

  // ================= ГЕНЕРАЛ =================
  openGeneral() {
    const g = App.me.general;
    const next = App.static.xp_levels[g.level + 1];
    const cur = App.static.xp_levels[g.level] || 0;
    const pct = next ? Math.min(100, (g.xp - cur) / (next - cur) * 100) : 100;
    const wounded = g.wounded_until > App.now();
    let h = `<div class="card">
      <h3><img class="bigicon" src="assets/units/${App.me.race}/general.png">Генерал ${this.esc(App.me.name)}</h3>
      ${wounded ? `<div class="red">🩸 Ранен! Восстановится через
        <b class="tq-timer" data-done="${g.wounded_until}">${this.fmtTime(g.wounded_until - App.now())}</b>
        — бонусы не действуют, в поход не пойдёт.</div>` : ""}
      <div>Уровень <b class="gold">${g.level}</b> · Опыт ${this.num(g.xp)}${next ? " / " + this.num(next) : ""}</div>
      <div class="progress"><i style="width:${pct}%"></i></div>
      <div class="muted">Бонус армии: атака +${g.level * 2}%, защита +${g.level * 2}%</div>
      <div>Свободных очков навыков: <b class="gold">${g.points}</b></div></div>`;
    const icons = { assault: "smallicon/phiattack.png", shield: "smallicon/phidef.png",
      logistics: "smallicon/speed.png", plunder: "smallicon/carry.png" };
    for (const [sid, s] of Object.entries(App.static.skills)) {
      h += `<div class="card"><h3><img src="assets/${icons[sid]}">${s.name} — ${g.skills[sid]}</h3>
        <div class="muted">${s.effect}</div>
        ${g.points > 0 ? `<button class="btn small" onclick="App.skillUp('${sid}')">Прокачать</button>` : ""}
      </div>`;
    }
    h += `<div class="card"><h3>Статистика войн</h3>
      <div>Побед: <span class="green">${App.me.wins}</span> · Поражений: <span class="red">${App.me.losses}</span></div>
      <div>Награблено ресурсов: ${this.num(App.me.raided)}</div></div>`;
    this.open("Генерал", h);
  },

  // ================= НАУКИ =================
  openSciences() {
    let h = "";
    const q = App.state.sci_queue[0];
    if (q) h += `<div class="card"><h3>Идёт исследование</h3>
      <div>${App.static.sciences[q.sid].name} → ур.${q.to_level},
      осталось <b class="tq-timer" data-done="${q.done_at}">${this.fmtTime(q.done_at - App.now())}</b></div>
      ${q.id ? this.finishBtn("sci", q.id, q.done_at) : ""}</div>`;
    for (const [sid, s] of Object.entries(App.static.sciences)) {
      const lvl = App.me.sciences[sid] || 0;
      const cost = App.sciCost(sid, lvl + 1);
      h += `<div class="card"><h3><img src="assets/${s.img}">${s.name} — ур.${lvl}</h3>
        <div class="desc">${s.effect}</div>
        ${lvl >= s.max ? '<div class="gold">Максимум</div>' :
          this.costHtml(cost) + `<button class="btn small" ${q ? "disabled" : ""}
            onclick="App.research('${sid}')">Изучить (${this.fmtTime(App.sciTime(sid, lvl + 1))})</button>`}
      </div>`;
    }
    this.open("Университет — науки", h);
  },

  // ================= ЭКСПЕДИЦИИ / АРТЕФАКТЫ =================
  openExpedition() {
    const castle = App.currentCastle();
    const arch = castle.army.archeolog || 0;
    let h = `<div class="card"><h3><img src="assets/build/expedition.png">Экспедиция за артефактами</h3>
      <div class="desc">Отправьте археологов на поиски древних артефактов. Чем больше отряд — тем выше шанс находки.</div>
      <div>Археологов в замке: <b>${arch}</b></div>
      ${arch ? `<div class="row"><input type="number" id="exp-n" min="1" max="${arch}" value="${Math.min(3, arch)}">
        <button class="btn small" onclick="App.sendExpedition()">Отправить</button></div>`
        : '<div class="red">Тренируйте археологов (Лагерь археологов)</div>'}
    </div>`;
    this.open("Экспедиция", h);
  },

  openArtifacts() {
    let h = "";
    if (!App.me.artifacts.length)
      h = '<div class="muted">Артефактов пока нет — снаряжайте экспедиции.</div>';
    for (const a of App.me.artifacts) {
      const info = App.static.artifacts[a.aid];
      h += `<div class="card"><h3><img src="assets/${info.img}">${info.name}
        ${a.active ? '<span class="green">— активен</span>' : ""}</h3>
        <div class="desc">${info.effect}</div>
        <button class="btn small" onclick="App.toggleArtifact(${a.id}, ${a.active ? 0 : 1})">
          ${a.active ? "Деактивировать" : "Активировать"}</button>
      </div>`;
    }
    this.open("Башня артефактов", h);
  },

  openReligion() {
    let h = "";
    for (const [rid, r] of Object.entries(App.static.religions)) {
      const cur = App.me.religion === rid;
      h += `<div class="card"><h3>${r.name}${cur ? ' <span class="green">— принята</span>' : ""}</h3>
        <div class="desc">${r.effect}</div>
        ${cur ? "" : `<button class="btn small" onclick="App.setReligion('${rid}')">Принять веру</button>`}
      </div>`;
    }
    this.open("Храм — религия", h);
  },

  // ================= РЫНОК =================
  async openMarket(tab = "offers") {
    const castle = App.currentCastle();
    let h = `<div class="tabs">
      <button class="${tab === "offers" ? "on" : ""}" onclick="UI.openMarket('offers')">Лоты</button>
      <button class="${tab === "post" ? "on" : ""}" onclick="UI.openMarket('post')">Выставить</button>
      <button class="${tab === "send" ? "on" : ""}" onclick="UI.openMarket('send')">Караван</button>
      <button class="${tab === "npc" ? "on" : ""}" onclick="UI.openMarket('npc')">Купец</button>
    </div>`;
    if (tab === "npc") {
      const opts = '<option value="wood">Дерево</option><option value="stone">Камень</option>' +
                   '<option value="iron">Железо</option><option value="food">Еда</option>';
      h += `<div class="card"><h3><img src="assets/units/${App.me.race}/torg.png" class="bigicon">Заезжий купец</h3>
        <div class="desc">Меняет ресурсы мгновенно по курсу ${App.static.merchant_rate}:1.
          Дневной лимит растёт с уровнем Рынка.</div>
        <div class="row">Хочу получить: <select id="np-want">${opts}</select>
          <input type="number" id="np-amount" value="100" min="1"></div>
        <div class="row">Плачу ресурсом: <select id="np-give">${opts.replace('value="stone"', 'value="stone" selected')}</select></div>
        <button class="btn small" onclick="App.merchant()">Обменять</button></div>`;
      this.open("Рынок", h);
      return;
    }
    if (tab === "offers") {
      const r = await Net.rpc("market_list");
      const names = { wood: "Дерево", stone: "Камень", iron: "Железо", food: "Еда" };
      if (!r.offers || !r.offers.length) h += '<div class="muted">Лотов нет.</div>';
      else {
        h += '<table class="tbl"><tr><th>Продавец</th><th>Отдаёт</th><th>Хочет</th><th></th></tr>';
        for (const o of r.offers) {
          const mine = o.owner_name === App.me.name;
          h += `<tr><td>${this.esc(o.owner_name)}</td>
            <td class="green">${this.num(o.give_amount)} ${names[o.give_res]}</td>
            <td class="red">${this.num(o.want_amount)} ${names[o.want_res]}</td>
            <td>${mine ? `<button class="btn small danger" onclick="App.marketCancel(${o.id})">Снять</button>`
                       : `<button class="btn small" onclick="App.marketAccept(${o.id})">Купить</button>`}</td></tr>`;
        }
        h += "</table>";
      }
    } else if (tab === "post") {
      const opts = '<option value="wood">Дерево</option><option value="stone">Камень</option>' +
                   '<option value="iron">Железо</option><option value="food">Еда</option>';
      h += `<div class="card"><h3>Новый лот</h3>
        <div class="row">Отдаю: <select id="mk-give">${opts}</select><input type="number" id="mk-ga" value="100" min="1"></div>
        <div class="row">Хочу: <select id="mk-want">${opts.replace('value="stone"', 'value="stone" selected')}</select><input type="number" id="mk-wa" value="100" min="1"></div>
        <div class="muted">Комиссия рынка 5%. Курс не хуже 1:4.</div>
        <button class="btn small" onclick="App.marketPost()">Выставить</button></div>`;
    } else {
      const traders = castle.army.trader || 0;
      h += `<div class="card"><h3>Отправить караван игроку</h3>
        <div class="muted">Торговцев в замке: ${traders} (каждый несёт 500)</div>
        <div class="row"><input id="tr-to" placeholder="Имя игрока"></div>
        <div class="row"><input type="number" id="tr-wood" placeholder="Дерево" min="0" value="0">
          <input type="number" id="tr-stone" placeholder="Камень" min="0" value="0"></div>
        <div class="row"><input type="number" id="tr-iron" placeholder="Железо" min="0" value="0">
          <input type="number" id="tr-food" placeholder="Еда" min="0" value="0"></div>
        <div class="row"><label><input type="checkbox" id="tr-gift"> Это подарок 🎁</label></div>
        <div class="row"><input id="tr-msg" placeholder="Сообщение (для подарка)"></div>
        <button class="btn small" onclick="App.sendCaravan()">Отправить</button></div>`;
    }
    this.open("Рынок", h);
  },

  // ================= МИР: клетка =================
  async openWorldCell(gx, gy) {
    const key = gx + ":" + gy;
    const castle = Render.worldData.castles.get(key);
    const cell = Render.worldData.cells.get(key);
    const my = App.currentCastle();
    if (castle) {
      if (castle.owner_id === App.me.id) {
        const idx = App.state.castles.findIndex((c) => c.id === castle.id);
        if (idx >= 0) { App.castleIdx = idx; App.setView("castle"); this.close(); }
        return;
      }
      const r = await Net.rpc("profile", { id: castle.owner_id });
      const p = r.profile || {};
      let h = `<div class="card"><h3><img src="assets/ground/castle.png">${this.esc(castle.name)} (${gx}, ${gy})</h3>
        <div>Владелец: <b>${this.esc(castle.owner)}</b> ${castle.ally ? "[" + this.esc(castle.ally) + "]" : ""}</div>
        <div class="muted">Раса: ${App.static.races[castle.race].name} · Очки: ${this.num(p.points || 0)}</div>
        ${castle.protected ? '<div class="gold">🛡 Под защитой новичка</div>' : ""}
        <div class="row">
          <button class="btn small" onclick="UI.openProfile('${this.esc(castle.owner)}')">Профиль</button>
          <button class="btn small" onclick="UI.openSendArmy('raid', ${gx}, ${gy})">💰 Набег</button>
          <button class="btn small" onclick="UI.openSendArmy('attack', ${gx}, ${gy})">⚔ Штурм</button>
        </div><div class="row">
          <button class="btn small" onclick="UI.openSendArmy('spy', ${gx}, ${gy})">👁 Разведка</button>
          <button class="btn small" onclick="UI.openSendArmy('support', ${gx}, ${gy})">🛡 Подмога</button>
          <button class="btn small" onclick="UI.openSendArmy('trade', ${gx}, ${gy})">🐎 Караван</button>
        </div></div>`;
      this.open("Замок игрока", h);
    } else if (cell && cell.t === "grass") {
      const settlers = my ? (my.army.settler || 0) : 0;
      this.open(`Клетка (${gx}, ${gy})`, `<div class="card"><h3>Свободные земли</h3>
        <div class="desc">Здесь можно основать новый замок. Требуется 3 путешественника (Дом путешественника).</div>
        <div>Путешественников: <b>${settlers}</b></div>
        <button class="btn small" ${settlers >= 3 ? "" : "disabled"}
          onclick="App.settle(${gx}, ${gy})">Основать замок</button></div>`);
    } else if (cell && cell.npc) {
      this.open(`Руины (${gx}, ${gy})`, `<div class="card">
        <h3><img src="assets/smallicon/surprize.png">Древние руины</h3>
        <div class="desc">Развалины стерегут нейтральные стражи. Разбейте их — заберёте сокровища,
          а если повезёт — древний артефакт. Разграбленные руины восстанавливаются со временем.</div>
        <div class="muted">Сила стражи неизвестна — прикиньте по расстоянию от центра мира
          или отправьте пробный отряд.</div>
        <div class="row">
          <button class="btn small" onclick="UI.openSendArmy('raid', ${gx}, ${gy})">💰 Разграбить</button>
          <button class="btn small" onclick="UI.openSendArmy('attack', ${gx}, ${gy})">⚔ Штурмовать</button>
        </div></div>`);
    } else if (cell) {
      const names = { water: "Озеро", wood: "Лес", stone: "Скалы", mount: "Горы" };
      this.open(`Клетка (${gx}, ${gy})`, `<div class="card"><h3>${names[cell.t] || "Земли"}</h3>
        <div class="desc">Непригодно для поселения.</div></div>`);
    }
  },

  openSendArmy(kind, gx, gy) {
    const castle = App.currentCastle();
    const rows = Object.entries(castle.army);
    const titles = { raid: "Набег (грабёж ресурсов)", attack: "Штурм (бой + разрушение)",
      spy: "Разведка", support: "Подмога (оставить войска)", trade: "Караван с ресурсами" };
    let h = `<div class="card"><h3>${titles[kind]} → (${gx}, ${gy})</h3>`;
    if (!rows.length) h += '<div class="red">В замке нет войск.</div>';
    for (const [uid, n] of rows) {
      const u = App.static.units[uid];
      h += `<div class="row"><img class="uicon" src="assets/${u.icon}"> ${u.name} (${n})
        <input type="number" id="sa-${uid}" min="0" max="${n}" value="0"
          oninput="UI.updateMarchEstimate(${castle.x}, ${castle.y}, ${gx}, ${gy})"></div>`;
    }
    if (kind === "attack" || kind === "raid") {
      h += `<div class="row"><b>Тактика:</b><select id="sa-formation"
          onchange="UI.el('sa-form-desc').textContent = App.static.formations[this.value].desc">`;
      for (const [fid, f] of Object.entries(App.static.formations))
        h += `<option value="${fid}">${f.name}</option>`;
      h += `</select></div><div class="muted" id="sa-form-desc">${App.static.formations.balance.desc}</div>`;
      const wounded = App.me.general.wounded_until > App.now();
      h += `<div class="row"><label><input type="checkbox" id="sa-general" ${wounded ? "disabled" : ""}>
        ⚜ Генерал ведёт войска ${wounded ? '<span class="red">(ранен)</span>'
          : '<span class="muted">(+бонус штурма, +50% опыта, риск ранения)</span>'}</label></div>`;
    }
    if (kind === "trade") {
      h += `<div class="row"><input type="number" id="sa-wood" placeholder="Дерево" min="0" value="0">
        <input type="number" id="sa-stone" placeholder="Камень" min="0" value="0"></div>
        <div class="row"><input type="number" id="sa-iron" placeholder="Железо" min="0" value="0">
        <input type="number" id="sa-food" placeholder="Еда" min="0" value="0"></div>
        <div class="row"><label><input type="checkbox" id="sa-gift"> Подарок 🎁</label></div>`;
    }
    h += `<div class="muted" id="sa-estimate"></div>
      <button class="btn" onclick="App.sendArmy('${kind}', ${gx}, ${gy})">Отправить</button></div>`;
    this.open("Отправка войск", h);
    this.updateMarchEstimate(castle.x, castle.y, gx, gy);
  },

  updateMarchEstimate(x1, y1, x2, y2) {
    // повторяет серверную формулу пути: клеток * 90с * 10 / скорость / ускорение
    const castle = App.currentCastle();
    let slowest = Infinity, carry = 0, total = 0;
    for (const uid of Object.keys(castle.army)) {
      const el = document.getElementById("sa-" + uid);
      const n = el ? +el.value : 0;
      if (n > 0) {
        const u = App.static.units[uid];
        slowest = Math.min(slowest, u.speed);
        carry += u.carry * n;
        total += n;
      }
    }
    const est = this.el("sa-estimate");
    if (!est) return;
    if (!total) { est.textContent = "Выберите войска"; return; }
    const dist = Math.hypot(x2 - x1, y2 - y1);
    const sec = Math.max(5, dist * 90 * 10 / slowest / 4);
    est.innerHTML = `Отряд: ${total} · В пути: <b>${this.fmtTime(sec)}</b> · Унесёт добычи: <b>${this.num(carry)}</b>`;
  },

  // ================= ЗАДАНИЯ =================
  async openQuests() {
    const r = await Net.rpc("quests");
    if (!r.ok) return this.toast(r.error);
    const claimable = r.quests.filter((q) => q.done && !q.claimed);
    const active = r.quests.filter((q) => !q.done && !q.claimed);
    const done = r.quests.filter((q) => q.claimed);
    let h = `<div class="muted" style="margin-bottom:8px">Выполнено ${done.length} из ${r.quests.length}</div>`;
    const rewardHtml = (q) => {
      let s = "";
      if (q.reward.res) s += this.costHtml(q.reward.res);
      if (q.reward.gold) s += `<span class="gold"><img src="assets/smallicon/coin_gold.png" style="height:12px"> ${q.reward.gold} золота</span>`;
      return s;
    };
    for (const q of claimable)
      h += `<div class="card" style="border-color:#9fd05c"><h3>✅ ${q.name}</h3>
        <div class="desc">${q.desc}</div>${rewardHtml(q)}
        <button class="btn small" onclick="App.claimQuest('${q.id}')">Получить награду</button></div>`;
    for (const q of active)
      h += `<div class="card"><h3>${q.name}</h3>
        <div class="desc">${q.desc}</div>${rewardHtml(q)}</div>`;
    if (done.length)
      h += `<div class="muted">Завершённые: ${done.map((q) => q.name).join(" · ")}</div>`;
    this.open("Задания", h);
  },

  // ================= ПОЧТА / ОТЧЁТЫ =================
  async openMail(tab = "in") {
    let h = `<div class="tabs">
      <button class="${tab === "in" ? "on" : ""}" onclick="UI.openMail('in')">Входящие</button>
      <button class="${tab === "out" ? "on" : ""}" onclick="UI.openMail('out')">Исходящие</button>
      <button class="${tab === "new" ? "on" : ""}" onclick="UI.openMail('new')">Написать</button>
      <button onclick="UI.openReports()">Отчёты</button>
    </div>`;
    if (tab === "new") {
      h += `<div class="card">
        <div class="row"><input id="ml-to" placeholder="Кому (имя игрока)" value="${this.esc(this._mailTo || "")}"></div>
        <div class="row"><input id="ml-subj" placeholder="Тема" maxlength="60"></div>
        <div class="row"><textarea id="ml-body" rows="6" style="flex:1;background:#14100a;color:#e8dcc0;border:1px solid #6b5426;border-radius:6px;padding:8px" maxlength="2000" placeholder="Текст письма..."></textarea></div>
        <button class="btn small" onclick="App.sendMail()">Отправить</button></div>`;
      this._mailTo = null;
    } else {
      const r = await Net.rpc("mail_list", { box: tab });
      if (!r.mail || !r.mail.length) h += '<div class="muted">Писем нет.</div>';
      else {
        h += '<table class="tbl">';
        for (const m of r.mail)
          h += `<tr class="click" onclick="UI.readMail(${m.id})">
            <td>${m.unread ? "✉" : ""}</td>
            <td><b>${this.esc(m.who)}</b><br><span class="${m.unread ? "gold" : "muted"}">${this.esc(m.subject)}</span></td>
            <td class="muted">${this.fmtDate(m.created)}</td></tr>`;
        h += "</table>";
      }
    }
    this.open("Почта", h);
  },

  async readMail(id) {
    const r = await Net.rpc("mail_read", { id });
    if (!r.ok) return this.toast(r.error);
    const m = r.mail;
    this.open("Письмо", `<div class="card"><h3>${this.esc(m.subject)}</h3>
      <div class="muted">От: <b>${this.esc(m.from)}</b> → ${this.esc(m.to)} · ${this.fmtDate(m.created)}</div>
      <div style="margin:10px 0; white-space:pre-wrap">${this.esc(m.body)}</div>
      <div class="row">
        <button class="btn small" onclick="UI._mailTo='${this.esc(m.from)}'; UI.openMail('new')">Ответить</button>
        <button class="btn small danger" onclick="App.delMail(${m.id})">Удалить</button>
        <button class="btn small" onclick="UI.openMail('in')">← Назад</button>
      </div></div>`);
    App.refreshUnread();
  },

  async openReports() {
    const r = await Net.rpc("reports");
    let h = `<div class="tabs"><button onclick="UI.openMail('in')">← Почта</button></div>`;
    const icons = { battle: "⚔", spy: "👁", trade: "🐎", expedition: "🏺", system: "📜" };
    if (!r.reports.length) h += '<div class="muted">Отчётов нет.</div>';
    else {
      h += '<table class="tbl">';
      for (const rep of r.reports)
        h += `<tr class="click" onclick="UI.readReport(${rep.id})">
          <td>${icons[rep.kind] || ""}</td>
          <td><span class="${rep.unread ? "gold" : ""}">${this.esc(rep.title)}</span></td>
          <td class="muted">${this.fmtDate(rep.created)}</td></tr>`;
      h += "</table>";
    }
    this.open("Отчёты", h);
  },

  async readReport(id) {
    const r = await Net.rpc("report_read", { id });
    if (!r.ok) return this.toast(r.error);
    const rep = r.report, b = rep.body;
    let h = `<div class="card"><h3>${this.esc(rep.title)}</h3>
      <div class="muted">${this.fmtDate(rep.created)}</div>`;
    if (rep.kind === "battle") {
      const uname = (u) => (App.static.units[u] ? App.static.units[u].name : u);
      const list = (o) => Object.entries(o || {}).map(([u, n]) => uname(u) + " x" + n).join(", ") || "—";
      h += `<div style="margin-top:8px"><b class="${b.win ? "green" : "red"}">${b.win ? "⚔ Победа атакующего" : "🛡 Оборона выстояла"}</b>
        ${b.at_war ? ' <span class="red">· война альянсов</span>' : ""}
        ${b.morale ? ' <span class="gold">· защита слабых</span>' : ""}</div>
        <div class="card"><b>${this.esc(b.attacker)}</b> (атака${b.with_general ? ", ⚜ с генералом" : ""}${
          b.formation && b.formation !== "balance" ? ", " + App.static.formations[b.formation].name.toLowerCase() : ""})<br>
          Войска: ${list(b.att_units)}<br>Потери: <span class="red">${list(b.att_dead)}</span>
          ${b.general_wounded ? '<br><span class="red">🩸 Генерал ранен!</span>' : ""}</div>
        <div class="card"><b>${this.esc(b.defender)}</b> (оборона, ${this.esc(b.castle)}${
          b.stance && App.static.stances[b.stance] ? ", " + App.static.stances[b.stance].name.toLowerCase() : ""})<br>
          Войска: ${list(b.def_units)}<br>Потери: <span class="red">${list(b.def_dead)}</span>
          ${b.hidden ? `<br><span class="muted">В тайнике отсиделись: ${b.hidden}</span>` : ""}</div>`;
      if (b.rounds && b.rounds.length) {
        h += '<div class="card"><b>Ход сражения</b><table class="tbl"><tr><th>Раунд</th><th>Атака</th><th>Оборона</th><th>Потери</th></tr>';
        for (const rd of b.rounds)
          h += `<tr><td>${rd.r}</td><td>${this.num(rd.pa)}</td><td>${this.num(rd.pd)}</td>
            <td class="muted">${Object.values(rd.att_loss || {}).reduce((a, c) => a + c, 0)} /
                ${Object.values(rd.def_loss || {}).reduce((a, c) => a + c, 0)}</td></tr>`;
        h += "</table>";
        if (b.wall_before > (b.wall_after || 0))
          h += `<div class="red">Стены разрушены: ур.${b.wall_before} → ур.${b.wall_after}</div>`;
        if (b.destroyed)
          h += `<div class="red">💥 Разрушено: ${this.esc(b.destroyed.name)} (-${b.destroyed.levels} ур.)</div>`;
        h += "</div>";
      }
      if (b.loot && Object.values(b.loot).some((v) => v > 0))
        h += `<div>Добыча: ${this.costHtml(b.loot)}</div>`;
      if (b.artifact) h += `<div class="gold">🏺 Найден артефакт: ${this.esc(b.artifact)}</div>`;
      h += `<div class="muted">Опыт генерала: +${b.xp || 0}</div>`;
    } else if (rep.kind === "spy" && b.res) {
      h += `<div>Замок: <b>${this.esc(b.castle)}</b> (${this.esc(b.owner)})</div>
        <div>Ресурсы: ${this.costHtml(b.res)}</div>
        <div>Стена: ур.${b.wall}</div>
        <div>Армия: ${typeof b.army === "string" ? b.army :
          Object.entries(b.army).map(([u, n]) => (App.static.units[u] ? App.static.units[u].name : u) + " x" + n).join(", ") || "нет"}</div>`;
    } else {
      h += `<div style="white-space:pre-wrap; margin-top:8px">${this.esc(
        typeof b === "object" ? (b.text || JSON.stringify(b, null, 1).replace(/[{}"]/g, "")) : b)}</div>`;
    }
    if (b.alliance_id) h += `<button class="btn small" onclick="App.allyJoin(${b.alliance_id})">Вступить в альянс</button>`;
    h += `<div class="row"><button class="btn small" onclick="UI.openReports()">← Назад</button></div></div>`;
    this.open("Отчёт", h);
    App.refreshUnread();
  },

  // ================= АЛЬЯНС =================
  async openAlliance() {
    if (!App.me.alliance) {
      this.open("Альянс", `<div class="card"><h3>Вы не состоите в альянсе</h3>
        <div class="desc">Создайте свой альянс (нужно Посольство ур.3) или дождитесь приглашения — оно придёт в отчёты.</div>
        <div class="row"><input id="al-name" placeholder="Название" maxlength="16"></div>
        <div class="row"><input id="al-tag" placeholder="Тег (2-5 симв.)" maxlength="5"></div>
        <button class="btn small" onclick="App.allyCreate()">Создать альянс</button></div>`);
      return;
    }
    const r = await Net.rpc("ally_info");
    if (!r.ok) return this.toast(r.error);
    const a = r.alliance;
    const ranks = ["Воин", "Офицер", "Глава"];
    let h = `<div class="card"><h3>[${this.esc(a.tag)}] ${this.esc(a.name)}</h3>
      <div class="muted">${this.esc(a.about) || "Без описания"}</div>
      <div>Общие очки: <b class="gold">${this.num(a.points)}</b> · Участников: ${a.members.length}</div></div>
      <table class="tbl"><tr><th></th><th>Игрок</th><th>Ранг</th><th>Очки</th><th></th></tr>`;
    for (const m of a.members) {
      const canKick = App.me.alliance.rank > m.rank && m.id !== App.me.id;
      h += `<tr><td><span class="${m.online ? "online-dot" : "offline-dot"}"></span></td>
        <td class="click" onclick="UI.openProfile('${this.esc(m.name)}')"><b>${this.esc(m.name)}</b></td>
        <td class="muted">${ranks[m.rank]}</td><td>${this.num(m.points)}</td>
        <td>${canKick ? `<button class="btn small danger" onclick="App.allyKick(${m.id})">✕</button>` : ""}
            ${App.me.alliance.rank === 2 && m.id !== App.me.id ?
              `<button class="btn small" onclick="App.allyRank(${m.id}, ${m.rank === 1 ? 0 : 1})">${m.rank === 1 ? "↓" : "↑"}</button>` : ""}</td></tr>`;
    }
    h += "</table>";
    // дипломатия
    h += '<div class="card"><h3>Дипломатия</h3>';
    if (!a.relations.length) h += '<div class="muted">Нейтралитет со всеми альянсами.</div>';
    for (const rel of a.relations) {
      h += `<div class="row">${rel.status === "war" ? "⚔" : "🕊"}
        <b>[${this.esc(rel.tag)}] ${this.esc(rel.name)}</b>
        <span class="${rel.status === "war" ? "red" : "green"}">${rel.status === "war" ? "война" : "пакт о ненападении"}</span>
        ${App.me.alliance.rank === 2 ? `
          ${rel.status === "war" ? `<button class="btn small" onclick="App.diplomacy(${rel.id}, 'nap')">Мир</button>` : ""}
          <button class="btn small danger" onclick="App.diplomacy(${rel.id}, ${rel.status === "war" ? "'peace'" : "'war'"})">
            ${rel.status === "war" ? "Нейтралитет" : "Война!"}</button>` : ""}
      </div>`;
    }
    if (App.me.alliance.rank === 2)
      h += `<div class="row"><input type="number" id="dip-target" placeholder="ID альянса (из рейтинга)">
        <button class="btn small danger" onclick="App.diplomacy(+UI.el('dip-target').value, 'war')">Объявить войну</button>
        <button class="btn small" onclick="App.diplomacy(+UI.el('dip-target').value, 'nap')">Предложить НАП</button></div>
        <div class="muted">Война: +25% опыта в боях с врагом, битвы попадают в Зал славы. НАП запрещает атаки.</div>`;
    h += "</div>";
    if (App.me.alliance.rank >= 1)
      h += `<div class="card"><h3>Пригласить игрока</h3>
        <div class="row"><input id="al-inv" placeholder="Имя игрока">
        <button class="btn small" onclick="App.allyInvite()">Пригласить</button></div></div>`;
    if (App.me.alliance.rank === 2)
      h += `<div class="card"><h3>Описание альянса</h3>
        <div class="row"><input id="al-about" value="${this.esc(a.about)}" maxlength="500">
        <button class="btn small" onclick="App.allyAbout()">Сохранить</button></div></div>`;
    h += `<button class="btn small danger" onclick="App.allyLeave()">Покинуть альянс</button>`;
    this.open("Альянс", h);
  },

  // ================= РЕЙТИНГИ / ЗАЛ СЛАВЫ =================
  async openRating(kind = "players") {
    const r = await Net.rpc("rating", { kind });
    let h = `<div class="tabs">
      <button class="${kind === "players" ? "on" : ""}" onclick="UI.openRating('players')">Игроки</button>
      <button class="${kind === "warriors" ? "on" : ""}" onclick="UI.openRating('warriors')">Воины</button>
      <button class="${kind === "alliances" ? "on" : ""}" onclick="UI.openRating('alliances')">Альянсы</button>
      <button onclick="UI.openFame()">Зал славы</button>
    </div><table class="tbl">`;
    const grades = ["smallicon/status/bronze.png", "smallicon/status/silver.png", "smallicon/status/gold.png"];
    if (kind === "players") {
      h += "<tr><th>#</th><th>Игрок</th><th>Раса</th><th>Очки</th></tr>";
      r.rating.forEach((p, i) => {
        const medal = i < 3 ? `<img class="uicon" src="assets/${grades[2 - i]}">` : (i + 1);
        h += `<tr class="click" onclick="UI.openProfile('${this.esc(p.name)}')"><td>${medal}</td>
          <td><b>${this.esc(p.name)}</b></td><td class="muted">${App.static.races[p.race].name}</td>
          <td class="gold">${this.num(p.points)}</td></tr>`;
      });
    } else if (kind === "warriors") {
      h += "<tr><th>#</th><th>Воин</th><th>Победы</th><th>Генерал</th><th>Добыча</th></tr>";
      r.rating.forEach((p, i) => {
        h += `<tr class="click" onclick="UI.openProfile('${this.esc(p.name)}')"><td>${i + 1}</td>
          <td><b>${this.esc(p.name)}</b></td><td class="green">${p.wins}</td>
          <td>${p.general}</td><td>${this.num(p.raided)}</td></tr>`;
      });
    } else {
      h += "<tr><th>#</th><th>Альянс</th><th>ID</th><th>Состав</th><th>Очки</th></tr>";
      r.rating.forEach((a, i) => {
        h += `<tr><td>${i + 1}</td><td><b>[${this.esc(a.tag)}] ${this.esc(a.name)}</b></td>
          <td class="muted">${a.id}</td><td>${a.members}</td><td class="gold">${this.num(a.points)}</td></tr>`;
      });
    }
    h += "</table>";
    this.open("Рейтинг", h);
  },

  async openFame() {
    const r = await Net.rpc("fame");
    let h = `<div class="tabs"><button onclick="UI.openRating()">← Рейтинг</button></div>`;
    if (!r.fame.length) h += '<div class="muted">Летопись пуста — великие битвы ещё впереди!</div>';
    for (const f of r.fame) {
      h += `<div class="card"><h3><img src="assets/smallicon/bonus_status/medalgold.png" style="height:20px">${this.esc(f.title)}</h3>
        <div class="muted">${this.fmtDate(f.created)} · масштаб битвы: ${this.num(f.score)}</div>
        ${f.body.win !== undefined ? `<div>${this.esc(f.body.attacker)} ${f.body.win ? "сокрушил" : "разбился о стены"} ${this.esc(f.body.defender)} у замка ${this.esc(f.body.castle)}</div>` : ""}
      </div>`;
    }
    this.open("Зал славы", h);
  },

  // ================= ПРОФИЛЬ / ПОДАРКИ =================
  async openProfile(name) {
    const r = await Net.rpc("profile", name ? { name } : {});
    if (!r.ok) return this.toast(r.error);
    const p = r.profile;
    const self = p.id === App.me.id;
    let h = `<div class="card">
      <h3><img class="bigicon" src="assets/units/${p.race}/general.png">
        ${p.online ? '<span class="online-dot"></span>' : '<span class="offline-dot"></span>'}${this.esc(p.name)}</h3>
      <div class="muted">${this.esc(p.motto) || "Девиз не указан"}</div>
      <div>Раса: ${App.static.races[p.race].name} · Генерал ур.${p.general_level}</div>
      <div>Очки: <b class="gold">${this.num(p.points)}</b> · Побед ${p.wins} / Поражений ${p.losses}</div>
      ${p.alliance ? `<div>Альянс: <b>[${this.esc(p.alliance.tag)}] ${this.esc(p.alliance.name)}</b></div>` : ""}
      ${p.protected ? '<div class="gold">🛡 Под защитой новичка</div>' : ""}
      <div>В игре с ${this.fmtDate(p.created)}</div>
      <div>Замки: ${p.castles.map((c) => `${this.esc(c.name)} (${c.x},${c.y})`).join(", ")}</div>`;
    if (p.medals.length) {
      h += '<div style="margin-top:6px">';
      for (const m of p.medals) {
        const info = App.medals[m.kind];
        h += `<span class="medal"><img src="assets/${info.imgs[m.grade]}">${info.name}</span>`;
      }
      h += "</div>";
    }
    h += "</div>";
    if (self) {
      h += `<div class="card"><h3>Мой девиз</h3>
        <div class="row"><input id="pf-motto" value="${this.esc(p.motto)}" maxlength="100">
        <button class="btn small" onclick="App.setMotto()">Сохранить</button></div></div>`;
    } else {
      h += `<div class="card"><div class="row">
        <button class="btn small" onclick="UI._mailTo='${this.esc(p.name)}'; UI.openMail('new')">✉ Письмо</button>
        <button class="btn small" onclick="App.openPmWith('${this.esc(p.name)}')">💬 Личка</button>
        <button class="btn small" onclick="UI.openGiftGold('${this.esc(p.name)}')">🎁 Золото</button>
      </div></div>`;
    }
    this.open("Профиль", h);
  },

  openGiftGold(name) {
    this.open("Подарок — золото", `<div class="card">
      <h3><img src="assets/smallicon/coin_gold.png">Подарить золото</h3>
      <div>Кому: <b>${this.esc(name)}</b> · У вас: <span class="gold">${App.me.gold}</span></div>
      <div class="row"><input type="number" id="gg-amount" min="1" max="${App.me.gold}" value="1"></div>
      <div class="row"><input id="gg-msg" placeholder="Пожелание..." maxlength="100"></div>
      <button class="btn small" onclick="App.giftGold('${this.esc(name)}')">Подарить</button></div>`);
  },

  async openGifts() {
    const r = await Net.rpc("gifts");
    let h = "";
    if (!r.gifts.length) h = '<div class="muted">Подарков пока не было.</div>';
    for (const g of r.gifts) {
      const what = g.kind === "gold" ? `<span class="gold">${g.payload.gold} золота</span>`
        : this.costHtml(g.payload);
      h += `<div class="card"><h3>🎁 От ${this.esc(g.from)}</h3>
        <div>${what}</div>
        ${g.message ? `<div class="muted">«${this.esc(g.message)}»</div>` : ""}
        <div class="muted">${this.fmtDate(g.created)}</div></div>`;
    }
    this.open("Подарки", h);
  },

  async openOnline() {
    const r = await Net.rpc("online");
    let h = '<table class="tbl"><tr><th></th><th>Игрок</th><th>Раса</th></tr>';
    for (const p of r.players)
      h += `<tr class="click" onclick="UI.openProfile('${this.esc(p.name)}')">
        <td><span class="online-dot"></span></td><td><b>${this.esc(p.name)}</b></td>
        <td class="muted">${App.static.races[p.race].name}</td></tr>`;
    h += "</table>";
    this.open("Кто в игре (" + r.players.length + ")", h);
  },

  // ================= МЕНЮ =================
  openMenu() {
    const u = App.state.unread || {};
    let h = `<div class="card"><h3>${this.esc(App.me.name)} — ${App.static.races[App.me.race].name}</h3>
      <div>Очки: <b class="gold">${this.num(App.me.points)}</b> · Золото: <span class="gold">${App.me.gold}</span></div></div>`;
    const items = [
      ["⚔ Задания", "UI.openQuests()"],
      ["✉ Почта" + (u.mail ? ` <b class="red">(${u.mail})</b>` : ""), "UI.openMail()"],
      ["📜 Отчёты" + (u.reports ? ` <b class="red">(${u.reports})</b>` : ""), "UI.openReports()"],
      ["👤 Мой профиль", "UI.openProfile()"],
      ["🏆 Рейтинги", "UI.openRating()"],
      ["👑 Зал славы", "UI.openFame()"],
      ["🛡 Альянс", "UI.openAlliance()"],
      ["🎓 Науки", "UI.openSciences()"],
      ["⚜ Генерал", "UI.openGeneral()"],
      ["🏺 Артефакты", "UI.openArtifacts()"],
      ["⛪ Религия", "UI.openReligion()"],
      ["💰 Рынок", "UI.openMarket()"],
      ["🎁 Подарки", "UI.openGifts()"],
      ["🌍 Кто в игре", "UI.openOnline()"],
    ];
    for (const [label, fn] of items)
      h += `<button class="btn btn2" style="width:100%; margin-bottom:6px; text-align:left" onclick="${fn}">${label}</button>`;
    h += `<button class="btn danger" style="width:100%" onclick="App.logout()">Выйти из игры</button>`;
    this.open("Кабинет", h);
  },
};

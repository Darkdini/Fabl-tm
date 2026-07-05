// Изометрический рендер трёх слоёв: замок, земли, мир.
// Оригинальные тайлы 62x32 (2:1), здания привязаны низом к центру ромба.
"use strict";

const TILE_W = 62, TILE_H = 32;

const Assets = {
  cache: new Map(),
  img(path) {
    let im = this.cache.get(path);
    if (!im) {
      im = new Image();
      im.src = "assets/" + path;
      this.cache.set(path, im);
    }
    return im;
  },
  preload(paths) {
    return Promise.all(paths.map((p) => new Promise((res) => {
      const im = this.img(p);
      if (im.complete) return res();
      im.onload = im.onerror = () => res();
    })));
  },
};

const Render = {
  cv: null, ctx: null,
  view: "castle",          // castle | lands | world
  cam: { x: 0, y: 0 },     // смещение камеры (экранные пиксели)
  worldCam: { x: 40, y: 40 }, // клетка мира в центре экрана
  scale: 1,
  sel: null,               // выбранная клетка {gx, gy}
  worldData: { cells: new Map(), castles: new Map(), fetched: 0 },
  blink: 0,

  init(cv) {
    this.cv = cv;
    this.ctx = cv.getContext("2d");
    this.resize();
    addEventListener("resize", () => this.resize());
  },

  resize() {
    const r = this.cv.getBoundingClientRect();
    this.cv.width = r.width * devicePixelRatio;
    this.cv.height = r.height * devicePixelRatio;
    this.ctx.imageSmoothingEnabled = false;
  },

  // экран <-> изометрия
  isoToScreen(gx, gy) {
    return {
      x: (gx - gy) * TILE_W / 2,
      y: (gx + gy) * TILE_H / 2,
    };
  },
  screenToIso(sx, sy) {
    const fx = sx / (TILE_W / 2), fy = sy / (TILE_H / 2);
    return { gx: Math.round((fx + fy - 1) / 2), gy: Math.round((fy - fx + 1) / 2 - 1) + 1 };
  },

  center(grid) {
    // ставим камеру так, чтобы сетка была по центру канвы
    const c = this.isoToScreen((grid - 1) / 2, (grid - 1) / 2);
    this.cam.x = this.cv.width / 2 / this.scaleFactor() - c.x - TILE_W / 2;
    this.cam.y = this.cv.height / 2 / this.scaleFactor() - c.y - TILE_H;
  },

  scaleFactor() {
    return devicePixelRatio * (this.view === "world" ? 1.0 : 1.25) * this.scale;
  },

  draw(state) {
    const ctx = this.ctx;
    this.blink = (this.blink + 1) % 60;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.cv.width, this.cv.height);
    const k = this.scaleFactor();
    ctx.setTransform(k, 0, 0, k, this.cam.x * k, this.cam.y * k);
    if (this.view === "castle") this.drawGrid(state, "castle", App.static.castle_grid);
    else if (this.view === "lands") this.drawGrid(state, "lands", App.static.lands_grid);
    else this.drawWorld(state);
  },

  // -------- замок / земли --------
  drawGrid(state, layer, grid) {
    const ctx = this.ctx;
    const castle = App.currentCastle();
    if (!castle) return;
    const ground = Assets.img(layer === "castle" ? "ground/grass.png" : "ground/grass1.png");
    const bmap = new Map();
    for (const b of castle.buildings)
      if (b.layer === layer) bmap.set(b.slot, b);
    const qmap = new Map();
    for (const q of castle.build_queue)
      if (q.layer === layer) qmap.set(q.slot, q);

    for (let gy = 0; gy < grid; gy++)
      for (let gx = 0; gx < grid; gx++) {
        const p = this.isoToScreen(gx, gy);
        ctx.drawImage(ground, p.x, p.y, TILE_W, TILE_H);
      }
    // забор по периметру замка, если построен
    if (layer === "castle") {
      const wall = castle.buildings.find((b) => b.bid === "fence" && b.level > 0);
      if (wall) {
        const f = Assets.img("fence/fence" + Math.min(4, Math.floor(wall.level / 5)) + ".png");
        for (let i = 0; i < grid; i++) {
          const a = this.isoToScreen(i, -0.6), b = this.isoToScreen(-0.6, i);
          ctx.drawImage(f, a.x + TILE_W / 4, a.y, TILE_W / 2, TILE_H);
          ctx.drawImage(f, b.x + TILE_W / 4, b.y, TILE_W / 2, TILE_H);
        }
      }
    }
    // здания рисуем по глубине
    for (let gy = 0; gy < grid; gy++)
      for (let gx = 0; gx < grid; gx++) {
        const slot = gy * grid + gx;
        const p = this.isoToScreen(gx, gy);
        const b = bmap.get(slot);
        const q = qmap.get(slot);
        if (b && b.level > 0) {
          const info = App.static.buildings[b.bid];
          const im = Assets.img(info.img);
          if (im.complete && im.naturalWidth) {
            const w = im.naturalWidth, h = im.naturalHeight;
            ctx.drawImage(im, p.x + (TILE_W - w) / 2, p.y + TILE_H - h + 4, w, h);
          }
          // уровень
          ctx.font = "bold 9px sans-serif";
          ctx.fillStyle = "#f0c95c";
          ctx.strokeStyle = "#000"; ctx.lineWidth = 2;
          const t = String(b.level);
          ctx.strokeText(t, p.x + TILE_W / 2 - 3, p.y + TILE_H - 2);
          ctx.fillText(t, p.x + TILE_W / 2 - 3, p.y + TILE_H - 2);
        }
        if (q) {
          const im = Assets.img("build/build.png");
          if (im.complete && im.naturalWidth)
            ctx.drawImage(im, p.x + (TILE_W - im.naturalWidth) / 2,
              p.y + TILE_H - im.naturalHeight + 4);
          const left = Math.max(0, q.done_at - App.now());
          ctx.font = "9px sans-serif"; ctx.fillStyle = "#fff";
          ctx.strokeStyle = "#000"; ctx.lineWidth = 2;
          const t = UI.fmtTime(left);
          ctx.strokeText(t, p.x + 14, p.y + 8);
          ctx.fillText(t, p.x + 14, p.y + 8);
        }
        if (this.sel && this.sel.gx === gx && this.sel.gy === gy && this.blink < 40)
          this.tileOutline(gx, gy, "#f0c95c");
      }
  },

  tileOutline(gx, gy, color) {
    const ctx = this.ctx, p = this.isoToScreen(gx, gy);
    ctx.strokeStyle = color; ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(p.x + TILE_W / 2, p.y);
    ctx.lineTo(p.x + TILE_W, p.y + TILE_H / 2);
    ctx.lineTo(p.x + TILE_W / 2, p.y + TILE_H);
    ctx.lineTo(p.x, p.y + TILE_H / 2);
    ctx.closePath();
    ctx.stroke();
  },

  // -------- мир --------
  terrainImg(t) {
    switch (t) {
      case "water": return "ground/water.png";
      case "wood": return "ground/wood.png";
      case "stone": return "ground/stone.png";
      case "mount": return "ground/mount.png";
      default: return "ground/ground.png";
    }
  },

  async fetchWorld() {
    const cx = Math.round(this.worldCam.x), cy = Math.round(this.worldCam.y);
    const x0 = Math.max(0, cx - 12), y0 = Math.max(0, cy - 12);
    const r = await Net.rpc("world", { x: x0, y: y0, w: 25, h: 25 });
    if (!r.ok) return;
    for (const c of r.cells) this.worldData.cells.set(c.x + ":" + c.y, c);
    // замки могли исчезнуть/добавиться — перезаписываем окно
    for (const [k, v] of this.worldData.castles)
      if (v.x >= x0 && v.x < x0 + 25 && v.y >= y0 && v.y < y0 + 25)
        this.worldData.castles.delete(k);
    for (const c of r.castles) this.worldData.castles.set(c.x + ":" + c.y, c);
    this.worldData.fetched = Date.now();
  },

  drawWorld(state) {
    const ctx = this.ctx;
    // камера: worldCam — клетка в центре
    const cc = this.isoToScreen(this.worldCam.x, this.worldCam.y);
    this.cam.x = this.cv.width / 2 / this.scaleFactor() - cc.x;
    this.cam.y = this.cv.height / 2 / this.scaleFactor() - cc.y;
    const range = 16;
    const cx = Math.round(this.worldCam.x), cy = Math.round(this.worldCam.y);
    for (let gy = cy - range; gy <= cy + range; gy++)
      for (let gx = cx - range; gx <= cx + range; gx++) {
        if (gx < 0 || gy < 0 || gx >= App.static.world_w || gy >= App.static.world_h) continue;
        const cell = this.worldData.cells.get(gx + ":" + gy);
        const p = this.isoToScreen(gx, gy);
        ctx.drawImage(Assets.img(cell ? this.terrainImg(cell.t) : "ground/ground.png"),
          p.x, p.y, TILE_W, TILE_H);
        if (cell && cell.npc)
          ctx.drawImage(Assets.img("smallicon/surprize.png"), p.x + 22, p.y + 6, 18, 18);
      }
    // замки поверх
    for (let gy = cy - range; gy <= cy + range; gy++)
      for (let gx = cx - range; gx <= cx + range; gx++) {
        const c = this.worldData.castles.get(gx + ":" + gy);
        if (!c) continue;
        const p = this.isoToScreen(gx, gy);
        const im = Assets.img("ground/castle.png");
        if (im.complete && im.naturalWidth)
          ctx.drawImage(im, p.x + (TILE_W - im.naturalWidth) / 2, p.y + TILE_H - im.naturalHeight);
        const mine = c.owner_id === App.me.id;
        const ally = App.me.alliance && c.ally === App.me.alliance.tag;
        ctx.font = "bold 9px sans-serif";
        ctx.fillStyle = mine ? "#9fd05c" : ally ? "#6cc0f0" : c.protected ? "#c0c0c0" : "#ffb0a0";
        ctx.strokeStyle = "#000"; ctx.lineWidth = 2;
        const label = (c.ally ? "[" + c.ally + "] " : "") + c.owner;
        const tw = ctx.measureText(label).width;
        ctx.strokeText(label, p.x + TILE_W / 2 - tw / 2, p.y - 8);
        ctx.fillText(label, p.x + TILE_W / 2 - tw / 2, p.y - 8);
      }
    // маркеры походов
    for (const mm of state.marches || []) {
      const p = this.isoToScreen(mm.to_x, mm.to_y);
      const ic = mm.kind === "return" ? "ground/arrowdown.png" : "smallicon/swordred.png";
      ctx.drawImage(Assets.img(ic), p.x + 24, p.y - 14, 14, 14);
    }
    if (this.sel && this.blink < 40) this.tileOutline(this.sel.gx, this.sel.gy, "#f0c95c");
  },

  pick(clientX, clientY) {
    const r = this.cv.getBoundingClientRect();
    const x = ((clientX - r.left) * devicePixelRatio) / this.scaleFactor() - this.cam.x;
    const y = ((clientY - r.top) * devicePixelRatio) / this.scaleFactor() - this.cam.y;
    return this.screenToIso(x, y);
  },
};

# -*- coding: utf-8 -*-
"""Игровой движок: производство ресурсов, очереди, походы, бои, экспедиции."""
import json, time, random, math
import db
import game_data as G

# ---------------------------------------------------------------------------
# Вспомогательные выборки
# ---------------------------------------------------------------------------
def get_user(uid):
    return db.conn().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

def get_castle(cid):
    return db.conn().execute("SELECT * FROM castles WHERE id=?", (cid,)).fetchone()

def user_castles(uid):
    return db.conn().execute("SELECT * FROM castles WHERE user_id=? ORDER BY id", (uid,)).fetchall()

def castle_buildings(cid):
    rows = db.conn().execute("SELECT * FROM buildings WHERE castle_id=?", (cid,)).fetchall()
    return {(r["layer"], r["slot"]): r for r in rows}

def building_level(cid, bid):
    r = db.conn().execute(
        "SELECT MAX(level) AS l FROM buildings WHERE castle_id=? AND bid=?", (cid, bid)).fetchone()
    return r["l"] or 0

def science_level(uid, sid):
    r = db.conn().execute("SELECT level FROM sciences WHERE user_id=? AND sid=?", (uid, sid)).fetchone()
    return r["level"] if r else 0

def castle_army(cid):
    rows = db.conn().execute("SELECT unit, count FROM army WHERE castle_id=? AND count>0", (cid,)).fetchall()
    return {r["unit"]: r["count"] for r in rows}

def add_units(cid, unit, n):
    c = db.conn()
    c.execute("INSERT INTO army(castle_id, unit, count) VALUES(?,?,?) "
              "ON CONFLICT(castle_id, unit) DO UPDATE SET count=count+?", (cid, unit, n, n))

def add_report(uid, kind, title, body):
    db.conn().execute("INSERT INTO reports(user_id, kind, title, body, created) VALUES(?,?,?,?,?)",
                      (uid, kind, title, json.dumps(body, ensure_ascii=False), time.time()))

# ---------------------------------------------------------------------------
# Производство (лениво по last_update)
# ---------------------------------------------------------------------------
def hourly_production(castle):
    """{res: в час} для замка с учётом расы, наук, религии и упадка еды на армию."""
    user = get_user(castle["user_id"])
    eco = science_level(user["id"], "economy")
    prod = {r: 0.0 for r in G.RESOURCES}
    for b in castle_buildings(castle["id"]).values():
        info = G.BUILDINGS.get(b["bid"])
        if info and "prod" in info and b["level"] > 0:
            prod[info["prod"]] += G.production_per_hour(b["bid"], b["level"], user["race"], eco, user["religion"])
    upkeep = 0.0
    for unit, n in castle_army(castle["id"]).items():
        upkeep += G.ALL_UNITS[unit]["upkeep"] * n
    prod["food"] -= upkeep * G.SPEED * 0.25
    return prod

def castle_capacity(cid):
    return G.storage_capacity(building_level(cid, "storage"))

def update_castle(cid):
    """Начисляет ресурсы с последнего пересчёта, обрезает по складу."""
    c = db.conn()
    castle = get_castle(cid)
    if not castle:
        return None
    now = time.time()
    dt_h = max(0.0, (now - castle["last_update"]) / 3600.0)
    if dt_h > 0:
        prod = hourly_production(castle)
        cap = castle_capacity(cid)
        vals = {}
        for r in G.RESOURCES:
            v = castle[r] + prod[r] * dt_h
            vals[r] = max(0.0, min(v, cap))
        c.execute("UPDATE castles SET wood=?, stone=?, iron=?, food=?, last_update=? WHERE id=?",
                  (vals["wood"], vals["stone"], vals["iron"], vals["food"], now, cid))
    return get_castle(cid)

def spend(cid, cost):
    """Пытается списать ресурсы; False если не хватает."""
    castle = update_castle(cid)
    for r in G.RESOURCES:
        if castle[r] < cost.get(r, 0):
            return False
    db.conn().execute(
        "UPDATE castles SET wood=wood-?, stone=stone-?, iron=iron-?, food=food-? WHERE id=?",
        (cost.get("wood", 0), cost.get("stone", 0), cost.get("iron", 0), cost.get("food", 0), cid))
    return True

def population(cid):
    """(занято, вместимость)."""
    used = 0
    cap = 10
    for b in castle_buildings(cid).values():
        info = G.BUILDINGS.get(b["bid"])
        if not info:
            continue
        used += info.get("pop", 0) * b["level"]
        cap += G.houses_capacity(b["bid"], b["level"])
    for unit, n in castle_army(cid).items():
        used += G.ALL_UNITS[unit]["pop"] * n
    for row in db.conn().execute("SELECT unit, count FROM train_queue WHERE castle_id=?", (cid,)):
        used += G.ALL_UNITS[row["unit"]]["pop"] * row["count"]
    return used, cap

def user_points(uid):
    """Очки рейтинга: здания + армия + генерал."""
    pts = 0
    for castle in user_castles(uid):
        for b in castle_buildings(castle["id"]).values():
            pts += G.POINTS_PER_LEVEL * b["level"] * (b["level"] + 1) // 2
        for unit, n in castle_army(castle["id"]).items():
            u = G.ALL_UNITS[unit]
            pts += (u["attack"] + u["defense"] + u["matk"] + u["mdef"]) * n // 20
    user = get_user(uid)
    pts += G.general_level(user["gen_xp"]) * 50
    return pts

# ---------------------------------------------------------------------------
# meta-хранилище (служебные метки времени)
# ---------------------------------------------------------------------------
def meta_get(k, default=None):
    r = db.conn().execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r["v"] if r else default

def meta_set(k, v):
    db.conn().execute("INSERT INTO meta(k, v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=?",
                      (k, str(v), str(v)))

# ---------------------------------------------------------------------------
# Голод: еда на нуле и баланс отрицательный — войска дезертируют.
# ---------------------------------------------------------------------------
def _starvation_check(notify):
    c = db.conn()
    for castle in c.execute("SELECT id FROM castles").fetchall():
        cs = update_castle(castle["id"])
        if not cs or cs["food"] > 0.5:
            continue
        prod = hourly_production(cs)
        if prod["food"] >= 0:
            continue
        army = castle_army(cs["id"])
        deserted = {}
        for unit, n in army.items():
            d = max(1, int(n * G.STARVE_DESERT)) if n > 0 else 0
            d = min(n, d)
            if d:
                c.execute("UPDATE army SET count=count-? WHERE castle_id=? AND unit=?",
                          (d, cs["id"], unit))
                deserted[unit] = d
        if deserted:
            add_report(cs["user_id"], "system", f"Голод в {cs['name']}!",
                       {"text": "Амбары пусты — войска дезертируют. Стройте фермы и поля "
                                "или распустите часть армии.", "deserted": deserted})
            notify(cs["user_id"], {"t": "starve",
                                   "text": f"Голод в {cs['name']} — армия разбегается!"})

# ---------------------------------------------------------------------------
# Еженедельные итоги: золото и медали топ-3, запись в зал славы.
# ---------------------------------------------------------------------------
def _weekly_awards(notify):
    c = db.conn()
    now = time.time()
    week_end = meta_get("week_end")
    if week_end is None:
        meta_set("week_end", now + 7 * 86400)
        return
    if now < float(week_end):
        return
    tops = sorted(((user_points(r["id"]), r["id"], r["name"])
                   for r in c.execute("SELECT id, name FROM users").fetchall()), reverse=True)[:3]
    winners = []
    for i, (pts, uid, name) in enumerate(tops):
        gold = G.WEEKLY_GOLD[i]
        c.execute("UPDATE users SET gold=gold+? WHERE id=?", (gold, uid))
        c.execute("INSERT INTO user_medals(user_id, kind, grade, note, created) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(user_id, kind) DO UPDATE SET grade=MAX(grade, ?), created=?",
                  (uid, "rating", 2 - i, "Итоги недели", now, 2 - i, now))
        add_report(uid, "system", f"Итоги недели: вы #{i + 1} в мире!",
                   {"text": f"Награда: {gold} золота и медаль Владыки.", "gold": gold})
        notify(uid, {"t": "gift", "text": f"Итоги недели: место #{i + 1}, +{gold} золота!"})
        winners.append({"place": i + 1, "name": name, "points": pts, "gold": gold})
    if winners:
        c.execute("INSERT INTO hall_of_fame(kind, title, body, score, created) VALUES(?,?,?,?,?)",
                  ("week_top", "Владыки недели: " + ", ".join(w["name"] for w in winners),
                   json.dumps({"winners": winners}, ensure_ascii=False),
                   winners[0]["points"], now))
    meta_set("week_end", now + 7 * 86400)

# ---------------------------------------------------------------------------
# Задания: прогресс считается по живому состоянию, награда — по кнопке.
# ---------------------------------------------------------------------------
def _quest_stats(uid):
    """Агрегаты по игроку для проверки условий заданий."""
    c = db.conn()
    u = get_user(uid)
    castles = user_castles(uid)
    blevels = {}          # bid -> максимальный уровень по всем замкам
    lands_count = 0
    for cs in castles:
        for b in castle_buildings(cs["id"]).values():
            if b["level"] > blevels.get(b["bid"], 0):
                blevels[b["bid"]] = b["level"]
            if b["layer"] == "lands" and b["level"] > 0:
                lands_count += 1
    army_total = 0
    cls_count = {}
    spy_count = 0
    for cs in castles:
        for unit, n in castle_army(cs["id"]).items():
            info = G.ALL_UNITS[unit]
            if info["cls"] != "civ":
                army_total += n
            cls_count[info["cls"]] = cls_count.get(info["cls"], 0) + n
            if info.get("spy"):
                spy_count += n
    sci = {r["sid"]: r["level"] for r in c.execute(
        "SELECT sid, level FROM sciences WHERE user_id=?", (uid,))}
    artifacts = c.execute("SELECT COUNT(*) AS n FROM artifacts WHERE user_id=?", (uid,)).fetchone()["n"]
    return {
        "blevels": blevels, "lands_count": lands_count, "army_total": army_total,
        "cls_count": cls_count, "spy_count": spy_count,
        "sci": sci, "artifacts": artifacts, "user": u,
        "castles_n": len(castles), "points": user_points(uid),
    }

def _quest_done(q, st):
    cond = q["cond"]
    if "building" in cond:
        bid, lvl = cond["building"]
        return st["blevels"].get(bid, 0) >= lvl
    if "buildings" in cond:
        return all(st["blevels"].get(bid, 0) >= lvl for bid, lvl in cond["buildings"])
    if "lands_count" in cond:
        return st["lands_count"] >= cond["lands_count"]
    if "army_total" in cond:
        return st["army_total"] >= cond["army_total"]
    if "unit_cls" in cond:
        cls, n = cond["unit_cls"]
        return st["cls_count"].get(cls, 0) >= n
    if "unit_cls_spy" in cond:
        return st["spy_count"] >= cond["unit_cls_spy"]
    if "win" in cond:
        return st["user"]["wins"] >= cond["win"]
    if "raided" in cond:
        return st["user"]["raided"] >= cond["raided"]
    if "science_any" in cond:
        return any(v > 0 for v in st["sci"].values())
    if "science_total" in cond:
        return sum(st["sci"].values()) >= cond["science_total"]
    if "alliance" in cond:
        return st["user"]["alliance_id"] is not None
    if "general" in cond:
        return G.general_level(st["user"]["gen_xp"]) >= cond["general"]
    if "artifact" in cond:
        return st["artifacts"] >= cond["artifact"]
    if "religion" in cond:
        return st["user"]["religion"] is not None
    if "npc_win" in cond:
        return st["user"]["npc_wins"] >= cond["npc_win"]
    if "castles" in cond:
        return st["castles_n"] >= cond["castles"]
    if "points" in cond:
        return st["points"] >= cond["points"]
    return False

def quest_list(uid):
    claimed = {r["qid"] for r in db.conn().execute(
        "SELECT qid FROM quests WHERE user_id=?", (uid,))}
    st = _quest_stats(uid)
    out = []
    for q in G.QUESTS:
        out.append({"id": q["id"], "name": q["name"], "desc": q["desc"],
                    "reward": q["reward"], "done": _quest_done(q, st),
                    "claimed": q["id"] in claimed})
    return out

def quest_claim(uid, qid):
    q = next((x for x in G.QUESTS if x["id"] == qid), None)
    if not q:
        return None, "Нет такого задания"
    c = db.conn()
    if c.execute("SELECT 1 FROM quests WHERE user_id=? AND qid=?", (uid, qid)).fetchone():
        return None, "Награда уже получена"
    if not _quest_done(q, _quest_stats(uid)):
        return None, "Задание ещё не выполнено"
    c.execute("INSERT INTO quests(user_id, qid, claimed_at) VALUES(?,?,?)", (uid, qid, time.time()))
    reward = q["reward"]
    if reward.get("gold"):
        c.execute("UPDATE users SET gold=gold+? WHERE id=?", (reward["gold"], uid))
    if reward.get("res"):
        capital = next((cs for cs in user_castles(uid) if cs["is_capital"]), None)
        if capital:
            update_castle(capital["id"])
            cap = castle_capacity(capital["id"])
            for res, n in reward["res"].items():
                c.execute(f"UPDATE castles SET {res}=MIN(?, {res}+?) WHERE id=?",
                          (cap, n, capital["id"]))
    return reward, None

# ---------------------------------------------------------------------------
# Ежедневный бонус: серия входов, награды растут до 7-го дня.
# ---------------------------------------------------------------------------
def daily_bonus(uid):
    """Выдаёт бонус при первом входе за день. Возвращает dict или None."""
    c = db.conn()
    u = get_user(uid)
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if u["last_daily"] == today:
        return None
    yesterday = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
    streak = u["daily_streak"] + 1 if u["last_daily"] == yesterday else 1
    day = min(streak, 7)
    reward = G.DAILY_REWARDS[day - 1]
    capital = next((cs for cs in user_castles(uid) if cs["is_capital"]), None)
    th = building_level(capital["id"], "townhall") if capital else 1
    res_amount = int(reward["res"] * (1 + 0.2 * th))
    if capital:
        update_castle(capital["id"])
        cap = castle_capacity(capital["id"])
        for res in G.RESOURCES:
            c.execute(f"UPDATE castles SET {res}=MIN(?, {res}+?) WHERE id=?",
                      (cap, res_amount // 4, capital["id"]))
    if reward["gold"]:
        c.execute("UPDATE users SET gold=gold+? WHERE id=?", (reward["gold"], uid))
    c.execute("UPDATE users SET last_daily=?, daily_streak=? WHERE id=?", (today, streak, uid))
    return {"day": day, "streak": streak, "icon": reward["icon"],
            "res": res_amount, "gold": reward["gold"]}

# ---------------------------------------------------------------------------
# Тик: завершение очередей и походов
# ---------------------------------------------------------------------------
def tick(notify):
    """Продвигает мир. notify(user_id, msg) — пуш подключённым игрокам."""
    c = db.conn()
    now = time.time()

    # редкие проверки
    starve_at = float(meta_get("starve_at", 0))
    if now >= starve_at:
        meta_set("starve_at", now + G.STARVE_PERIOD)
        _starvation_check(notify)
    _weekly_awards(notify)

    for row in c.execute("SELECT * FROM build_queue WHERE done_at<=?", (now,)).fetchall():
        c.execute("INSERT INTO buildings(castle_id, layer, slot, bid, level) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(castle_id, layer, slot) DO UPDATE SET bid=?, level=?",
                  (row["castle_id"], row["layer"], row["slot"], row["bid"], row["to_level"],
                   row["bid"], row["to_level"]))
        c.execute("DELETE FROM build_queue WHERE id=?", (row["id"],))
        castle = get_castle(row["castle_id"])
        if castle:
            name = G.BUILDINGS[row["bid"]]["name"]
            notify(castle["user_id"], {"t": "built", "castle": row["castle_id"],
                                       "bid": row["bid"], "level": row["to_level"],
                                       "text": f"{name} достроен(а) до уровня {row['to_level']}"})

    for row in c.execute("SELECT * FROM train_queue WHERE done_at<=?", (now,)).fetchall():
        add_units(row["castle_id"], row["unit"], row["count"])
        c.execute("DELETE FROM train_queue WHERE id=?", (row["id"],))
        castle = get_castle(row["castle_id"])
        if castle:
            notify(castle["user_id"], {"t": "trained", "castle": row["castle_id"],
                                       "unit": row["unit"], "count": row["count"],
                                       "text": f"{G.ALL_UNITS[row['unit']]['name']} x{row['count']} готовы"})

    for row in c.execute("SELECT * FROM sci_queue WHERE done_at<=?", (now,)).fetchall():
        c.execute("INSERT INTO sciences(user_id, sid, level) VALUES(?,?,?) "
                  "ON CONFLICT(user_id, sid) DO UPDATE SET level=?",
                  (row["user_id"], row["sid"], row["to_level"], row["to_level"]))
        c.execute("DELETE FROM sci_queue WHERE id=?", (row["id"],))
        notify(row["user_id"], {"t": "science", "sid": row["sid"], "level": row["to_level"],
                                "text": f"Наука «{G.SCIENCES[row['sid']]['name']}» изучена до {row['to_level']}"})

    for row in c.execute("SELECT * FROM marches WHERE arrive_at<=?", (now,)).fetchall():
        c.execute("DELETE FROM marches WHERE id=?", (row["id"],))
        _resolve_march(row, notify)

    c.commit()

# ---------------------------------------------------------------------------
# Походы
# ---------------------------------------------------------------------------
def march_speed(units, user):
    """Скорость похода = скорость самого медленного юнита с бонусами."""
    sp = min(G.ALL_UNITS[u]["speed"] for u in units)
    sp *= 1.0 + 0.06 * user["gen_logistics"]
    if has_active_artifact(user["id"], "bat"):
        sp *= 1.15
    return sp

def travel_seconds(x1, y1, x2, y2, speed):
    dist = math.hypot(x2 - x1, y2 - y1)
    return max(5, dist * G.MARCH_CELL_SECONDS * 10 / speed / G.SPEED)

def has_active_artifact(uid, aid):
    r = db.conn().execute("SELECT 1 FROM artifacts WHERE user_id=? AND aid=? AND active=1", (uid, aid)).fetchone()
    return r is not None

def send_march(kind, from_cid, to_x, to_y, units, cargo=None, to_cid=None, meta=None):
    c = db.conn()
    castle = get_castle(from_cid)
    user = get_user(castle["user_id"])
    for unit, n in units.items():
        row = c.execute("SELECT count FROM army WHERE castle_id=? AND unit=?", (from_cid, unit)).fetchone()
        if not row or row["count"] < n or n <= 0:
            return None, "Недостаточно войск"
    if meta and meta.get("general"):
        if user["wounded_until"] > time.time():
            return None, "Генерал ранен и не может вести войска"
        if c.execute("SELECT 1 FROM marches WHERE owner_id=? AND meta LIKE '%\"general\": true%'",
                     (user["id"],)).fetchone():
            return None, "Генерал уже в походе"
    for unit, n in units.items():
        c.execute("UPDATE army SET count=count-? WHERE castle_id=? AND unit=?", (n, from_cid, unit))
    sp = march_speed(units, user)
    eta = time.time() + travel_seconds(castle["x"], castle["y"], to_x, to_y, sp)
    cur = c.execute(
        "INSERT INTO marches(kind, from_castle, to_castle, to_x, to_y, units, cargo, meta, arrive_at, owner_id) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (kind, from_cid, to_cid, to_x, to_y, json.dumps(units), json.dumps(cargo or {}),
         json.dumps(meta or {}), eta, user["id"]))
    c.commit()
    return cur.lastrowid, None

def _return_march(row, units, cargo, notify):
    """Отправляет выживших домой."""
    if not units:
        return
    c = db.conn()
    home = get_castle(row["from_castle"])
    if not home:
        return
    user = get_user(row["owner_id"])
    sp = march_speed(units, user)
    eta = time.time() + travel_seconds(row["to_x"], row["to_y"], home["x"], home["y"], sp)
    c.execute("INSERT INTO marches(kind, from_castle, to_castle, to_x, to_y, units, cargo, arrive_at, owner_id) "
              "VALUES('return',?,?,?,?,?,?,?,?)",
              (row["from_castle"], None, home["x"], home["y"],
               json.dumps(units), json.dumps(cargo), eta, row["owner_id"]))

def _resolve_march(row, notify):
    units = json.loads(row["units"])
    cargo = json.loads(row["cargo"])
    kind = row["kind"]
    if kind == "return":
        home = get_castle(row["from_castle"])
        if not home:
            return
        for unit, n in units.items():
            add_units(row["from_castle"], unit, n)
        if cargo:
            castle = update_castle(row["from_castle"])
            cap = castle_capacity(row["from_castle"])
            db.conn().execute(
                "UPDATE castles SET wood=MIN(?, wood+?), stone=MIN(?, stone+?), "
                "iron=MIN(?, iron+?), food=MIN(?, food+?) WHERE id=?",
                (cap, cargo.get("wood", 0), cap, cargo.get("stone", 0),
                 cap, cargo.get("iron", 0), cap, cargo.get("food", 0), row["from_castle"]))
        notify(row["owner_id"], {"t": "march_home", "text": "Армия вернулась домой",
                                 "units": units, "cargo": cargo})
    elif kind in ("attack", "raid"):
        _resolve_battle(row, units, notify)
    elif kind == "spy":
        _resolve_spy(row, units, notify)
    elif kind == "support":
        target = get_castle(row["to_castle"])
        if target:
            for unit, n in units.items():
                add_units(row["to_castle"], unit, n)
            notify(target["user_id"], {"t": "support", "text": "Прибыло подкрепление", "units": units})
            add_report(row["owner_id"], "system", "Подкрепление доставлено",
                       {"castle": target["name"], "units": units})
        else:
            _return_march(row, units, {}, notify)
    elif kind == "trade":
        target = get_castle(row["to_castle"])
        if target:
            update_castle(row["to_castle"])
            cap = castle_capacity(row["to_castle"])
            db.conn().execute(
                "UPDATE castles SET wood=MIN(?, wood+?), stone=MIN(?, stone+?), "
                "iron=MIN(?, iron+?), food=MIN(?, food+?) WHERE id=?",
                (cap, cargo.get("wood", 0), cap, cargo.get("stone", 0),
                 cap, cargo.get("iron", 0), cap, cargo.get("food", 0), row["to_castle"]))
            notify(target["user_id"], {"t": "trade_in", "text": "Караван привёз ресурсы", "cargo": cargo})
            add_report(target["user_id"], "trade", "Прибыл караван",
                       {"from": get_user(row["owner_id"])["name"], "cargo": cargo})
        _return_march(row, units, {}, notify)
    elif kind == "expedition":
        _resolve_expedition(row, units, notify)
    elif kind == "settle":
        _resolve_settle(row, units, notify)

# ---------------------------------------------------------------------------
# Боевое ядро — чистая математика без БД, тестируется отдельно.
#
# Бой идёт G.BATTLE_ROUNDS раундов. Сила стороны = сумма по отрядам
# (атака+1.1*магия) * количество * (1 + контр-бонусы против состава врага).
# Стены множат оборону, осадные юниты ломают стены каждый раунд, стойки и
# тактики смещают баланс силы и потерь, удача добавляет ±10% на раунд.
# ---------------------------------------------------------------------------
def unit_power(uid, side):
    u = G.ALL_UNITS[uid]
    return (u["attack"] + u["matk"] * 1.1) if side == "att" else (u["defense"] + u["mdef"] * 1.1)

def class_shares(units):
    """Доли классов в армии, взвешенные по населению (крупный юнит весит больше)."""
    shares, total = {}, 0
    for uid, n in units.items():
        u = G.ALL_UNITS[uid]
        w = u["pop"] * n
        shares[u["cls"]] = shares.get(u["cls"], 0) + w
        total += w
    return {c: v / total for c, v in shares.items()} if total else {}

def group_power(units, side, enemy_units):
    """Сила армии с учётом контр-классов против конкретного состава врага."""
    enemy = class_shares(enemy_units)
    p = 0.0
    for uid, n in units.items():
        u = G.ALL_UNITS[uid]
        bonus = 0.0
        for ecls, share in enemy.items():
            bonus += share * G.CLASS_BONUS.get((u["cls"], ecls), 0.0)
            bonus += share * u.get("anti", {}).get(ecls, 0.0)
        p += unit_power(uid, side) * n * (1.0 + bonus)
    return p

def army_siege_power(units):
    return sum(G.ALL_UNITS[u].get("siege_power", 0) * n for u, n in units.items())

def _take_losses(units, frac):
    """Снимает долю frac с каждого отряда (округление к ближайшему, не ниже гибели всех)."""
    frac = max(0.0, min(1.0, frac))
    alive, dead = {}, {}
    for uid, n in units.items():
        d = min(n, int(round(n * frac)))
        if n - d > 0:
            alive[uid] = n - d
        if d > 0:
            dead[uid] = d
    return alive, dead

def battle_core(att_units, def_units, ctx, rnd=None):
    """Разыгрывает бой. ctx:
      att_k / def_k   — сводные множители сторон (науки, генерал, артефакты...)
      wall            — уровень стены
      stance          — стойка обороны (ключ G.STANCES)
      formation       — тактика атакующего (ключ G.FORMATIONS)
      kind            — attack | raid (набег ломает стены вполсилы)
      att_loss_k / def_loss_k — модификаторы потерь (вампирья кровь, культ войны)
    Возвращает dict: win, att_alive/att_dead, def_alive/def_dead, wall_after,
    rounds (детали по раундам), hidden (спрятанная стойкой армия).
    """
    rnd = rnd or random
    form = G.FORMATIONS.get(ctx.get("formation") or "balance", G.FORMATIONS["balance"])
    stance = G.STANCES.get(ctx.get("stance") or "wall", G.STANCES["wall"])
    wall = float(ctx.get("wall", 0))
    att = dict(att_units)
    dfn = dict(def_units)

    hidden = {}
    if stance["hide"] > 0:
        for uid, n in list(dfn.items()):
            h = int(n * stance["hide"])
            if h:
                hidden[uid] = h
                dfn[uid] = n - h
                if dfn[uid] <= 0:
                    del dfn[uid]

    att_dead_total, def_dead_total = {}, {}
    rounds = []
    last_pa = last_pd = 0.0
    for rno in range(1, G.BATTLE_ROUNDS + 1):
        if not att:
            break
        luck_a = 1.0 + rnd.uniform(-G.LUCK, G.LUCK)
        luck_d = 1.0 + rnd.uniform(-G.LUCK, G.LUCK)

        # осада работает первой: тараны и катапульты ломают стену до сшибки
        # (в набеге — вполсилы: цель добыча, а не разрушение)
        sp = army_siege_power(att) * (1.0 if ctx.get("kind") == "attack" else 0.5)
        wall_before = wall
        wall = max(0.0, wall - sp * G.SIEGE_WALL_PER_POWER)

        wall_mult = 1.0 + 0.05 * wall * stance["wall_k"]
        pa = group_power(att, "att", dfn) * form["atk"] * ctx.get("att_k", 1.0) * luck_a
        pd = (group_power(dfn, "def", att) * stance["def_k"] * ctx.get("def_k", 1.0)
              * wall_mult * luck_d) if dfn else 0.0
        last_pa, last_pd = pa, pd

        if not dfn:
            rounds.append({"r": rno, "pa": int(pa), "pd": 0, "att_loss": {}, "def_loss": {},
                           "wall": round(wall, 1)})
            break
        total = pa + pd + 1e-9
        def_frac = G.ROUND_LOSS * 2 * (pa / total)
        att_frac = G.ROUND_LOSS * 2 * (pd / total) * form["loss"] * ctx.get("att_loss_k", 1.0)
        def_frac *= ctx.get("def_loss_k", 1.0)
        att, a_dead = _take_losses(att, att_frac)
        dfn, d_dead = _take_losses(dfn, def_frac)
        for u, n in a_dead.items():
            att_dead_total[u] = att_dead_total.get(u, 0) + n
        for u, n in d_dead.items():
            def_dead_total[u] = def_dead_total.get(u, 0) + n
        rounds.append({"r": rno, "pa": int(pa), "pd": int(pd),
                       "att_loss": a_dead, "def_loss": d_dead,
                       "wall": round(wall, 1), "wall_broken": round(wall_before - wall, 1)})
        if not att or not dfn:
            break

    win = bool(att) and (not dfn or last_pa > last_pd)
    # спрятанные выходят из тайника
    def_alive = dict(dfn)
    for uid, n in hidden.items():
        def_alive[uid] = def_alive.get(uid, 0) + n
    return {"win": win, "att_alive": att, "att_dead": att_dead_total,
            "def_alive": def_alive, "def_dead": def_dead_total,
            "wall_after": wall, "rounds": rounds, "hidden": hidden}

# ---------------------------------------------------------------------------
# Сводные множители сторон: науки, генерал (в т.ч. лично в походе), артефакты,
# религия, мораль «защиты слабых».
# ---------------------------------------------------------------------------
def side_multiplier(user, side, with_general=False):
    war = science_level(user["id"], "warfare")
    glvl = G.general_level(user["gen_xp"])
    wounded = user["wounded_until"] > time.time()
    k = 1.0 + 0.02 * war
    if not wounded:
        k += (G.GENERAL_ATK_PER_LVL if side == "att" else G.GENERAL_DEF_PER_LVL) * glvl
        if side == "att":
            k += 0.04 * user["gen_assault"] * (1.5 if with_general else 1.0)
        else:
            k += 0.04 * user["gen_shield"]
    if side == "att":
        if has_active_artifact(user["id"], "dragon"):
            k += 0.10
        if user["religion"] == "war":
            k += 0.05
        if user["religion"] == "moon":
            k += 0.04
    else:
        if has_active_artifact(user["id"], "spider"):
            k += 0.10
    return k

def loss_multiplier(user):
    k = 1.0
    if has_active_artifact(user["id"], "vampire"):
        k -= 0.10
    if user["religion"] == "war":
        k += 0.05
    return k

def alliances_at_war(aid1, aid2):
    if not aid1 or not aid2:
        return False
    a, b = sorted([aid1, aid2])
    r = db.conn().execute("SELECT status FROM ally_relations WHERE a=? AND b=?", (a, b)).fetchone()
    return bool(r and r["status"] == "war")

def alliances_nap(aid1, aid2):
    if not aid1 or not aid2:
        return False
    a, b = sorted([aid1, aid2])
    r = db.conn().execute("SELECT status FROM ally_relations WHERE a=? AND b=?", (a, b)).fetchone()
    return bool(r and r["status"] == "nap")

def _grant_xp(uid, xp):
    c = db.conn()
    phi = 1.0 + 0.05 * science_level(uid, "philosophy")
    c.execute("UPDATE users SET gen_xp=gen_xp+? WHERE id=?", (int(xp * phi), uid))
    u = get_user(uid)
    lvl = G.general_level(u["gen_xp"])
    spent = u["gen_assault"] + u["gen_shield"] + u["gen_logistics"] + u["gen_plunder"]
    c.execute("UPDATE users SET gen_skill_points=? WHERE id=?", (max(0, lvl - spent), uid))

def _resolve_battle(row, att_units, notify):
    c = db.conn()
    attacker = get_user(row["owner_id"])
    target = get_castle(row["to_castle"])
    if not target:
        # цель исчезла — возможно это руины
        if _try_npc_battle(row, att_units, notify):
            return
        _return_march(row, att_units, {}, notify)
        return
    meta = json.loads(row["meta"] or "{}")
    with_general = bool(meta.get("general"))
    defender = get_user(target["user_id"])
    update_castle(target["id"])
    def_units = castle_army(target["id"])
    wall = building_level(target["id"], "fence")

    att_k = side_multiplier(attacker, "att", with_general)
    def_k = side_multiplier(defender, "def")
    # мораль: заведомо слабый защитник дерётся отчаяннее
    apts, dpts = user_points(attacker["id"]), user_points(defender["id"])
    weak_target = dpts * 3 < apts
    if weak_target:
        def_k *= 1.0 + G.MORALE_BONUS
    ctx = {
        "att_k": att_k, "def_k": def_k, "wall": wall,
        "stance": target["stance"], "formation": meta.get("formation"),
        "kind": row["kind"],
        "att_loss_k": loss_multiplier(attacker), "def_loss_k": loss_multiplier(defender),
    }
    if defender["religion"] == "earth":
        ctx["wall"] = wall * 1.15
    res = battle_core(att_units, def_units, ctx)
    win = res["win"]

    # применяем потери обороны и урон стенам
    for unit in def_units:
        c.execute("UPDATE army SET count=? WHERE castle_id=? AND unit=?",
                  (res["def_alive"].get(unit, 0), target["id"], unit))
    wall_lost = wall - int(res["wall_after"])
    if wall_lost > 0:
        guard = building_level(target["id"], "stonecut")
        wall_lost = max(0, wall_lost - (1 if random.random() < 0.15 * guard else 0))
        if wall_lost > 0:
            c.execute("UPDATE buildings SET level=MAX(0, level-?) WHERE castle_id=? AND bid='fence'",
                      (wall_lost, target["id"]))

    loot = {}
    destroyed = None
    if win and res["att_alive"]:
        carry = sum(G.ALL_UNITS[u]["carry"] * n for u, n in res["att_alive"].items())
        carry = int(carry * (1.0 + 0.08 * attacker["gen_plunder"]))
        hide = G.hide_capacity(building_level(target["id"], "secret"))
        tgt = get_castle(target["id"])
        avail = {r_: max(0.0, tgt[r_] - hide / 4.0) for r_ in G.RESOURCES}
        total = sum(avail.values())
        if total > 0:
            k = min(1.0, carry / total)
            loot = {r_: int(avail[r_] * k) for r_ in G.RESOURCES}
            c.execute("UPDATE castles SET wood=wood-?, stone=stone-?, iron=iron-?, food=food-? WHERE id=?",
                      (loot["wood"], loot["stone"], loot["iron"], loot["food"], target["id"]))
        if row["kind"] == "attack":
            # штурм рушит здания: базовый шанс + осадная мощь, каменотес защищает
            guard = building_level(target["id"], "stonecut")
            chance = min(0.95, 0.5 + army_siege_power(att_units) / 100.0) - 0.1 * guard
            if random.random() < chance:
                bl = [b for b in castle_buildings(target["id"]).values()
                      if b["level"] > 0 and b["bid"] != "fence"]
                if bl:
                    b = random.choice(bl)
                    dmg = 1 + int(army_siege_power(att_units) / 60)
                    c.execute("UPDATE buildings SET level=MAX(0, level-?) WHERE castle_id=? AND layer=? AND slot=?",
                              (dmg, target["id"], b["layer"], b["slot"]))
                    destroyed = {"name": G.BUILDINGS[b["bid"]]["name"], "levels": min(dmg, b["level"])}

    # опыт: за убитых врагов + исход; на войне альянсов больше; по слабым меньше
    at_war = alliances_at_war(attacker["alliance_id"], defender["alliance_id"])
    xp_a = int(sum(G.ALL_UNITS[u]["pop"] * n for u, n in res["def_dead"].items()) * 8) + (25 if win else 5)
    xp_d = int(sum(G.ALL_UNITS[u]["pop"] * n for u, n in res["att_dead"].items()) * 8) + (5 if win else 25)
    if with_general:
        xp_a = int(xp_a * G.GENERAL_MARCH_XP)
    if at_war:
        xp_a = int(xp_a * 1.25)
        xp_d = int(xp_d * 1.25)
    if weak_target:
        xp_a = xp_a // 3
    c.execute("UPDATE users SET wins=wins+?, losses=losses+?, raided=raided+? WHERE id=?",
              (1 if win else 0, 0 if win else 1, sum(loot.values()), attacker["id"]))
    c.execute("UPDATE users SET wins=wins+?, losses=losses+? WHERE id=?",
              (0 if win else 1, 1 if win else 0, defender["id"]))
    _grant_xp(attacker["id"], xp_a)
    _grant_xp(defender["id"], xp_d)

    # разгром с генералом во главе — ранение
    wounded = False
    sent = sum(att_units.values())
    lost = sum(res["att_dead"].values())
    if with_general and not win and sent and lost / sent > 0.7:
        c.execute("UPDATE users SET wounded_until=? WHERE id=?",
                  (time.time() + G.GENERAL_WOUND_HOURS * 3600, attacker["id"]))
        wounded = True

    report = {
        "attacker": attacker["name"], "defender": defender["name"], "castle": target["name"],
        "x": target["x"], "y": target["y"], "win": win, "kind": row["kind"],
        "formation": meta.get("formation") or "balance", "stance": target["stance"],
        "with_general": with_general, "general_wounded": wounded,
        "att_units": att_units, "att_dead": res["att_dead"],
        "def_units": def_units, "def_dead": res["def_dead"],
        "hidden": sum(res["hidden"].values()),
        "wall_before": wall, "wall_after": int(res["wall_after"]),
        "destroyed": destroyed, "rounds": res["rounds"],
        "loot": loot, "xp": xp_a, "at_war": at_war, "morale": weak_target,
    }
    add_report(attacker["id"], "battle",
               ("Победа" if win else "Поражение") + f" у {target['name']}", report)
    add_report(defender["id"], "battle",
               ("Замок разграблен" if win else "Атака отбита") + f" ({attacker['name']})", report)
    notify(attacker["id"], {"t": "battle", "win": win, "text": "Бой завершён — смотрите отчёт"})
    notify(defender["id"], {"t": "battle", "win": not win, "text": f"На {target['name']} напали!"})

    scale = sum(sum(d.values()) for d in (res["att_dead"], res["def_dead"]))
    if scale >= (10 if at_war else 20):
        c.execute("INSERT INTO hall_of_fame(kind, title, body, score, created) VALUES(?,?,?,?,?)",
                  ("battle", f"{attacker['name']} против {defender['name']}" + (" (война альянсов)" if at_war else ""),
                   json.dumps(report, ensure_ascii=False), scale, time.time()))

    _return_march(row, res["att_alive"], loot, notify)

# ---------------------------------------------------------------------------
# Руины: нейтральные гарнизоны, добыча, шанс артефакта, респаун.
# ---------------------------------------------------------------------------
def _try_npc_battle(row, att_units, notify):
    c = db.conn()
    cell = c.execute("SELECT * FROM world_cells WHERE x=? AND y=?",
                     (row["to_x"], row["to_y"])).fetchone()
    if not cell or not cell["npc"]:
        return False
    npc = json.loads(cell["npc"])
    attacker = get_user(row["owner_id"])
    now = time.time()
    if npc.get("respawn_at", 0) > now:
        add_report(attacker["id"], "battle", "Руины пусты",
                   {"text": "Руины уже разграблены. Сокровища вернутся позже."})
        _return_march(row, att_units, {}, notify)
        return True
    level = npc.get("level", 1)
    info = G.NPC_LEVELS[min(5, max(1, level))]
    ctx = {"att_k": side_multiplier(attacker, "att", bool(json.loads(row["meta"] or "{}").get("general"))),
           "def_k": 1.0, "wall": level, "stance": "wall", "formation": None,
           "kind": row["kind"], "att_loss_k": loss_multiplier(attacker), "def_loss_k": 1.0}
    res = battle_core(att_units, dict(info["guards"]), ctx)
    loot, artifact = {}, None
    if res["win"]:
        carry = sum(G.ALL_UNITS[u]["carry"] * n for u, n in res["att_alive"].items())
        carry = int(carry * (1.0 + 0.08 * attacker["gen_plunder"]))
        per = min(info["loot"], carry) // 4
        loot = {r_: per for r_ in G.RESOURCES}
        if random.random() < info["artifact"]:
            artifact = random.choice(list(G.ARTIFACTS.keys()))
            c.execute("INSERT INTO artifacts(user_id, aid) VALUES(?,?)", (attacker["id"], artifact))
        npc["respawn_at"] = now + G.NPC_RESPAWN_HOURS * 3600 / G.SPEED
        c.execute("UPDATE world_cells SET npc=? WHERE x=? AND y=?",
                  (json.dumps(npc), row["to_x"], row["to_y"]))
        c.execute("UPDATE users SET npc_wins=npc_wins+1, raided=raided+? WHERE id=?",
                  (sum(loot.values()), attacker["id"]))
    xp = int(sum(G.ALL_UNITS[u]["pop"] * n for u, n in res["def_dead"].items()) * 6) + (15 if res["win"] else 3)
    _grant_xp(attacker["id"], xp)
    report = {
        "attacker": attacker["name"], "defender": f"Руины (ур.{level})",
        "castle": f"Руины ({row['to_x']}, {row['to_y']})", "npc": True,
        "win": res["win"], "kind": row["kind"],
        "att_units": att_units, "att_dead": res["att_dead"],
        "def_units": info["guards"], "def_dead": res["def_dead"],
        "rounds": res["rounds"], "loot": loot, "xp": xp,
        "artifact": G.ARTIFACTS[artifact]["name"] if artifact else None,
    }
    add_report(attacker["id"], "battle",
               ("Руины разграблены" if res["win"] else "Стражи руин отбились") +
               f" ({row['to_x']}, {row['to_y']})", report)
    notify(attacker["id"], {"t": "battle", "win": res["win"],
                            "text": "Руины: бой завершён" + (" — найден артефакт!" if artifact else "")})
    _return_march(row, res["att_alive"], loot, notify)
    return True

def _resolve_spy(row, units, notify):
    attacker = get_user(row["owner_id"])
    target = get_castle(row["to_castle"])
    if not target:
        _return_march(row, units, {}, notify)
        return
    defender = get_user(target["user_id"])
    update_castle(target["id"])
    scouts = sum(n for u, n in units.items() if G.ALL_UNITS[u].get("spy"))
    tower = building_level(target["id"], "guardtower")
    caught = random.random() < min(0.9, 0.12 * tower)
    if caught:
        alive, dead = apply_losses(units, 0.6, attacker)
        add_report(attacker["id"], "spy", f"Разведка у {target['name']} провалена",
                   {"castle": target["name"], "dead": dead})
        add_report(defender["id"], "spy", "Поймали вражеских лазутчиков",
                   {"from": attacker["name"], "dead": dead})
        _return_march(row, alive, {}, notify)
    else:
        tgt = get_castle(target["id"])
        info = {
            "castle": target["name"], "owner": defender["name"],
            "res": {r: int(tgt[r]) for r in G.RESOURCES},
            "army": castle_army(target["id"]) if scouts >= 3 else "нужно 3+ разведчиков",
            "wall": building_level(target["id"], "fence"),
        }
        add_report(attacker["id"], "spy", f"Разведка {target['name']}", info)
        if tower >= 5:
            add_report(defender["id"], "spy", "Замечены чужие разведчики",
                       {"from": attacker["name"]})
        _return_march(row, units, {}, notify)
    notify(attacker["id"], {"t": "spy", "text": "Разведка вернулась — смотрите отчёт"})

def _resolve_expedition(row, units, notify):
    c = db.conn()
    user = get_user(row["owner_id"])
    found = None
    if random.random() < G.EXPEDITION_FIND + 0.02 * sum(units.values()):
        found = random.choice(list(G.ARTIFACTS.keys()))
        c.execute("INSERT INTO artifacts(user_id, aid) VALUES(?,?)", (user["id"], found))
    bonus = {}
    if random.random() < 0.5:
        res = random.choice(G.RESOURCES)
        bonus = {res: random.randint(50, 400)}
    add_report(user["id"], "expedition", "Экспедиция вернулась",
               {"artifact": G.ARTIFACTS[found]["name"] if found else None, "resources": bonus})
    notify(user["id"], {"t": "expedition",
                        "text": "Экспедиция вернулась" + (" — найден артефакт!" if found else "")})
    _return_march(row, units, bonus, notify)

def _resolve_settle(row, units, notify):
    c = db.conn()
    user = get_user(row["owner_id"])
    x, y = row["to_x"], row["to_y"]
    cell = c.execute("SELECT * FROM world_cells WHERE x=? AND y=?", (x, y)).fetchone()
    busy = c.execute("SELECT 1 FROM castles WHERE x=? AND y=?", (x, y)).fetchone()
    if busy or not cell or cell["terrain"] not in ("grass",):
        add_report(user["id"], "system", "Поселение не удалось",
                   {"reason": "Клетка занята или непригодна"})
        _return_march(row, units, {}, notify)
        return
    n = c.execute("SELECT COUNT(*) AS n FROM castles WHERE user_id=?", (user["id"],)).fetchone()["n"]
    c.execute("INSERT INTO castles(user_id, name, x, y, is_capital, wood, stone, iron, food, last_update) "
              "VALUES(?,?,?,?,0,300,300,200,200,?)",
              (user["id"], f"{user['name']}-{n+1}", x, y, time.time()))
    add_report(user["id"], "system", "Основан новый замок", {"x": x, "y": y})
    notify(user["id"], {"t": "settled", "x": x, "y": y, "text": "Основан новый замок!"})

# ---------------------------------------------------------------------------
# Генерация мира
# ---------------------------------------------------------------------------
def ensure_world():
    c = db.conn()
    n = c.execute("SELECT COUNT(*) AS n FROM world_cells").fetchone()["n"]
    if n:
        return
    rnd = random.Random(20260705)
    c.execute("BEGIN")
    for y in range(G.WORLD_H):
        for x in range(G.WORLD_W):
            v = rnd.random()
            if v < 0.06:
                t = "water"
            elif v < 0.14:
                t = "wood"
            elif v < 0.19:
                t = "stone"
            elif v < 0.23:
                t = "mount"
            else:
                t = "grass"
            npc = None
            if t == "grass" and rnd.random() < 0.025:
                # уровень руин растёт к центру мира — новичкам по краям легче
                cx, cy = G.WORLD_W / 2, G.WORLD_H / 2
                depth = 1.0 - (abs(x - cx) / cx + abs(y - cy) / cy) / 2
                level = max(1, min(5, 1 + int(depth * 4.6)))
                npc = json.dumps({"kind": "ruins", "level": level, "respawn_at": 0})
            c.execute("INSERT INTO world_cells(x, y, terrain, npc) VALUES(?,?,?,?)", (x, y, t, npc))
    c.execute("COMMIT")

def find_free_spot():
    c = db.conn()
    rnd = random.Random()
    for _ in range(500):
        x = rnd.randint(3, G.WORLD_W - 4)
        y = rnd.randint(3, G.WORLD_H - 4)
        cell = c.execute("SELECT terrain FROM world_cells WHERE x=? AND y=?", (x, y)).fetchone()
        if cell and cell["terrain"] == "grass":
            if not c.execute("SELECT 1 FROM castles WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ?",
                             (x - 2, x + 2, y - 2, y + 2)).fetchone():
                return x, y
    raise RuntimeError("Мир переполнен")

def create_castle_for(uid, name):
    x, y = find_free_spot()
    c = db.conn()
    cur = c.execute(
        "INSERT INTO castles(user_id, name, x, y, is_capital, wood, stone, iron, food, last_update) "
        "VALUES(?,?,?,?,1,500,500,400,400,?)", (uid, name, x, y, time.time()))
    cid = cur.lastrowid
    start = [("castle", 40, "townhall", 1), ("castle", 30, "storage", 1),
             ("castle", 20, "woodcutter", 1), ("castle", 22, "mason", 1),
             ("castle", 24, "garden", 1), ("castle", 12, "hut", 1)]
    for layer, slot, bid, lvl in start:
        c.execute("INSERT INTO buildings(castle_id, layer, slot, bid, level) VALUES(?,?,?,?,?)",
                  (cid, layer, slot, bid, lvl))
    c.commit()
    return cid

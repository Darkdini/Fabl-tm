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
# Тик: завершение очередей и походов
# ---------------------------------------------------------------------------
def tick(notify):
    """Продвигает мир. notify(user_id, msg) — пуш подключённым игрокам."""
    c = db.conn()
    now = time.time()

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

def send_march(kind, from_cid, to_x, to_y, units, cargo=None, to_cid=None):
    c = db.conn()
    castle = get_castle(from_cid)
    user = get_user(castle["user_id"])
    for unit, n in units.items():
        row = c.execute("SELECT count FROM army WHERE castle_id=? AND unit=?", (from_cid, unit)).fetchone()
        if not row or row["count"] < n or n <= 0:
            return None, "Недостаточно войск"
    for unit, n in units.items():
        c.execute("UPDATE army SET count=count-? WHERE castle_id=? AND unit=?", (n, from_cid, unit))
    sp = march_speed(units, user)
    eta = time.time() + travel_seconds(castle["x"], castle["y"], to_x, to_y, sp)
    cur = c.execute(
        "INSERT INTO marches(kind, from_castle, to_castle, to_x, to_y, units, cargo, arrive_at, owner_id) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (kind, from_cid, to_cid, to_x, to_y, json.dumps(units), json.dumps(cargo or {}), eta, user["id"]))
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
# Бой
# ---------------------------------------------------------------------------
def army_power(units, user, side, wall_lvl=0, religion=None):
    """(физ.сила, маг.сила) армии с бонусами генерала, наук, артефактов, стен."""
    war = science_level(user["id"], "warfare")
    glvl = G.general_level(user["gen_xp"])
    phys = mag = 0.0
    for unit, n in units.items():
        u = G.ALL_UNITS[unit]
        if side == "att":
            phys += u["attack"] * n
            mag += u["matk"] * n
        else:
            phys += u["defense"] * n
            mag += u["mdef"] * n
    k = 1.0 + 0.02 * war + (G.GENERAL_ATK_PER_LVL if side == "att" else G.GENERAL_DEF_PER_LVL) * glvl
    if side == "att":
        k += 0.04 * user["gen_assault"]
        if has_active_artifact(user["id"], "dragon"):
            k += 0.10
        if religion == "war":
            k += 0.05
        if religion == "moon":
            mag *= 1.10
    else:
        k += 0.04 * user["gen_shield"]
        if has_active_artifact(user["id"], "spider"):
            k += 0.10
        wall_bonus = 0.05 * wall_lvl
        if religion == "earth":
            wall_bonus *= 1.15
        k += wall_bonus
    return phys * k, mag * k

def apply_losses(units, ratio, user):
    """Убивает долю ratio армии; возвращает (выжившие, погибшие)."""
    if has_active_artifact(user["id"], "vampire"):
        ratio = max(0.0, ratio - 0.10)
    if user["religion"] == "war":
        ratio = min(1.0, ratio + 0.05)
    alive, dead = {}, {}
    for unit, n in units.items():
        d = int(round(n * ratio))
        d = min(n, d)
        if n - d > 0:
            alive[unit] = n - d
        if d > 0:
            dead[unit] = d
    return alive, dead

def _resolve_battle(row, att_units, notify):
    c = db.conn()
    attacker = get_user(row["owner_id"])
    target = get_castle(row["to_castle"])
    if not target:
        _return_march(row, att_units, {}, notify)
        return
    defender = get_user(target["user_id"])
    update_castle(target["id"])
    def_units = castle_army(target["id"])
    wall = building_level(target["id"], "fence")

    a_phys, a_mag = army_power(att_units, attacker, "att", religion=attacker["religion"])
    d_phys, d_mag = army_power(def_units, defender, "def", wall_lvl=wall, religion=defender["religion"]) if def_units else (wall * 40.0, wall * 10.0)

    a_pow = a_phys + a_mag * 1.1
    d_pow = d_phys + d_mag * 1.1 + 1.0
    # Классика жанра: потери пропорциональны (сила противника / своя)^1.5
    r = a_pow / d_pow
    att_ratio = min(1.0, (1.0 / r) ** 1.5) if r > 0 else 1.0
    def_ratio = min(1.0, r ** 1.5)
    win = a_pow > d_pow

    att_alive, att_dead = apply_losses(att_units, att_ratio * (0.7 if win else 1.0), attacker)
    def_alive, def_dead = apply_losses(def_units, def_ratio * (1.0 if win else 0.7), defender)

    for unit in def_units:
        c.execute("UPDATE army SET count=? WHERE castle_id=? AND unit=?",
                  (def_alive.get(unit, 0), target["id"], unit))

    loot = {}
    if win and att_alive:
        carry = sum(G.ALL_UNITS[u]["carry"] * n for u, n in att_alive.items())
        carry = int(carry * (1.0 + 0.08 * attacker["gen_plunder"]))
        hide = G.hide_capacity(building_level(target["id"], "secret"))
        tgt = get_castle(target["id"])
        avail = {res: max(0.0, tgt[res] - hide / 4.0) for res in G.RESOURCES}
        total = sum(avail.values())
        if total > 0:
            k = min(1.0, carry / total)
            loot = {res: int(avail[res] * k) for res in G.RESOURCES}
            c.execute("UPDATE castles SET wood=wood-?, stone=stone-?, iron=iron-?, food=food-? WHERE id=?",
                      (loot["wood"], loot["stone"], loot["iron"], loot["food"], target["id"]))
        if row["kind"] == "attack":
            # штурм рушит случайное здание на уровень (каменотес защищает)
            guard = building_level(target["id"], "stonecut")
            if random.random() > 0.12 * guard:
                bl = [b for b in castle_buildings(target["id"]).values() if b["level"] > 0]
                if bl:
                    b = random.choice(bl)
                    c.execute("UPDATE buildings SET level=level-1 WHERE castle_id=? AND layer=? AND slot=?",
                              (target["id"], b["layer"], b["slot"]))

    xp_a = int(sum(G.ALL_UNITS[u]["pop"] * n for u, n in def_dead.items()) * 8) + (25 if win else 5)
    xp_d = int(sum(G.ALL_UNITS[u]["pop"] * n for u, n in att_dead.items()) * 8) + (5 if win else 25)
    phi_a = 1.0 + 0.05 * science_level(attacker["id"], "philosophy")
    phi_d = 1.0 + 0.05 * science_level(defender["id"], "philosophy")
    c.execute("UPDATE users SET gen_xp=gen_xp+?, wins=wins+?, losses=losses+?, raided=raided+? WHERE id=?",
              (int(xp_a * phi_a), 1 if win else 0, 0 if win else 1, sum(loot.values()), attacker["id"]))
    c.execute("UPDATE users SET gen_xp=gen_xp+?, wins=wins+?, losses=losses+? WHERE id=?",
              (int(xp_d * phi_d), 0 if win else 1, 1 if win else 0, defender["id"]))
    for uid in (attacker["id"], defender["id"]):
        u = get_user(uid)
        lvl = G.general_level(u["gen_xp"])
        spent = u["gen_assault"] + u["gen_shield"] + u["gen_logistics"] + u["gen_plunder"]
        c.execute("UPDATE users SET gen_skill_points=? WHERE id=?", (max(0, lvl - spent), uid))

    report = {
        "attacker": attacker["name"], "defender": defender["name"], "castle": target["name"],
        "x": target["x"], "y": target["y"], "win": win, "kind": row["kind"],
        "att_units": att_units, "att_dead": att_dead,
        "def_units": def_units, "def_dead": def_dead,
        "loot": loot, "xp": xp_a,
    }
    add_report(attacker["id"], "battle",
               ("Победа" if win else "Поражение") + f" у {target['name']}", report)
    add_report(defender["id"], "battle",
               ("Замок разграблен" if win else "Атака отбита") + f" ({attacker['name']})", report)
    notify(attacker["id"], {"t": "battle", "win": win, "text": "Бой завершён — смотрите отчёт"})
    notify(defender["id"], {"t": "battle", "win": not win, "text": f"На {target['name']} напали!"})

    # Зал славы: крупные сражения
    scale = sum(sum(d.values()) for d in (att_dead, def_dead))
    if scale >= 20:
        c.execute("INSERT INTO hall_of_fame(kind, title, body, score, created) VALUES(?,?,?,?,?)",
                  ("battle", f"{attacker['name']} против {defender['name']}",
                   json.dumps(report, ensure_ascii=False), scale, time.time()))

    _return_march(row, att_alive, loot, notify)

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
            if t == "grass" and rnd.random() < 0.02:
                npc = json.dumps({"kind": "ruins",
                                  "res": {r: rnd.randint(100, 800) for r in G.RESOURCES}})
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

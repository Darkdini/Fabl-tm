# -*- coding: utf-8 -*-
"""Обработчики игрового протокола (JSON поверх WebSocket).

Запрос:  {"cmd": "...", "seq": 1, ...параметры}
Ответ:   {"seq": 1, "ok": true, ...данные} либо {"seq": 1, "ok": false, "error": "..."}
Пуши:    {"push": {...}} — события (чат, бои, завершённые стройки).
"""
import hashlib, hmac, json, random, re, time, secrets
import db
import engine as E
import game_data as G

NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё0-9_\- ]{3,16}$")
TAG_RE = re.compile(r"^[A-Za-zА-Яа-яЁё0-9]{2,5}$")

def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 60000).hex()

def _err(msg):
    return {"ok": False, "error": msg}

def _user_brief(u):
    return {"id": u["id"], "name": u["name"], "race": u["race"],
            "alliance_id": u["alliance_id"],
            "online": (time.time() - u["last_seen"]) < 120}

# ---------------------------------------------------------------------------
class Api:
    def __init__(self, hub):
        self.hub = hub   # hub.notify(uid, msg), hub.broadcast(channel_users, msg), hub.online_ids()

    # ---------------- авторизация ----------------
    def cmd_register(self, client, m):
        name = (m.get("name") or "").strip()
        password = m.get("password") or ""
        race = m.get("race")
        if not NAME_RE.match(name):
            return _err("Имя: 3-16 букв/цифр")
        if len(password) < 4:
            return _err("Пароль минимум 4 символа")
        if race not in G.RACES:
            return _err("Выберите расу")
        c = db.conn()
        if c.execute("SELECT 1 FROM users WHERE name=?", (name,)).fetchone():
            return _err("Имя занято")
        salt = secrets.token_hex(16)
        cur = c.execute(
            "INSERT INTO users(name, pass_hash, salt, race, created, last_seen) VALUES(?,?,?,?,?,?)",
            (name, _hash(password, salt), salt, race, time.time(), time.time()))
        uid = cur.lastrowid
        E.create_castle_for(uid, f"Замок {name}")
        E.add_report(uid, "system", "Добро пожаловать в Третий мир!",
                     {"text": "Отстройте ратушу, склад и добычу ресурсов. Первые 24 часа "
                              "вас защищает покровительство богов — никто не может напасть."})
        c.commit()
        return self._login_ok(client, uid)

    def cmd_login(self, client, m):
        c = db.conn()
        u = c.execute("SELECT * FROM users WHERE name=?", ((m.get("name") or "").strip(),)).fetchone()
        if not u or not hmac.compare_digest(u["pass_hash"], _hash(m.get("password") or "", u["salt"])):
            return _err("Неверное имя или пароль")
        if u["banned"]:
            return _err("Аккаунт заблокирован")
        return self._login_ok(client, u["id"])

    def cmd_token_login(self, client, m):
        c = db.conn()
        s = c.execute("SELECT * FROM sessions WHERE token=?", (m.get("token") or "",)).fetchone()
        if not s or time.time() - s["created"] > 30 * 86400:
            return _err("Сессия истекла")
        return self._login_ok(client, s["user_id"], token=s["token"])

    def _login_ok(self, client, uid, token=None):
        c = db.conn()
        if token is None:
            token = secrets.token_hex(24)
            c.execute("INSERT INTO sessions(token, user_id, created) VALUES(?,?,?)",
                      (token, uid, time.time()))
        c.execute("UPDATE users SET last_seen=? WHERE id=?", (time.time(), uid))
        c.commit()
        client.user_id = uid
        self.hub.register(client)
        daily = E.daily_bonus(uid)
        db.conn().commit()
        u = E.get_user(uid)
        return {"ok": True, "token": token, "me": self._me(u),
                "static": self._static_data(u), "daily": daily}

    def _static_data(self, u):
        """Справочники для клиента: здания, юниты расы, науки и т.д."""
        return {
            "buildings": {bid: {k: v for k, v in b.items()} for bid, b in G.BUILDINGS.items()},
            "units": G.units_for_race_full(u["race"]),
            "sciences": G.SCIENCES,
            "artifacts": G.ARTIFACTS,
            "religions": G.RELIGIONS,
            "races": G.RACES,
            "skills": G.GENERAL_SKILLS,
            "formations": G.FORMATIONS,
            "stances": G.STANCES,
            "npc_levels": {lvl: {"guards": v["guards"], "loot": v["loot"]}
                           for lvl, v in G.NPC_LEVELS.items()},
            "daily": G.DAILY_REWARDS,
            "world_w": G.WORLD_W, "world_h": G.WORLD_H,
            "castle_grid": G.CASTLE_GRID, "lands_grid": G.LANDS_GRID,
            "smiles": G.SMILES,
            "xp_levels": G.GENERAL_XP_LEVEL,
            "gold_finish_per_10min": G.GOLD_FINISH_PER_10MIN,
            "gold_rename": G.GOLD_RENAME,
            "merchant_rate": G.MERCHANT_RATE,
        }

    def _me(self, u):
        arts = [dict(r) for r in db.conn().execute(
            "SELECT id, aid, active FROM artifacts WHERE user_id=?", (u["id"],))]
        sci = {r["sid"]: r["level"] for r in db.conn().execute(
            "SELECT sid, level FROM sciences WHERE user_id=?", (u["id"],))}
        ally = None
        if u["alliance_id"]:
            a = db.conn().execute("SELECT * FROM alliances WHERE id=?", (u["alliance_id"],)).fetchone()
            if a:
                ally = {"id": a["id"], "name": a["name"], "tag": a["tag"], "rank": u["alliance_rank"]}
        return {
            "id": u["id"], "name": u["name"], "race": u["race"], "gold": u["gold"],
            "motto": u["motto"], "religion": u["religion"], "alliance": ally,
            "general": {
                "xp": u["gen_xp"], "level": G.general_level(u["gen_xp"]),
                "points": u["gen_skill_points"],
                "wounded_until": u["wounded_until"],
                "skills": {"assault": u["gen_assault"], "shield": u["gen_shield"],
                           "logistics": u["gen_logistics"], "plunder": u["gen_plunder"]},
            },
            "wins": u["wins"], "losses": u["losses"], "raided": u["raided"],
            "npc_wins": u["npc_wins"], "daily_streak": u["daily_streak"],
            "sciences": sci, "artifacts": arts,
            "points": E.user_points(u["id"]),
            "protected": (time.time() - u["created"]) < G.PROTECT_HOURS * 3600,
        }

    # ---------------- состояние ----------------
    def cmd_state(self, client, m):
        uid = client.user_id
        u = E.get_user(uid)
        castles = []
        for cs in E.user_castles(uid):
            cs = E.update_castle(cs["id"])
            used, cap = E.population(cs["id"])
            castles.append({
                "id": cs["id"], "name": cs["name"], "x": cs["x"], "y": cs["y"],
                "capital": bool(cs["is_capital"]), "stance": cs["stance"],
                "res": {r: int(cs[r]) for r in G.RESOURCES},
                "prod": {k: round(v, 1) for k, v in E.hourly_production(cs).items()},
                "cap": E.castle_capacity(cs["id"]),
                "pop": {"used": used, "cap": cap},
                "buildings": [
                    {"layer": b["layer"], "slot": b["slot"], "bid": b["bid"], "level": b["level"]}
                    for b in E.castle_buildings(cs["id"]).values()],
                "army": E.castle_army(cs["id"]),
                "build_queue": [dict(r) for r in db.conn().execute(
                    "SELECT id, layer, slot, bid, to_level, done_at FROM build_queue WHERE castle_id=?", (cs["id"],))],
                "train_queue": [dict(r) for r in db.conn().execute(
                    "SELECT id, unit, count, done_at FROM train_queue WHERE castle_id=?", (cs["id"],))],
            })
        marches = [dict(r) for r in db.conn().execute(
            "SELECT id, kind, from_castle, to_x, to_y, units, cargo, meta, arrive_at FROM marches "
            "WHERE owner_id=? ORDER BY arrive_at", (uid,))]
        for mm in marches:
            mm["units"] = json.loads(mm["units"]); mm["cargo"] = json.loads(mm["cargo"])
            mm["meta"] = json.loads(mm["meta"] or "{}")
        incoming = []
        my_cids = [cs["id"] for cs in E.user_castles(uid)]
        if my_cids:
            qmarks = ",".join("?" * len(my_cids))
            tower = max((E.building_level(cid, "guardtower") for cid in my_cids), default=0)
            for r in db.conn().execute(
                    f"SELECT id, kind, to_castle, arrive_at, units, owner_id FROM marches "
                    f"WHERE to_castle IN ({qmarks}) AND kind IN ('attack','raid') ORDER BY arrive_at", my_cids):
                inc = {"kind": r["kind"], "to_castle": r["to_castle"], "arrive_at": r["arrive_at"]}
                if tower >= 3:
                    inc["from"] = E.get_user(r["owner_id"])["name"]
                if tower >= 8:
                    inc["units"] = json.loads(r["units"])
                incoming.append(inc)
        sciq = [dict(r) for r in db.conn().execute(
            "SELECT id, sid, to_level, done_at FROM sci_queue WHERE user_id=?", (uid,))]
        unread = db.conn().execute(
            "SELECT (SELECT COUNT(*) FROM mail WHERE to_id=? AND unread=1 AND del_to=0) AS m, "
            "(SELECT COUNT(*) FROM reports WHERE user_id=? AND unread=1) AS r, "
            "(SELECT COUNT(*) FROM gifts WHERE to_id=? AND claimed=0) AS g", (uid, uid, uid)).fetchone()
        db.conn().execute("UPDATE users SET last_seen=? WHERE id=?", (time.time(), uid))
        db.conn().commit()
        return {"ok": True, "me": self._me(u), "castles": castles, "marches": marches,
                "incoming": incoming, "sci_queue": sciq, "now": time.time(),
                "unread": {"mail": unread["m"], "reports": unread["r"], "gifts": unread["g"]}}

    # ---------------- строительство ----------------
    def cmd_build(self, client, m):
        cid, layer, slot, bid = m.get("castle"), m.get("layer"), m.get("slot"), m.get("bid")
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        info = G.BUILDINGS.get(bid)
        if not info or layer not in ("castle", "lands"):
            return _err("Нет такого здания")
        if info["layer"] != layer:
            return _err("Здесь это здание строить нельзя")
        grid = G.CASTLE_GRID if layer == "castle" else G.LANDS_GRID
        if not isinstance(slot, int) or not (0 <= slot < grid * grid):
            return _err("Неверная площадка")
        c = db.conn()
        existing = c.execute("SELECT * FROM buildings WHERE castle_id=? AND layer=? AND slot=?",
                             (cid, layer, slot)).fetchone()
        queued = c.execute("SELECT 1 FROM build_queue WHERE castle_id=? AND layer=? AND slot=?",
                           (cid, layer, slot)).fetchone()
        if queued:
            return _err("Площадка уже строится")
        if existing and existing["bid"] != bid and existing["level"] > 0:
            return _err("Площадка занята другим зданием")
        to_level = (existing["level"] + 1) if existing else 1
        if to_level > info["max"]:
            return _err("Максимальный уровень")
        for req_bid, req_lvl in info["req"].items():
            if E.building_level(cid, req_bid) < req_lvl:
                return _err(f"Нужно: {G.BUILDINGS[req_bid]['name']} ур.{req_lvl}")
        qn = c.execute("SELECT COUNT(*) AS n FROM build_queue WHERE castle_id=?", (cid,)).fetchone()["n"]
        max_q = 1 + (1 if E.building_level(cid, "townhall") >= 10 else 0)
        if qn >= max_q:
            return _err("Очередь строительства занята")
        if to_level == 1:
            used, cap = E.population(cid)
            if used + info.get("pop", 0) > cap:
                return _err("Не хватает населения — постройте жильё")
        cost = G.build_cost(bid, to_level)
        if not E.spend(cid, cost):
            return _err("Не хватает ресурсов")
        u = E.get_user(client.user_id)
        t = G.build_time(bid, to_level, E.building_level(cid, "townhall"), u["race"],
                         E.science_level(u["id"], "engineer"))
        done = time.time() + t
        c.execute("INSERT INTO build_queue(castle_id, layer, slot, bid, to_level, done_at) VALUES(?,?,?,?,?,?)",
                  (cid, layer, slot, bid, to_level, done))
        c.commit()
        return {"ok": True, "done_at": done, "cost": cost}

    def cmd_demolish(self, client, m):
        cid, layer, slot = m.get("castle"), m.get("layer"), m.get("slot")
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        c = db.conn()
        b = c.execute("SELECT * FROM buildings WHERE castle_id=? AND layer=? AND slot=?",
                      (cid, layer, slot)).fetchone()
        if not b or b["level"] < 1:
            return _err("Здесь пусто")
        if b["bid"] == "townhall":
            return _err("Ратушу снести нельзя")
        c.execute("DELETE FROM buildings WHERE castle_id=? AND layer=? AND slot=?", (cid, layer, slot))
        c.commit()
        return {"ok": True}

    # ---------------- армия ----------------
    def cmd_train(self, client, m):
        cid, unit, count = m.get("castle"), m.get("unit"), int(m.get("count") or 0)
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        u = E.get_user(client.user_id)
        units = G.units_for_race_full(u["race"])
        info = units.get(unit)
        if not info or count < 1 or count > 500:
            return _err("Неверный юнит или количество")
        for req_bid, req_lvl in info["req"].items():
            if E.building_level(cid, req_bid) < req_lvl:
                return _err(f"Нужно: {G.BUILDINGS[req_bid]['name']} ур.{req_lvl}")
        used, cap = E.population(cid)
        if used + info["pop"] * count > cap:
            return _err("Не хватает населения")
        cost = G.train_cost(unit, count)
        if not E.spend(cid, cost):
            return _err("Не хватает ресурсов")
        t = G.train_time(unit, count, u["race"], E.building_level(cid, "barracks"))
        done = time.time() + t
        db.conn().execute("INSERT INTO train_queue(castle_id, unit, count, done_at) VALUES(?,?,?,?)",
                          (cid, unit, count, done))
        db.conn().commit()
        return {"ok": True, "done_at": done, "cost": cost}

    def cmd_disband(self, client, m):
        cid, unit, count = m.get("castle"), m.get("unit"), int(m.get("count") or 0)
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        c = db.conn()
        row = c.execute("SELECT count FROM army WHERE castle_id=? AND unit=?", (cid, unit)).fetchone()
        if not row or row["count"] < count or count < 1:
            return _err("Нет столько войск")
        c.execute("UPDATE army SET count=count-? WHERE castle_id=? AND unit=?", (count, cid, unit))
        c.commit()
        return {"ok": True}

    # ---------------- походы ----------------
    def cmd_march(self, client, m):
        kind = m.get("kind")
        if kind not in ("attack", "raid", "spy", "support", "trade", "expedition", "settle", "gift_res"):
            return _err("Неверный тип похода")
        cid = m.get("castle")
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        units = {u: int(n) for u, n in (m.get("units") or {}).items() if int(n) > 0}
        if not units:
            return _err("Выберите войска")
        u = E.get_user(client.user_id)
        race_units = G.units_for_race_full(u["race"])
        for un in units:
            if un not in race_units:
                return _err("Чужие юниты")
        meta = {}
        if m.get("formation") in G.FORMATIONS:
            meta["formation"] = m["formation"]
        if m.get("general"):
            meta["general"] = True

        if kind == "expedition":
            if E.building_level(cid, "expedition") < 1:
                return _err("Постройте Экспедицию")
            if not any(un == "archeolog" for un in units):
                return _err("Нужен хотя бы один археолог")
            dist = 6 + random.randint(0, 8)
            mid, err = E.send_march("expedition", cid, castle["x"] + dist, castle["y"], units)
            if err: return _err(err)
            db.conn().commit()
            return {"ok": True, "march": mid}

        if kind == "settle":
            x, y = int(m.get("x", -1)), int(m.get("y", -1))
            if units.get("settler", 0) < 3:
                return _err("Нужно 3 путешественника")
            mid, err = E.send_march("settle", cid, x, y, units)
            if err: return _err(err)
            db.conn().commit()
            return {"ok": True, "march": mid}

        # походы на замок или руины
        target = None
        if m.get("target_castle"):
            target = E.get_castle(m["target_castle"])
        elif m.get("x") is not None:
            target = db.conn().execute("SELECT * FROM castles WHERE x=? AND y=?",
                                       (int(m["x"]), int(m["y"]))).fetchone()
        if not target and kind in ("attack", "raid") and m.get("x") is not None:
            # руины — нейтральная цель без замка
            cell = db.conn().execute("SELECT * FROM world_cells WHERE x=? AND y=?",
                                     (int(m["x"]), int(m["y"]))).fetchone()
            if cell and cell["npc"]:
                mid, err = E.send_march(kind, cid, int(m["x"]), int(m["y"]), units, meta=meta)
                if err: return _err(err)
                db.conn().commit()
                return {"ok": True, "march": mid}
        if not target:
            return _err("Цель не найдена")
        if target["id"] == cid:
            return _err("Нельзя идти на себя")
        tgt_user = E.get_user(target["user_id"])

        if kind in ("attack", "raid", "spy"):
            if tgt_user["id"] == client.user_id:
                return _err("Это ваш замок")
            if (time.time() - tgt_user["created"]) < G.PROTECT_HOURS * 3600:
                return _err("Игрок под защитой новичка")
            if (time.time() - u["created"]) < G.PROTECT_HOURS * 3600 and kind != "spy":
                return _err("Вы под защитой новичка — она не позволяет нападать")
            if u["alliance_id"] and u["alliance_id"] == tgt_user["alliance_id"]:
                return _err("Нельзя атаковать соальянсовца")
            if E.alliances_nap(u["alliance_id"], tgt_user["alliance_id"]) and kind != "spy":
                return _err("С этим альянсом заключён пакт о ненападении")
            if kind == "spy" and not any(race_units[un].get("spy") for un in units):
                return _err("Нужны разведчики")
        cargo = None
        if kind in ("trade", "gift_res"):
            cargo = {r: max(0, int((m.get("cargo") or {}).get(r, 0))) for r in G.RESOURCES}
            total = sum(cargo.values())
            if total < 1:
                return _err("Укажите ресурсы")
            carry = sum(race_units[un]["carry"] * n for un, n in units.items())
            com = E.building_level(cid, "commerce")
            carry = int(carry * (1 + 0.1 * com))
            if total > carry:
                return _err(f"Караван унесёт максимум {carry}")
            if not E.spend(cid, cargo):
                return _err("Не хватает ресурсов")
            if kind == "gift_res":
                kind = "trade"  # доставка та же, подарок фиксируем отдельно
                db.conn().execute(
                    "INSERT INTO gifts(from_id, to_id, kind, payload, message, created, claimed) "
                    "VALUES(?,?,?,?,?,?,1)",
                    (client.user_id, tgt_user["id"], "res", json.dumps(cargo),
                     m.get("message") or "", time.time()))
                E.add_report(tgt_user["id"], "system", f"Подарок от {u['name']}",
                             {"cargo": cargo, "message": m.get("message") or ""})
        mid, err = E.send_march(kind, cid, target["x"], target["y"], units,
                                cargo=cargo, to_cid=target["id"], meta=meta)
        if err:
            return _err(err)
        db.conn().commit()
        return {"ok": True, "march": mid}

    def cmd_recall(self, client, m):
        c = db.conn()
        row = c.execute("SELECT * FROM marches WHERE id=? AND owner_id=?",
                        (m.get("id"), client.user_id)).fetchone()
        if not row or row["kind"] == "return":
            return _err("Поход не найден")
        home = E.get_castle(row["from_castle"])
        u = E.get_user(client.user_id)
        units = json.loads(row["units"])
        # армия прошла elapsed = total - remaining; ровно столько же идти назад
        sp = E.march_speed(units, u)
        total = E.travel_seconds(home["x"], home["y"], row["to_x"], row["to_y"], sp)
        remaining = max(0.0, row["arrive_at"] - time.time())
        back = max(5.0, total - remaining)
        c.execute("DELETE FROM marches WHERE id=?", (row["id"],))
        c.execute("INSERT INTO marches(kind, from_castle, to_castle, to_x, to_y, units, cargo, meta, arrive_at, owner_id) "
                  "VALUES('return',?,?,?,?,?,?,?,?,?)",
                  (row["from_castle"], None, home["x"], home["y"], row["units"], row["cargo"],
                   row["meta"], time.time() + back, client.user_id))
        c.commit()
        return {"ok": True}

    # ---------------- науки, генерал, религия, артефакты ----------------
    def cmd_research(self, client, m):
        sid = m.get("sid")
        if sid not in G.SCIENCES:
            return _err("Нет такой науки")
        uid = client.user_id
        capital = next((cs for cs in E.user_castles(uid) if cs["is_capital"]), None)
        if not capital or E.building_level(capital["id"], "university") < 1:
            return _err("Постройте Университет в столице")
        c = db.conn()
        if c.execute("SELECT 1 FROM sci_queue WHERE user_id=?", (uid,)).fetchone():
            return _err("Уже идёт исследование")
        lvl = E.science_level(uid, sid) + 1
        if lvl > G.SCIENCES[sid]["max"]:
            return _err("Максимум")
        cost = G.science_cost(sid, lvl)
        if not E.spend(capital["id"], cost):
            return _err("Не хватает ресурсов в столице")
        done = time.time() + G.science_time(sid, lvl)
        c.execute("INSERT INTO sci_queue(user_id, sid, to_level, done_at) VALUES(?,?,?,?)",
                  (uid, sid, lvl, done))
        c.commit()
        return {"ok": True, "done_at": done}

    def cmd_skill(self, client, m):
        skill = m.get("skill")
        col = {"assault": "gen_assault", "shield": "gen_shield",
               "logistics": "gen_logistics", "plunder": "gen_plunder"}.get(skill)
        if not col:
            return _err("Нет такого навыка")
        c = db.conn()
        u = E.get_user(client.user_id)
        lvl = G.general_level(u["gen_xp"])
        spent = u["gen_assault"] + u["gen_shield"] + u["gen_logistics"] + u["gen_plunder"]
        if spent >= lvl:
            return _err("Нет свободных очков")
        c.execute(f"UPDATE users SET {col}={col}+1, gen_skill_points=? WHERE id=?",
                  (lvl - spent - 1, client.user_id))
        c.commit()
        return {"ok": True}

    def cmd_religion(self, client, m):
        rid = m.get("religion")
        if rid not in G.RELIGIONS:
            return _err("Нет такой религии")
        capital = next((cs for cs in E.user_castles(client.user_id) if cs["is_capital"]), None)
        if not capital or E.building_level(capital["id"], "temple") < 1:
            return _err("Постройте Храм")
        u = E.get_user(client.user_id)
        if u["religion"] == rid:
            return _err("Уже приняли эту веру")
        db.conn().execute("UPDATE users SET religion=? WHERE id=?", (rid, client.user_id))
        db.conn().commit()
        return {"ok": True}

    def cmd_artifact(self, client, m):
        c = db.conn()
        art = c.execute("SELECT * FROM artifacts WHERE id=? AND user_id=?",
                        (m.get("id"), client.user_id)).fetchone()
        if not art:
            return _err("Артефакт не найден")
        capital = next((cs for cs in E.user_castles(client.user_id) if cs["is_capital"]), None)
        if not capital or E.building_level(capital["id"], "arttower") < 1:
            return _err("Постройте Башню артефактов")
        if m.get("active"):
            n = c.execute("SELECT COUNT(*) AS n FROM artifacts WHERE user_id=? AND active=1",
                          (client.user_id,)).fetchone()["n"]
            if n >= max(1, E.building_level(capital["id"], "arttower") // 3 + 1):
                return _err("Все слоты активации заняты")
            c.execute("UPDATE artifacts SET active=1 WHERE id=?", (art["id"],))
        else:
            c.execute("UPDATE artifacts SET active=0 WHERE id=?", (art["id"],))
        c.commit()
        return {"ok": True}

    # ---------------- рынок ----------------
    def cmd_market_post(self, client, m):
        cid = m.get("castle")
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        if E.building_level(cid, "market") < 1:
            return _err("Постройте Рынок")
        gr, ga = m.get("give_res"), int(m.get("give_amount") or 0)
        wr, wa = m.get("want_res"), int(m.get("want_amount") or 0)
        if gr not in G.RESOURCES or wr not in G.RESOURCES or gr == wr:
            return _err("Неверные ресурсы")
        if not (0 < ga <= 100000 and 0 < wa <= 100000):
            return _err("Неверное количество")
        if wa > ga * 4:
            return _err("Слишком жадное предложение (курс до 1:4)")
        c = db.conn()
        n = c.execute("SELECT COUNT(*) AS n FROM market_offers WHERE owner_id=?",
                      (client.user_id,)).fetchone()["n"]
        if n >= E.building_level(cid, "market") + 2:
            return _err("Лимит лотов (растёт с уровнем рынка)")
        if not E.spend(cid, {gr: ga}):
            return _err("Не хватает ресурсов")
        c.execute("INSERT INTO market_offers(castle_id, owner_id, give_res, give_amount, want_res, want_amount, created) "
                  "VALUES(?,?,?,?,?,?,?)", (cid, client.user_id, gr, ga, wr, wa, time.time()))
        c.commit()
        return {"ok": True}

    def cmd_market_list(self, client, m):
        rows = db.conn().execute(
            "SELECT o.*, u.name AS owner_name FROM market_offers o JOIN users u ON u.id=o.owner_id "
            "ORDER BY o.created DESC LIMIT 50").fetchall()
        return {"ok": True, "offers": [dict(r) for r in rows]}

    def cmd_market_accept(self, client, m):
        c = db.conn()
        o = c.execute("SELECT * FROM market_offers WHERE id=?", (m.get("id"),)).fetchone()
        if not o:
            return _err("Лот уже продан")
        if o["owner_id"] == client.user_id:
            return _err("Это ваш лот — снимите его")
        cid = m.get("castle")
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        if E.building_level(cid, "market") < 1:
            return _err("Постройте Рынок")
        pay = {o["want_res"]: o["want_amount"]}
        if not E.spend(cid, pay):
            return _err("Не хватает ресурсов")
        fee = 1.0 - G.TRADE_FEE
        E.update_castle(cid)
        cap = E.castle_capacity(cid)
        c.execute(f"UPDATE castles SET {o['give_res']}=MIN(?, {o['give_res']}+?) WHERE id=?",
                  (cap, int(o["give_amount"] * fee), cid))
        seller_castle = E.get_castle(o["castle_id"])
        if seller_castle:
            E.update_castle(seller_castle["id"])
            cap2 = E.castle_capacity(seller_castle["id"])
            c.execute(f"UPDATE castles SET {o['want_res']}=MIN(?, {o['want_res']}+?) WHERE id=?",
                      (cap2, int(o["want_amount"] * fee), seller_castle["id"]))
        c.execute("DELETE FROM market_offers WHERE id=?", (o["id"],))
        c.commit()
        E.add_report(o["owner_id"], "trade", "Ваш лот куплен",
                     {"give": {o["give_res"]: o["give_amount"]},
                      "got": {o["want_res"]: int(o["want_amount"] * fee)},
                      "buyer": E.get_user(client.user_id)["name"]})
        self.hub.notify(o["owner_id"], {"t": "market", "text": "Ваш лот на рынке куплен"})
        return {"ok": True}

    def cmd_market_cancel(self, client, m):
        c = db.conn()
        o = c.execute("SELECT * FROM market_offers WHERE id=? AND owner_id=?",
                      (m.get("id"), client.user_id)).fetchone()
        if not o:
            return _err("Лот не найден")
        castle = E.get_castle(o["castle_id"])
        if castle:
            E.update_castle(castle["id"])
            cap = E.castle_capacity(castle["id"])
            c.execute(f"UPDATE castles SET {o['give_res']}=MIN(?, {o['give_res']}+?) WHERE id=?",
                      (cap, o["give_amount"], castle["id"]))
        c.execute("DELETE FROM market_offers WHERE id=?", (o["id"],))
        c.commit()
        return {"ok": True}

    # ---------------- мир ----------------
    def cmd_world(self, client, m):
        x0, y0 = int(m.get("x", 0)), int(m.get("y", 0))
        w, h = min(31, int(m.get("w", 15))), min(31, int(m.get("h", 15)))
        c = db.conn()
        cells = []
        for r in c.execute("SELECT * FROM world_cells WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ?",
                           (x0, x0 + w - 1, y0, y0 + h - 1)):
            cell = {"x": r["x"], "y": r["y"], "t": r["terrain"]}
            if r["npc"]:
                cell["npc"] = True
            cells.append(cell)
        castles = []
        for r in c.execute(
                "SELECT c.id, c.name, c.x, c.y, c.user_id, u.name AS owner, u.race, u.alliance_id, "
                "a.tag AS ally_tag, u.created FROM castles c JOIN users u ON u.id=c.user_id "
                "LEFT JOIN alliances a ON a.id=u.alliance_id "
                "WHERE c.x BETWEEN ? AND ? AND c.y BETWEEN ? AND ?",
                (x0, x0 + w - 1, y0, y0 + h - 1)):
            castles.append({"id": r["id"], "name": r["name"], "x": r["x"], "y": r["y"],
                            "owner": r["owner"], "owner_id": r["user_id"], "race": r["race"],
                            "ally": r["ally_tag"],
                            "protected": (time.time() - r["created"]) < G.PROTECT_HOURS * 3600})
        return {"ok": True, "cells": cells, "castles": castles}

    # ---------------- чаты ----------------
    def cmd_chat_send(self, client, m):
        text = (m.get("text") or "").strip()[:300]
        if not text:
            return _err("Пустое сообщение")
        channel = m.get("channel") or "world"
        u = E.get_user(client.user_id)
        if channel == "ally":
            if not u["alliance_id"]:
                return _err("Вы не в альянсе")
            channel = f"ally:{u['alliance_id']}"
        elif channel.startswith("pm:"):
            other = channel[3:]
            o = db.conn().execute("SELECT id FROM users WHERE name=?", (other,)).fetchone()
            if not o:
                return _err("Игрок не найден")
            a, b = sorted([client.user_id, o["id"]])
            channel = f"pm:{a}:{b}"
        elif channel != "world":
            return _err("Нет такого канала")
        c = db.conn()
        c.execute("INSERT INTO chat(channel, user_id, user_name, text, created) VALUES(?,?,?,?,?)",
                  (channel, u["id"], u["name"], text, time.time()))
        c.commit()
        msg = {"t": "chat", "channel": m.get("channel") or "world", "from": u["name"],
               "text": text, "created": time.time()}
        if channel == "world":
            self.hub.broadcast_all(msg)
        elif channel.startswith("ally:"):
            aid = int(channel.split(":")[1])
            ids = [r["id"] for r in c.execute("SELECT id FROM users WHERE alliance_id=?", (aid,))]
            self.hub.broadcast_users(ids, msg)
        else:
            _, a, b = channel.split(":")
            self.hub.broadcast_users([int(a), int(b)], msg)
        return {"ok": True}

    def cmd_chat_history(self, client, m):
        channel = m.get("channel") or "world"
        u = E.get_user(client.user_id)
        if channel == "ally":
            if not u["alliance_id"]:
                return _err("Вы не в альянсе")
            channel = f"ally:{u['alliance_id']}"
        elif channel.startswith("pm:"):
            o = db.conn().execute("SELECT id FROM users WHERE name=?", (channel[3:],)).fetchone()
            if not o:
                return _err("Игрок не найден")
            a, b = sorted([client.user_id, o["id"]])
            channel = f"pm:{a}:{b}"
        rows = db.conn().execute(
            "SELECT user_name, text, created FROM chat WHERE channel=? ORDER BY id DESC LIMIT 60",
            (channel,)).fetchall()
        return {"ok": True, "messages": [dict(r) for r in reversed(rows)]}

    # ---------------- почта ----------------
    def cmd_mail_send(self, client, m):
        to = db.conn().execute("SELECT id FROM users WHERE name=?",
                               ((m.get("to") or "").strip(),)).fetchone()
        if not to:
            return _err("Игрок не найден")
        subj = (m.get("subject") or "(без темы)").strip()[:60]
        body = (m.get("body") or "").strip()[:2000]
        if not body:
            return _err("Пустое письмо")
        db.conn().execute("INSERT INTO mail(from_id, to_id, subject, body, created) VALUES(?,?,?,?,?)",
                          (client.user_id, to["id"], subj, body, time.time()))
        db.conn().commit()
        self.hub.notify(to["id"], {"t": "mail", "text": "Новое письмо"})
        return {"ok": True}

    def cmd_mail_list(self, client, m):
        box = m.get("box") or "in"
        uid = client.user_id
        if box == "in":
            rows = db.conn().execute(
                "SELECT m.id, m.subject, m.created, m.unread, u.name AS who FROM mail m "
                "JOIN users u ON u.id=m.from_id WHERE m.to_id=? AND m.del_to=0 "
                "ORDER BY m.id DESC LIMIT 50", (uid,)).fetchall()
        else:
            rows = db.conn().execute(
                "SELECT m.id, m.subject, m.created, 0 AS unread, u.name AS who FROM mail m "
                "JOIN users u ON u.id=m.to_id WHERE m.from_id=? AND m.del_from=0 "
                "ORDER BY m.id DESC LIMIT 50", (uid,)).fetchall()
        return {"ok": True, "mail": [dict(r) for r in rows]}

    def cmd_mail_read(self, client, m):
        c = db.conn()
        r = c.execute("SELECT m.*, uf.name AS from_name, ut.name AS to_name FROM mail m "
                      "JOIN users uf ON uf.id=m.from_id JOIN users ut ON ut.id=m.to_id "
                      "WHERE m.id=? AND (m.to_id=? OR m.from_id=?)",
                      (m.get("id"), client.user_id, client.user_id)).fetchone()
        if not r:
            return _err("Письмо не найдено")
        if r["to_id"] == client.user_id:
            c.execute("UPDATE mail SET unread=0 WHERE id=?", (r["id"],))
            c.commit()
        return {"ok": True, "mail": {"id": r["id"], "from": r["from_name"], "to": r["to_name"],
                                     "subject": r["subject"], "body": r["body"], "created": r["created"]}}

    def cmd_mail_delete(self, client, m):
        c = db.conn()
        r = c.execute("SELECT * FROM mail WHERE id=?", (m.get("id"),)).fetchone()
        if not r:
            return _err("Нет письма")
        if r["to_id"] == client.user_id:
            c.execute("UPDATE mail SET del_to=1 WHERE id=?", (r["id"],))
        if r["from_id"] == client.user_id:
            c.execute("UPDATE mail SET del_from=1 WHERE id=?", (r["id"],))
        c.commit()
        return {"ok": True}

    # ---------------- отчёты ----------------
    def cmd_reports(self, client, m):
        rows = db.conn().execute(
            "SELECT id, kind, title, created, unread FROM reports WHERE user_id=? "
            "ORDER BY id DESC LIMIT 50", (client.user_id,)).fetchall()
        return {"ok": True, "reports": [dict(r) for r in rows]}

    def cmd_report_read(self, client, m):
        c = db.conn()
        r = c.execute("SELECT * FROM reports WHERE id=? AND user_id=?",
                      (m.get("id"), client.user_id)).fetchone()
        if not r:
            return _err("Отчёт не найден")
        c.execute("UPDATE reports SET unread=0 WHERE id=?", (r["id"],))
        c.commit()
        return {"ok": True, "report": {"id": r["id"], "kind": r["kind"], "title": r["title"],
                                       "body": json.loads(r["body"]), "created": r["created"]}}

    # ---------------- альянсы ----------------
    def cmd_ally_create(self, client, m):
        u = E.get_user(client.user_id)
        if u["alliance_id"]:
            return _err("Вы уже в альянсе")
        capital = next((cs for cs in E.user_castles(client.user_id) if cs["is_capital"]), None)
        if not capital or E.building_level(capital["id"], "embassy") < 3:
            return _err("Нужно Посольство ур.3")
        name = (m.get("name") or "").strip()
        tag = (m.get("tag") or "").strip()
        if not NAME_RE.match(name) or not TAG_RE.match(tag):
            return _err("Название 3-16 симв., тег 2-5")
        c = db.conn()
        try:
            cur = c.execute("INSERT INTO alliances(name, tag, leader_id, created) VALUES(?,?,?,?)",
                            (name, tag, client.user_id, time.time()))
        except Exception:
            return _err("Название или тег заняты")
        c.execute("UPDATE users SET alliance_id=?, alliance_rank=2 WHERE id=?",
                  (cur.lastrowid, client.user_id))
        c.commit()
        return {"ok": True, "id": cur.lastrowid}

    def cmd_ally_info(self, client, m):
        c = db.conn()
        aid = m.get("id") or E.get_user(client.user_id)["alliance_id"]
        if not aid:
            return _err("Вы не в альянсе")
        a = c.execute("SELECT * FROM alliances WHERE id=?", (aid,)).fetchone()
        if not a:
            return _err("Альянс не найден")
        members = []
        total = 0
        for r in c.execute("SELECT * FROM users WHERE alliance_id=? ORDER BY alliance_rank DESC", (aid,)):
            pts = E.user_points(r["id"])
            total += pts
            members.append({"id": r["id"], "name": r["name"], "race": r["race"],
                            "rank": r["alliance_rank"], "points": pts,
                            "online": (time.time() - r["last_seen"]) < 120})
        invites = []
        me = E.get_user(client.user_id)
        if me["alliance_id"] == aid and me["alliance_rank"] >= 1:
            for r in c.execute("SELECT i.user_id, u.name FROM ally_invites i JOIN users u ON u.id=i.user_id "
                               "WHERE i.alliance_id=?", (aid,)):
                invites.append({"id": r["user_id"], "name": r["name"]})
        relations = []
        for r in c.execute("SELECT * FROM ally_relations WHERE a=? OR b=?", (aid, aid)):
            other_id = r["b"] if r["a"] == aid else r["a"]
            oa = c.execute("SELECT id, name, tag FROM alliances WHERE id=?", (other_id,)).fetchone()
            if oa:
                relations.append({"id": oa["id"], "name": oa["name"], "tag": oa["tag"],
                                  "status": r["status"],
                                  "by_us": r["started_by"] == aid})
        return {"ok": True, "alliance": {"id": a["id"], "name": a["name"], "tag": a["tag"],
                                         "about": a["about"], "leader_id": a["leader_id"],
                                         "members": members, "points": total, "invites": invites,
                                         "relations": relations}}

    def cmd_ally_invite(self, client, m):
        u = E.get_user(client.user_id)
        if not u["alliance_id"] or u["alliance_rank"] < 1:
            return _err("Нужны права офицера")
        t = db.conn().execute("SELECT * FROM users WHERE name=?", ((m.get("name") or "").strip(),)).fetchone()
        if not t:
            return _err("Игрок не найден")
        if t["alliance_id"]:
            return _err("Игрок уже в альянсе")
        db.conn().execute("INSERT OR IGNORE INTO ally_invites(alliance_id, user_id, created) VALUES(?,?,?)",
                          (u["alliance_id"], t["id"], time.time()))
        db.conn().commit()
        a = db.conn().execute("SELECT name FROM alliances WHERE id=?", (u["alliance_id"],)).fetchone()
        E.add_report(t["id"], "system", f"Приглашение в альянс {a['name']}",
                     {"alliance_id": u["alliance_id"], "from": u["name"]})
        self.hub.notify(t["id"], {"t": "ally_invite", "text": f"Вас зовут в альянс {a['name']}"})
        return {"ok": True}

    def cmd_ally_join(self, client, m):
        c = db.conn()
        u = E.get_user(client.user_id)
        if u["alliance_id"]:
            return _err("Вы уже в альянсе")
        inv = c.execute("SELECT * FROM ally_invites WHERE alliance_id=? AND user_id=?",
                        (m.get("id"), client.user_id)).fetchone()
        if not inv:
            return _err("Нет приглашения")
        c.execute("UPDATE users SET alliance_id=?, alliance_rank=0 WHERE id=?",
                  (inv["alliance_id"], client.user_id))
        c.execute("DELETE FROM ally_invites WHERE user_id=?", (client.user_id,))
        c.commit()
        return {"ok": True}

    def cmd_ally_leave(self, client, m):
        c = db.conn()
        u = E.get_user(client.user_id)
        if not u["alliance_id"]:
            return _err("Вы не в альянсе")
        aid = u["alliance_id"]
        if u["alliance_rank"] == 2:
            heir = c.execute("SELECT id FROM users WHERE alliance_id=? AND id!=? "
                             "ORDER BY alliance_rank DESC, id LIMIT 1", (aid, u["id"])).fetchone()
            if heir:
                c.execute("UPDATE users SET alliance_rank=2 WHERE id=?", (heir["id"],))
                c.execute("UPDATE alliances SET leader_id=? WHERE id=?", (heir["id"], aid))
            else:
                c.execute("DELETE FROM alliances WHERE id=?", (aid,))
        c.execute("UPDATE users SET alliance_id=NULL, alliance_rank=0 WHERE id=?", (u["id"],))
        c.commit()
        return {"ok": True}

    def cmd_ally_kick(self, client, m):
        c = db.conn()
        u = E.get_user(client.user_id)
        t = E.get_user(m.get("user_id"))
        if not u["alliance_id"] or u["alliance_rank"] < 1 or not t or t["alliance_id"] != u["alliance_id"]:
            return _err("Нельзя")
        if t["alliance_rank"] >= u["alliance_rank"]:
            return _err("Ранг не позволяет")
        c.execute("UPDATE users SET alliance_id=NULL, alliance_rank=0 WHERE id=?", (t["id"],))
        c.commit()
        E.add_report(t["id"], "system", "Вас исключили из альянса", {})
        return {"ok": True}

    def cmd_ally_rank(self, client, m):
        c = db.conn()
        u = E.get_user(client.user_id)
        t = E.get_user(m.get("user_id"))
        rank = int(m.get("rank", 0))
        if not u["alliance_id"] or u["alliance_rank"] != 2 or not t or t["alliance_id"] != u["alliance_id"]:
            return _err("Только глава альянса")
        if rank not in (0, 1):
            return _err("Ранг 0 или 1")
        c.execute("UPDATE users SET alliance_rank=? WHERE id=?", (rank, t["id"]))
        c.commit()
        return {"ok": True}

    def cmd_ally_about(self, client, m):
        u = E.get_user(client.user_id)
        if not u["alliance_id"] or u["alliance_rank"] < 2:
            return _err("Только глава")
        db.conn().execute("UPDATE alliances SET about=? WHERE id=?",
                          ((m.get("about") or "")[:500], u["alliance_id"]))
        db.conn().commit()
        return {"ok": True}

    # ---------------- рейтинги и залы славы ----------------
    def cmd_rating(self, client, m):
        kind = m.get("kind") or "players"
        c = db.conn()
        if kind == "players":
            rows = c.execute("SELECT * FROM users ORDER BY id LIMIT 500").fetchall()
            data = sorted(({"id": r["id"], "name": r["name"], "race": r["race"],
                            "points": E.user_points(r["id"]), "wins": r["wins"], "losses": r["losses"]}
                           for r in rows), key=lambda d: -d["points"])[:50]
        elif kind == "warriors":
            rows = c.execute("SELECT id, name, race, wins, losses, gen_xp, raided FROM users "
                             "ORDER BY wins DESC LIMIT 50").fetchall()
            data = [{"id": r["id"], "name": r["name"], "race": r["race"], "wins": r["wins"],
                     "losses": r["losses"], "general": G.general_level(r["gen_xp"]),
                     "raided": int(r["raided"])} for r in rows]
        elif kind == "alliances":
            allys = c.execute("SELECT * FROM alliances").fetchall()
            data = []
            for a in allys:
                pts = sum(E.user_points(r["id"]) for r in
                          c.execute("SELECT id FROM users WHERE alliance_id=?", (a["id"],)))
                n = c.execute("SELECT COUNT(*) AS n FROM users WHERE alliance_id=?", (a["id"],)).fetchone()["n"]
                data.append({"id": a["id"], "name": a["name"], "tag": a["tag"],
                             "members": n, "points": pts})
            data.sort(key=lambda d: -d["points"])
            data = data[:50]
        else:
            return _err("Неверный рейтинг")
        return {"ok": True, "rating": data}

    def cmd_fame(self, client, m):
        rows = db.conn().execute(
            "SELECT id, kind, title, body, score, created FROM hall_of_fame "
            "ORDER BY score DESC, id DESC LIMIT 30").fetchall()
        out = []
        for r in rows:
            out.append({"id": r["id"], "kind": r["kind"], "title": r["title"],
                        "body": json.loads(r["body"]), "score": r["score"], "created": r["created"]})
        return {"ok": True, "fame": out}

    # ---------------- профили и подарки ----------------
    def cmd_profile(self, client, m):
        c = db.conn()
        if m.get("name"):
            u = c.execute("SELECT * FROM users WHERE name=?", (m["name"].strip(),)).fetchone()
        else:
            u = E.get_user(m.get("id") or client.user_id)
        if not u:
            return _err("Игрок не найден")
        castles = [{"name": cs["name"], "x": cs["x"], "y": cs["y"]} for cs in E.user_castles(u["id"])]
        ally = None
        if u["alliance_id"]:
            a = c.execute("SELECT name, tag FROM alliances WHERE id=?", (u["alliance_id"],)).fetchone()
            if a:
                ally = {"name": a["name"], "tag": a["tag"]}
        medals = []
        pts = E.user_points(u["id"])
        if u["wins"] >= 10: medals.append({"kind": "attack", "grade": min(2, u["wins"] // 50)})
        if u["losses"] + u["wins"] >= 20 and u["wins"] > u["losses"]:
            medals.append({"kind": "defense", "grade": min(2, u["wins"] // 100)})
        if pts >= 2000: medals.append({"kind": "economy", "grade": min(2, pts // 20000)})
        # заслуженные медали (еженедельные итоги и т.п.) — поверх вычисляемых
        for r in c.execute("SELECT kind, grade FROM user_medals WHERE user_id=?", (u["id"],)):
            medals = [x for x in medals if x["kind"] != r["kind"]]
            medals.append({"kind": r["kind"], "grade": r["grade"]})
        return {"ok": True, "profile": {
            "id": u["id"], "name": u["name"], "race": u["race"], "motto": u["motto"],
            "created": u["created"], "online": (time.time() - u["last_seen"]) < 120,
            "points": pts, "wins": u["wins"], "losses": u["losses"],
            "general_level": G.general_level(u["gen_xp"]),
            "alliance": ally, "castles": castles, "medals": medals,
            "protected": (time.time() - u["created"]) < G.PROTECT_HOURS * 3600,
        }}

    def cmd_set_motto(self, client, m):
        db.conn().execute("UPDATE users SET motto=? WHERE id=?",
                          ((m.get("motto") or "")[:100], client.user_id))
        db.conn().commit()
        return {"ok": True}

    def cmd_gift_gold(self, client, m):
        c = db.conn()
        u = E.get_user(client.user_id)
        t = c.execute("SELECT * FROM users WHERE name=?", ((m.get("to") or "").strip(),)).fetchone()
        amount = int(m.get("amount") or 0)
        if not t or t["id"] == u["id"]:
            return _err("Игрок не найден")
        if amount < 1 or u["gold"] < amount:
            return _err("Не хватает золота")
        c.execute("UPDATE users SET gold=gold-? WHERE id=?", (amount, u["id"]))
        c.execute("UPDATE users SET gold=gold+? WHERE id=?", (amount, t["id"]))
        c.execute("INSERT INTO gifts(from_id, to_id, kind, payload, message, created, claimed) "
                  "VALUES(?,?,?,?,?,?,1)",
                  (u["id"], t["id"], "gold", json.dumps({"gold": amount}),
                   m.get("message") or "", time.time()))
        c.commit()
        E.add_report(t["id"], "system", f"Подарок от {u['name']}",
                     {"gold": amount, "message": m.get("message") or ""})
        self.hub.notify(t["id"], {"t": "gift", "text": f"{u['name']} подарил вам {amount} золота"})
        return {"ok": True}

    def cmd_gifts(self, client, m):
        rows = db.conn().execute(
            "SELECT g.*, u.name AS from_name FROM gifts g JOIN users u ON u.id=g.from_id "
            "WHERE g.to_id=? ORDER BY g.id DESC LIMIT 30", (client.user_id,)).fetchall()
        out = [{"id": r["id"], "from": r["from_name"], "kind": r["kind"],
                "payload": json.loads(r["payload"]), "message": r["message"],
                "created": r["created"]} for r in rows]
        return {"ok": True, "gifts": out}

    def cmd_online(self, client, m):
        ids = self.hub.online_ids()
        out = []
        for uid in ids:
            u = E.get_user(uid)
            if u:
                out.append(_user_brief(u))
        return {"ok": True, "players": out}

    # ---------------- задания ----------------
    def cmd_quests(self, client, m):
        return {"ok": True, "quests": E.quest_list(client.user_id)}

    def cmd_quest_claim(self, client, m):
        reward, err = E.quest_claim(client.user_id, m.get("qid"))
        if err:
            return _err(err)
        db.conn().commit()
        return {"ok": True, "reward": reward}

    # ---------------- оборона и золото ----------------
    def cmd_stance(self, client, m):
        cid, stance = m.get("castle"), m.get("stance")
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        if stance not in G.STANCES:
            return _err("Нет такой стойки")
        db.conn().execute("UPDATE castles SET stance=? WHERE id=?", (stance, cid))
        db.conn().commit()
        return {"ok": True}

    def cmd_finish(self, client, m):
        """Ускорение за золото: достроить/дотренировать/доисследовать сейчас."""
        kind, qid = m.get("kind"), m.get("id")
        c = db.conn()
        table = {"build": "build_queue", "train": "train_queue", "sci": "sci_queue"}.get(kind)
        if not table:
            return _err("Неверный тип")
        row = c.execute(f"SELECT * FROM {table} WHERE id=?", (qid,)).fetchone()
        if not row:
            return _err("Очередь не найдена")
        if kind == "sci":
            if row["user_id"] != client.user_id:
                return _err("Не ваше исследование")
        else:
            castle = E.get_castle(row["castle_id"])
            if not castle or castle["user_id"] != client.user_id:
                return _err("Не ваш замок")
        remaining = max(0.0, row["done_at"] - time.time())
        cost = max(1, int((remaining + 599) // 600)) * G.GOLD_FINISH_PER_10MIN
        u = E.get_user(client.user_id)
        if u["gold"] < cost:
            return _err(f"Нужно {cost} золота")
        c.execute("UPDATE users SET gold=gold-? WHERE id=?", (cost, client.user_id))
        c.execute(f"UPDATE {table} SET done_at=? WHERE id=?", (time.time(), qid))
        c.commit()
        return {"ok": True, "gold_spent": cost}

    def cmd_rename_castle(self, client, m):
        cid = m.get("castle")
        name = (m.get("name") or "").strip()
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        if not (2 <= len(name) <= 24):
            return _err("Имя 2-24 символа")
        c = db.conn()
        u = E.get_user(client.user_id)
        if u["gold"] < G.GOLD_RENAME:
            return _err(f"Нужно {G.GOLD_RENAME} золота")
        c.execute("UPDATE users SET gold=gold-? WHERE id=?", (G.GOLD_RENAME, client.user_id))
        c.execute("UPDATE castles SET name=? WHERE id=?", (name, cid))
        c.commit()
        return {"ok": True}

    def cmd_merchant(self, client, m):
        """НПЦ-купец: гарантированный обмен 2:1 с дневным лимитом от уровня рынка."""
        cid = m.get("castle")
        castle = E.get_castle(cid)
        if not castle or castle["user_id"] != client.user_id:
            return _err("Не ваш замок")
        mlvl = E.building_level(cid, "market")
        if mlvl < 1:
            return _err("Постройте Рынок")
        give, want = m.get("give"), m.get("want")
        amount = int(m.get("amount") or 0)   # сколько хотим получить
        if give not in G.RESOURCES or want not in G.RESOURCES or give == want:
            return _err("Неверные ресурсы")
        if amount < 1:
            return _err("Неверное количество")
        c = db.conn()
        u = E.get_user(client.user_id)
        today = time.strftime("%Y-%m-%d", time.gmtime())
        used = u["merchant_used"] if u["merchant_day"] == today else 0
        limit = mlvl * G.MERCHANT_DAILY_PER_MARKET
        if used + amount > limit:
            return _err(f"Лимит купца на сегодня: осталось {max(0, limit - used)}")
        pay = int(amount * G.MERCHANT_RATE)
        if not E.spend(cid, {give: pay}):
            return _err(f"Нужно {pay} ({give})")
        E.update_castle(cid)
        cap = E.castle_capacity(cid)
        c.execute(f"UPDATE castles SET {want}=MIN(?, {want}+?) WHERE id=?", (cap, amount, cid))
        c.execute("UPDATE users SET merchant_day=?, merchant_used=? WHERE id=?",
                  (today, used + amount, client.user_id))
        c.commit()
        return {"ok": True, "left": limit - used - amount}

    # ---------------- дипломатия альянсов ----------------
    def cmd_ally_diplomacy(self, client, m):
        """action: war | nap | peace; target: id альянса."""
        u = E.get_user(client.user_id)
        if not u["alliance_id"] or u["alliance_rank"] < 2:
            return _err("Только глава альянса")
        target = m.get("target")
        c = db.conn()
        other = c.execute("SELECT * FROM alliances WHERE id=?", (target,)).fetchone()
        if not other or other["id"] == u["alliance_id"]:
            return _err("Альянс не найден")
        a, b = sorted([u["alliance_id"], other["id"]])
        cur = c.execute("SELECT * FROM ally_relations WHERE a=? AND b=?", (a, b)).fetchone()
        action = m.get("action")
        my = c.execute("SELECT * FROM alliances WHERE id=?", (u["alliance_id"],)).fetchone()
        members = [r["id"] for r in c.execute(
            "SELECT id FROM users WHERE alliance_id IN (?, ?)", (a, b))]
        if action == "war":
            c.execute("INSERT INTO ally_relations(a, b, status, started_by, created) VALUES(?,?,?,?,?) "
                      "ON CONFLICT(a, b) DO UPDATE SET status='war', started_by=?, created=?",
                      (a, b, "war", u["alliance_id"], time.time(), u["alliance_id"], time.time()))
            for uid in members:
                E.add_report(uid, "system", f"⚔ Война: {my['name']} и {other['name']}!",
                             {"text": "Опыт в боях против врага +25%, битвы попадают в Зал славы."})
                self.hub.notify(uid, {"t": "war", "text": f"Война альянсов: [{my['tag']}] против [{other['tag']}]!"})
        elif action == "nap":
            if cur and cur["status"] == "war" and cur["started_by"] != u["alliance_id"]:
                return _err("Сначала пусть агрессор предложит мир")
            c.execute("INSERT INTO ally_relations(a, b, status, started_by, created) VALUES(?,?,?,?,?) "
                      "ON CONFLICT(a, b) DO UPDATE SET status='nap', started_by=?, created=?",
                      (a, b, "nap", u["alliance_id"], time.time(), u["alliance_id"], time.time()))
            for uid in members:
                E.add_report(uid, "system", f"🕊 Пакт о ненападении: {my['name']} и {other['name']}", {})
        elif action == "peace":
            if not cur:
                return _err("Отношений нет")
            c.execute("DELETE FROM ally_relations WHERE a=? AND b=?", (a, b))
            for uid in members:
                E.add_report(uid, "system", f"Мир: {my['name']} и {other['name']} — нейтралитет", {})
        else:
            return _err("Неверное действие")
        c.commit()
        return {"ok": True}

    # ---------------- маршрутизация ----------------
    def handle(self, client, m):
        cmd = m.get("cmd", "")
        if cmd in ("register", "login", "token_login"):
            fn = getattr(self, "cmd_" + cmd)
            return fn(client, m)
        if client.user_id is None:
            return _err("Сначала войдите")
        fn = getattr(self, "cmd_" + cmd, None)
        if not fn:
            return _err("Неизвестная команда")
        try:
            return fn(client, m)
        except Exception as e:
            db.conn().rollback()
            return _err(f"Ошибка сервера: {e.__class__.__name__}")

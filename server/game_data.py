# -*- coding: utf-8 -*-
"""Игровые данные «Третий мир: Война Королей» — здания, юниты, науки, артефакты.

Баланс восстановлен по механике оригинальной онлайн-игры (Fenix-Soft, MIDP):
ресурсы дерево/камень/железо/еда + население и золото, экспоненциальный рост
стоимости и добычи по уровням, три расы с уникальными линейками войск.
"""

# ---------------------------------------------------------------------------
# Константы мира
# ---------------------------------------------------------------------------
WORLD_W = 100            # мир 100x100 клеток
WORLD_H = 100
CASTLE_GRID = 9          # слой замка: 9x9 площадок под здания
LANDS_GRID = 7           # слой земель: 7x7 участков вокруг замка
SPEED = 4.0              # ускорение сервера (x4 к оригиналу — играбельно на телефоне)
BASE_STORAGE = 800
BASE_HIDE = 150          # тайник 0 уровня ничего не прячет, база для ур.1
MARCH_CELL_SECONDS = 90  # секунд на клетку мира при скорости юнита 10
TRADE_FEE = 0.05         # комиссия рынка
GIFT_MIN_LEVEL = 2       # с какого уровня ратуши можно слать подарки
PROTECT_HOURS = 24       # защита новичка от атак

RESOURCES = ("wood", "stone", "iron", "food")

RACES = {
    "human": {"name": "Люди",   "bonus": "Строительство на 10% быстрее",  "build_k": 0.9,  "train_k": 1.0,  "prod_k": 1.0},
    "elf":   {"name": "Эльфы",  "bonus": "Добыча ресурсов +10%",          "build_k": 1.0,  "train_k": 1.0,  "prod_k": 1.1},
    "dwarv": {"name": "Гномы",  "bonus": "Тренировка войск на 10% быстрее","build_k": 1.0, "train_k": 0.9,  "prod_k": 1.0},
}

# ---------------------------------------------------------------------------
# Здания замка. cost — базовая цена ур.1 (растёт как cost * 1.6^(lvl-1)),
# time — базовое время стройки в секундах, req — требования {здание: уровень}.
# layer: 'castle' — строится в замке, 'lands' — на землях.
# ---------------------------------------------------------------------------
BUILDINGS = {
    # --- замок ---
    "townhall":   {"name": "Ратуша", "img": "build/castle.png", "layer": "castle", "max": 20,
                   "desc": "Главное здание Вашего королевства. Уровень развития здания влияет на скорость возведения новых зданий.",
                   "cost": {"wood": 70, "stone": 90, "iron": 40, "food": 20}, "time": 60, "req": {}, "pop": 2},
    "storage":    {"name": "Склад", "img": "build/storage.png", "layer": "castle", "max": 20,
                   "desc": "Хранит ресурсы производимые данным замком. Развивая здание увеличивается его вместимость.",
                   "cost": {"wood": 90, "stone": 60, "iron": 30, "food": 10}, "time": 50, "req": {}, "pop": 1},
    "warhq":      {"name": "Военный штаб", "img": "build/mbases.png", "layer": "castle", "max": 20,
                   "desc": "Производит управление всеми военными операциями.",
                   "cost": {"wood": 110, "stone": 90, "iron": 70, "food": 30}, "time": 90, "req": {"townhall": 2}, "pop": 2},
    "barracks":   {"name": "Казарма", "img": "build/baraks.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет тренировать лёгких воинов.",
                   "cost": {"wood": 120, "stone": 70, "iron": 90, "food": 40}, "time": 100, "req": {"warhq": 1}, "pop": 3},
    "market":     {"name": "Рынок", "img": "build/market.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет Вам совершать действия купли/продажи ресурсов.",
                   "cost": {"wood": 80, "stone": 70, "iron": 60, "food": 50}, "time": 80, "req": {"townhall": 3}, "pop": 2},
    "garden":     {"name": "Огород", "img": "build/farm_small.png", "layer": "castle", "max": 20,
                   "desc": "Производит еду.", "prod": "food",
                   "cost": {"wood": 40, "stone": 30, "iron": 10, "food": 0}, "time": 30, "req": {}, "pop": 1},
    "hut":        {"name": "Хибара", "img": "build/house_small.png", "layer": "castle", "max": 20,
                   "desc": "В данном здании проживают Ваши подданные.", "houses": 12,
                   "cost": {"wood": 50, "stone": 30, "iron": 5, "food": 10}, "time": 30, "req": {}, "pop": 0},
    "woodcutter": {"name": "Дровосек", "img": "build/sawmill_small.png", "layer": "castle", "max": 20,
                   "desc": "Производит дерево.", "prod": "wood",
                   "cost": {"wood": 30, "stone": 40, "iron": 10, "food": 5}, "time": 30, "req": {}, "pop": 1},
    "mason":      {"name": "Каменьщик", "img": "build/stone_small.png", "layer": "castle", "max": 20,
                   "desc": "Добывает камень.", "prod": "stone",
                   "cost": {"wood": 45, "stone": 25, "iron": 10, "food": 5}, "time": 30, "req": {}, "pop": 1},
    "mine":       {"name": "Рудник", "img": "build/iron_small.png", "layer": "castle", "max": 20,
                   "desc": "Добывает железо.", "prod": "iron",
                   "cost": {"wood": 55, "stone": 50, "iron": 15, "food": 10}, "time": 40, "req": {}, "pop": 2},
    "smith":      {"name": "Кузнец", "img": "build/smith.png", "layer": "castle", "max": 20,
                   "desc": "Служит для увеличения брони и вооружения войск.",
                   "cost": {"wood": 140, "stone": 100, "iron": 160, "food": 40}, "time": 150, "req": {"barracks": 3}, "pop": 3},
    "stables":    {"name": "Конюшня", "img": "build/stables.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет тренировать кавалерию.",
                   "cost": {"wood": 200, "stone": 120, "iron": 140, "food": 90}, "time": 200, "req": {"barracks": 5, "smith": 1}, "pop": 4},
    "embassy":    {"name": "Посольство", "img": "build/diplomat.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет вступать и создавать альянсы.",
                   "cost": {"wood": 130, "stone": 150, "iron": 80, "food": 60}, "time": 180, "req": {"townhall": 4}, "pop": 3},
    "sagehouse":  {"name": "Дом мудрецов", "img": "build/wisdom_house.png", "layer": "castle", "max": 20,
                   "desc": "Жилой дом учёных.",
                   "cost": {"wood": 150, "stone": 130, "iron": 90, "food": 70}, "time": 170, "req": {"townhall": 5}, "pop": 3},
    "university": {"name": "Университет", "img": "build/university.png", "layer": "castle", "max": 20,
                   "desc": "Святилище науки, позволяет изучать науки.",
                   "cost": {"wood": 220, "stone": 260, "iron": 180, "food": 100}, "time": 300, "req": {"sagehouse": 3}, "pop": 5},
    "archcamp":   {"name": "Лагерь археологов", "img": "build/arhcamp.png", "layer": "castle", "max": 20,
                   "desc": "Жилой дом археологов.",
                   "cost": {"wood": 160, "stone": 110, "iron": 60, "food": 90}, "time": 160, "req": {"townhall": 6}, "pop": 3},
    "expedition": {"name": "Экспедиция", "img": "build/expedition.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет организовывать экспедиции для поиска артефактов.",
                   "cost": {"wood": 240, "stone": 180, "iron": 150, "food": 160}, "time": 320, "req": {"archcamp": 2}, "pop": 4},
    "arttower":   {"name": "Башня артефактов", "img": "build/art_tower.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет активировать найденные артефакты.",
                   "cost": {"wood": 300, "stone": 340, "iron": 260, "food": 120}, "time": 420, "req": {"expedition": 3}, "pop": 4},
    "commerce":   {"name": "Торговая палата", "img": "build/commerce.png", "layer": "castle", "max": 20,
                   "desc": "Увеличивает вместительность и скорость движения торговцев.",
                   "cost": {"wood": 180, "stone": 140, "iron": 120, "food": 80}, "time": 240, "req": {"market": 3}, "pop": 3},
    "magacademy": {"name": "Академия магов", "img": "build/magtower.png", "layer": "castle", "max": 20,
                   "desc": "Служит для тренировки магических юнитов.",
                   "cost": {"wood": 260, "stone": 300, "iron": 220, "food": 140}, "time": 380, "req": {"university": 2}, "pop": 5},
    "guardtower": {"name": "Караульная башня", "img": "build/guard_tower.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет заблаговременно обнаружить нападение на замок.",
                   "cost": {"wood": 120, "stone": 200, "iron": 90, "food": 40}, "time": 160, "req": {"warhq": 2}, "pop": 2},
    "fence":      {"name": "Забор", "img": "fence/fence0.png", "layer": "castle", "max": 20,
                   "desc": "Увеличивает защиту обороняющихся войск.",
                   "cost": {"wood": 100, "stone": 160, "iron": 60, "food": 20}, "time": 120, "req": {"townhall": 2}, "pop": 0},
    "workshop":   {"name": "Мастерская", "img": "build/workshop.png", "layer": "castle", "max": 20,
                   "desc": "Служит для тренировки высокотехнологических юнитов.",
                   "cost": {"wood": 320, "stone": 260, "iron": 380, "food": 160}, "time": 460, "req": {"smith": 5, "university": 3}, "pop": 6},
    "traveler":   {"name": "Дом путешественника", "img": "build/traveler.png", "layer": "castle", "max": 20,
                   "desc": "Позволяет основывать новые замки.",
                   "cost": {"wood": 500, "stone": 500, "iron": 400, "food": 300}, "time": 600, "req": {"townhall": 10}, "pop": 5},
    "temple":     {"name": "Храм", "img": "build/temple.png", "layer": "castle", "max": 20,
                   "desc": "Служит для принятия одной из религий.",
                   "cost": {"wood": 280, "stone": 360, "iron": 200, "food": 180}, "time": 400, "req": {"townhall": 8}, "pop": 4},
    "secret":     {"name": "Тайник", "img": "build/secret.png", "layer": "castle", "max": 20,
                   "desc": "При нападении на замок сохраняет небольшую часть ресурсов.",
                   "cost": {"wood": 60, "stone": 80, "iron": 40, "food": 20}, "time": 60, "req": {}, "pop": 1},
    "magschool":  {"name": "Школа магии", "img": "build/magscool.png", "layer": "castle", "max": 20,
                   "desc": "Школа для повышения магической атаки и защиты воинам.",
                   "cost": {"wood": 240, "stone": 280, "iron": 240, "food": 130}, "time": 360, "req": {"magacademy": 2}, "pop": 4},
    "portal":     {"name": "Портал", "img": "build/portal.png", "layer": "castle", "max": 20,
                   "desc": "Служит для вызова юнитов.",
                   "cost": {"wood": 400, "stone": 460, "iron": 420, "food": 240}, "time": 560, "req": {"magacademy": 5, "temple": 3}, "pop": 6},
    "stonecut":   {"name": "Каменотес", "img": "build/builder.png", "layer": "castle", "max": 20,
                   "desc": "Увеличивает устойчивость зданий к разрушению.",
                   "cost": {"wood": 140, "stone": 220, "iron": 100, "food": 60}, "time": 200, "req": {"townhall": 5}, "pop": 3},
    # --- земли ---
    "sawmill":    {"name": "Лесопилка", "img": "build/sawmill_avg.png", "layer": "lands", "max": 20,
                   "desc": "Добыча древесины.", "prod": "wood", "prod_k": 1.8,
                   "cost": {"wood": 60, "stone": 80, "iron": 30, "food": 20}, "time": 60, "req": {}, "pop": 2},
    "quarry":     {"name": "Каменоломня", "img": "build/stone_avg.png", "layer": "lands", "max": 20,
                   "desc": "Добыча камня.", "prod": "stone", "prod_k": 1.8,
                   "cost": {"wood": 80, "stone": 50, "iron": 30, "food": 20}, "time": 60, "req": {}, "pop": 2},
    "shaft":      {"name": "Шахта", "img": "build/iron_avg.png", "layer": "lands", "max": 20,
                   "desc": "Добыча железа.", "prod": "iron", "prod_k": 1.8,
                   "cost": {"wood": 90, "stone": 90, "iron": 40, "food": 30}, "time": 80, "req": {}, "pop": 3},
    "field":      {"name": "Поле", "img": "build/farm_avg.png", "layer": "lands", "max": 20,
                   "desc": "Добыча еды.", "prod": "food", "prod_k": 1.8,
                   "cost": {"wood": 60, "stone": 40, "iron": 20, "food": 10}, "time": 50, "req": {}, "pop": 2},
    "cottage":    {"name": "Коттедж", "img": "build/house_avg.png", "layer": "lands", "max": 20,
                   "desc": "Вмещает людей.", "houses": 30,
                   "cost": {"wood": 110, "stone": 70, "iron": 20, "food": 30}, "time": 70, "req": {}, "pop": 0},
    "woodplant":  {"name": "Деревообрабатывающий завод", "img": "build/sawmill_big.png", "layer": "lands", "max": 20,
                   "desc": "Добыча древесины.", "prod": "wood", "prod_k": 3.2,
                   "cost": {"wood": 300, "stone": 380, "iron": 220, "food": 120}, "time": 300, "req": {"townhall": 7}, "pop": 6},
    "openpit":    {"name": "Карьер", "img": "build/stone_big.png", "layer": "lands", "max": 20,
                   "desc": "Добыча камня.", "prod": "stone", "prod_k": 3.2,
                   "cost": {"wood": 380, "stone": 260, "iron": 220, "food": 120}, "time": 300, "req": {"townhall": 7}, "pop": 6},
    "steelplant": {"name": "Сталелитейный завод", "img": "build/iron_big.png", "layer": "lands", "max": 20,
                   "desc": "Добыча железа.", "prod": "iron", "prod_k": 3.2,
                   "cost": {"wood": 420, "stone": 400, "iron": 300, "food": 160}, "time": 360, "req": {"townhall": 8}, "pop": 8},
    "farm":       {"name": "Ферма", "img": "build/farm_big.png", "layer": "lands", "max": 20,
                   "desc": "Производит еду.", "prod": "food", "prod_k": 3.2,
                   "cost": {"wood": 300, "stone": 220, "iron": 140, "food": 80}, "time": 260, "req": {"townhall": 7}, "pop": 5},
    "manor":      {"name": "Усадьба", "img": "build/house_big.png", "layer": "lands", "max": 20,
                   "desc": "Вмещает людей.", "houses": 80,
                   "cost": {"wood": 340, "stone": 280, "iron": 120, "food": 100}, "time": 280, "req": {"townhall": 7}, "pop": 0},
    "fishpond":   {"name": "Рыболовная заводь", "img": "build/chip.png", "layer": "lands", "max": 20,
                   "desc": "Добыча еды.", "prod": "food", "prod_k": 2.4,
                   "cost": {"wood": 140, "stone": 80, "iron": 40, "food": 20}, "time": 120, "req": {"townhall": 4}, "pop": 3},
}

COST_GROWTH = 1.6      # рост стоимости здания за уровень
TIME_GROWTH = 1.45     # рост времени стройки за уровень
PROD_BASE = 18.0       # базовая добыча ресурса в час на ур.1
PROD_GROWTH = 1.28     # рост добычи за уровень
STORAGE_GROWTH = 1.5   # рост вместимости склада
HIDE_GROWTH = 1.5      # рост тайника
POINTS_PER_LEVEL = 4   # очки рейтинга за уровень здания

# ---------------------------------------------------------------------------
# Юниты. attack/defense — физ., matk/mdef — маг., speed — клеток мира/час*10,
# carry — грузоподъёмность, upkeep — еда/час, cost — цена тренировки,
# time — секунды тренировки, req — здания.
# ---------------------------------------------------------------------------
UNITS = {
    # --- Люди ---
    "swordman":  {"race": "human", "name": "Мечник", "img": "units/human/swordman.png", "icon": "smallunits/human/swordman.png",
                  "attack": 40, "defense": 35, "matk": 0, "mdef": 5, "speed": 12, "carry": 40, "upkeep": 1, "pop": 1,
                  "cost": {"wood": 60, "stone": 20, "iron": 70, "food": 30}, "time": 120, "req": {"barracks": 1}},
    "javelineer":{"race": "human", "name": "Копейщик", "img": "units/human/javelineer.png", "icon": "smallunits/human/javelineer.png",
                  "attack": 25, "defense": 55, "matk": 0, "mdef": 10, "speed": 11, "carry": 30, "upkeep": 1, "pop": 1,
                  "cost": {"wood": 80, "stone": 30, "iron": 50, "food": 30}, "time": 130, "req": {"barracks": 3}},
    "scout_h":   {"race": "human", "name": "Разведчик", "img": "units/human/scout.png", "icon": "smallunits/human/scout.png",
                  "attack": 5, "defense": 10, "matk": 0, "mdef": 0, "speed": 30, "carry": 10, "upkeep": 1, "pop": 1, "spy": True,
                  "cost": {"wood": 40, "stone": 10, "iron": 30, "food": 40}, "time": 90, "req": {"barracks": 2, "guardtower": 1}},
    "mage":      {"race": "human", "name": "Чародей", "img": "units/human/mage.png", "icon": "smallunits/human/mage.png",
                  "attack": 10, "defense": 15, "matk": 70, "mdef": 50, "speed": 10, "carry": 15, "upkeep": 2, "pop": 1,
                  "cost": {"wood": 100, "stone": 60, "iron": 40, "food": 90}, "time": 300, "req": {"magacademy": 1}},
    "knight":    {"race": "human", "name": "Рыцарь", "img": "units/human/knight.png", "icon": "smallunits/human/knight.png",
                  "attack": 90, "defense": 60, "matk": 0, "mdef": 15, "speed": 20, "carry": 80, "upkeep": 3, "pop": 2,
                  "cost": {"wood": 140, "stone": 60, "iron": 220, "food": 120}, "time": 420, "req": {"stables": 1}},
    "paladin":   {"race": "human", "name": "Паладин", "img": "units/human/paladin.png", "icon": "smallunits/human/paladin.png",
                  "attack": 120, "defense": 110, "matk": 30, "mdef": 60, "speed": 18, "carry": 60, "upkeep": 4, "pop": 3,
                  "cost": {"wood": 220, "stone": 140, "iron": 340, "food": 200}, "time": 700, "req": {"stables": 5, "temple": 1}},
    "jin":       {"race": "human", "name": "Джин", "img": "units/human/jin.png", "icon": "smallunits/human/jin.png",
                  "attack": 60, "defense": 40, "matk": 150, "mdef": 120, "speed": 24, "carry": 30, "upkeep": 5, "pop": 3,
                  "cost": {"wood": 300, "stone": 260, "iron": 200, "food": 320}, "time": 900, "req": {"portal": 1}},
    # --- Эльфы ---
    "archer":    {"race": "elf", "name": "Эльф лучник", "img": "units/elf/archer.png", "icon": "smallunits/elf/archer.png",
                  "attack": 45, "defense": 30, "matk": 5, "mdef": 10, "speed": 14, "carry": 35, "upkeep": 1, "pop": 1,
                  "cost": {"wood": 80, "stone": 15, "iron": 50, "food": 35}, "time": 120, "req": {"barracks": 1}},
    "dancer":    {"race": "elf", "name": "Танцующий", "img": "units/elf/fighter.png", "icon": "smallunits/elf/fighter.png",
                  "attack": 55, "defense": 40, "matk": 10, "mdef": 15, "speed": 16, "carry": 30, "upkeep": 1, "pop": 1,
                  "cost": {"wood": 90, "stone": 25, "iron": 60, "food": 40}, "time": 150, "req": {"barracks": 3}},
    "scout_e":   {"race": "elf", "name": "Скаут", "img": "units/elf/scout.png", "icon": "smallunits/elf/scout.png",
                  "attack": 5, "defense": 10, "matk": 5, "mdef": 5, "speed": 34, "carry": 10, "upkeep": 1, "pop": 1, "spy": True,
                  "cost": {"wood": 50, "stone": 10, "iron": 20, "food": 40}, "time": 90, "req": {"barracks": 2, "guardtower": 1}},
    "creator":   {"race": "elf", "name": "Созидающая", "img": "units/elf/create.png", "icon": "smallunits/elf/create.png",
                  "attack": 10, "defense": 20, "matk": 75, "mdef": 60, "speed": 12, "carry": 15, "upkeep": 2, "pop": 1,
                  "cost": {"wood": 110, "stone": 50, "iron": 30, "food": 95}, "time": 300, "req": {"magacademy": 1}},
    "centaur":   {"race": "elf", "name": "Кентавр", "img": "units/elf/kenaur.png", "icon": "smallunits/elf/kenaur.png",
                  "attack": 85, "defense": 55, "matk": 0, "mdef": 20, "speed": 24, "carry": 90, "upkeep": 3, "pop": 2,
                  "cost": {"wood": 180, "stone": 50, "iron": 180, "food": 130}, "time": 420, "req": {"stables": 1}},
    "unicorn":   {"race": "elf", "name": "Единорог", "img": "units/elf/edinorog.png", "icon": "smallunits/elf/edinorog.png",
                  "attack": 100, "defense": 90, "matk": 60, "mdef": 90, "speed": 22, "carry": 50, "upkeep": 4, "pop": 3,
                  "cost": {"wood": 240, "stone": 120, "iron": 280, "food": 220}, "time": 700, "req": {"stables": 5, "temple": 1}},
    "ent":       {"race": "elf", "name": "Энт", "img": "units/elf/ent.png", "icon": "smallunits/elf/ent.png",
                  "attack": 160, "defense": 180, "matk": 20, "mdef": 80, "speed": 8, "carry": 120, "upkeep": 5, "pop": 4,
                  "cost": {"wood": 500, "stone": 200, "iron": 160, "food": 300}, "time": 1000, "req": {"portal": 1}},
    # --- Гномы ---
    "axeman":    {"race": "dwarv", "name": "Топорщик", "img": "units/dwarv/fighter.png", "icon": "smallunits/dwarv/fighter.png",
                  "attack": 50, "defense": 40, "matk": 0, "mdef": 5, "speed": 10, "carry": 50, "upkeep": 1, "pop": 1,
                  "cost": {"wood": 50, "stone": 30, "iron": 80, "food": 35}, "time": 130, "req": {"barracks": 1}},
    "arbalet":   {"race": "dwarv", "name": "Арбалетчик", "img": "units/dwarv/arbalet.png", "icon": "smallunits/dwarv/arbalet.png",
                  "attack": 60, "defense": 30, "matk": 0, "mdef": 10, "speed": 10, "carry": 30, "upkeep": 1, "pop": 1,
                  "cost": {"wood": 90, "stone": 30, "iron": 90, "food": 40}, "time": 160, "req": {"barracks": 3, "smith": 1}},
    "runepriest":{"race": "dwarv", "name": "Жрец рун", "img": "units/dwarv/elder.png", "icon": "smallunits/dwarv/elder.png",
                  "attack": 15, "defense": 25, "matk": 65, "mdef": 70, "speed": 9, "carry": 20, "upkeep": 2, "pop": 1,
                  "cost": {"wood": 90, "stone": 80, "iron": 50, "food": 90}, "time": 300, "req": {"magacademy": 1}},
    "gryphon":   {"race": "dwarv", "name": "Грифон", "img": "units/dwarv/gryphon.png", "icon": "smallunits/dwarv/gryphon.png",
                  "attack": 95, "defense": 65, "matk": 10, "mdef": 25, "speed": 28, "carry": 70, "upkeep": 3, "pop": 2,
                  "cost": {"wood": 160, "stone": 90, "iron": 200, "food": 150}, "time": 450, "req": {"stables": 1}},
    "defender":  {"race": "dwarv", "name": "Защитник гор", "img": "units/dwarv/defender.png", "icon": "smallunits/dwarv/defender.png",
                  "attack": 60, "defense": 150, "matk": 10, "mdef": 70, "speed": 8, "carry": 40, "upkeep": 3, "pop": 2,
                  "cost": {"wood": 140, "stone": 220, "iron": 260, "food": 140}, "time": 600, "req": {"barracks": 7, "smith": 3}},
    "revolver":  {"race": "dwarv", "name": "Револьверщик", "img": "units/dwarv/revolver.png", "icon": "smallunits/dwarv/revolver.png",
                  "attack": 140, "defense": 70, "matk": 0, "mdef": 30, "speed": 12, "carry": 40, "upkeep": 4, "pop": 3,
                  "cost": {"wood": 200, "stone": 160, "iron": 400, "food": 180}, "time": 800, "req": {"workshop": 1}},
    "yeti":      {"race": "dwarv", "name": "Йетти", "img": "units/dwarv/yeti.png", "icon": "smallunits/dwarv/yeti.png",
                  "attack": 170, "defense": 160, "matk": 30, "mdef": 90, "speed": 10, "carry": 150, "upkeep": 6, "pop": 4,
                  "cost": {"wood": 340, "stone": 400, "iron": 300, "food": 380}, "time": 1100, "req": {"portal": 1}},
}

# Общие для всех рас служебные юниты
COMMON_UNITS = {
    "trader":    {"name": "Торговец", "img": "units/{race}/torg.png", "icon": "smallunits/{race}/torg.png",
                  "attack": 0, "defense": 5, "matk": 0, "mdef": 0, "speed": 16, "carry": 500, "upkeep": 1, "pop": 1, "civil": True,
                  "cost": {"wood": 120, "stone": 40, "iron": 60, "food": 80}, "time": 240, "req": {"market": 1}},
    "settler":   {"name": "Путешественник", "img": "units/{race}/traveler.png", "icon": "smallunits/{race}/traveler.png",
                  "attack": 0, "defense": 10, "matk": 0, "mdef": 0, "speed": 8, "carry": 100, "upkeep": 2, "pop": 5, "civil": True,
                  "cost": {"wood": 800, "stone": 800, "iron": 600, "food": 900}, "time": 1800, "req": {"traveler": 1}},
    "archeolog": {"name": "Археолог", "img": "units/{race}/arheolog.png", "icon": "smallunits/{race}/arheolog.png",
                  "attack": 0, "defense": 5, "matk": 0, "mdef": 5, "speed": 12, "carry": 30, "upkeep": 1, "pop": 1, "civil": True,
                  "cost": {"wood": 150, "stone": 90, "iron": 60, "food": 120}, "time": 400, "req": {"archcamp": 1}},
    "rebel":     {"name": "Бунтарь", "img": "units/{race}/buntar.png", "icon": "smallunits/{race}/buntar.png",
                  "attack": 20, "defense": 15, "matk": 0, "mdef": 0, "speed": 12, "carry": 25, "upkeep": 1, "pop": 1,
                  "cost": {"wood": 40, "stone": 20, "iron": 30, "food": 30}, "time": 80, "req": {"townhall": 1}},
    "sage":      {"name": "Мудрец", "img": "units/{race}/wisdom.png", "icon": "smallunits/{race}/wisdom.png",
                  "attack": 0, "defense": 5, "matk": 10, "mdef": 20, "speed": 10, "carry": 10, "upkeep": 2, "pop": 1, "civil": True,
                  "cost": {"wood": 100, "stone": 80, "iron": 40, "food": 140}, "time": 500, "req": {"sagehouse": 1}},
}

def units_for_race(race):
    """Все юниты, доступные расе (расовые + общие с подставленными путями картинок)."""
    out = {}
    for uid, u in UNITS.items():
        if u["race"] == race:
            out[uid] = u
    for uid, u in COMMON_UNITS.items():
        u2 = dict(u)
        u2["img"] = u["img"].format(race=race)
        u2["icon"] = u["icon"].format(race=race)
        u2["race"] = race
        out[uid] = u2
    return out

# ---------------------------------------------------------------------------
# Науки (университет). Эффект в % за уровень.
# ---------------------------------------------------------------------------
SCIENCES = {
    "economy":  {"name": "Экономика",  "img": "smallicon/Ekoscience.png", "max": 10, "effect": "Добыча ресурсов +3%/ур.",
                 "cost": {"wood": 400, "stone": 300, "iron": 200, "food": 300}, "time": 900},
    "engineer": {"name": "Инженерия",  "img": "smallicon/Engscience.png", "max": 10, "effect": "Скорость стройки +3%/ур.",
                 "cost": {"wood": 300, "stone": 400, "iron": 350, "food": 200}, "time": 900},
    "philosophy":{"name": "Философия", "img": "smallicon/Fhiscience.png", "max": 10, "effect": "Опыт генерала +5%/ур.",
                 "cost": {"wood": 350, "stone": 250, "iron": 200, "food": 400}, "time": 900},
    "warfare":  {"name": "Военное дело","img": "smallicon/Warscience.png", "max": 10, "effect": "Атака и защита войск +2%/ур.",
                 "cost": {"wood": 300, "stone": 300, "iron": 500, "food": 300}, "time": 1200},
}
SCI_COST_GROWTH = 1.7
SCI_TIME_GROWTH = 1.5

# ---------------------------------------------------------------------------
# Артефакты (находятся в экспедициях, активируются в Башне артефактов).
# ---------------------------------------------------------------------------
ARTIFACTS = {
    "bat":     {"name": "Крыло летучей мыши", "img": "smallicon/artefacts/artefakt_bat.png",
                "effect": "Скорость армий +15%", "mod": {"speed": 0.15}},
    "dragon":  {"name": "Клык дракона", "img": "smallicon/artefacts/artefakt_dragon.png",
                "effect": "Атака армий +10%", "mod": {"attack": 0.10}},
    "spider":  {"name": "Амулет паука", "img": "smallicon/artefacts/artefakt_spider.png",
                "effect": "Защита армий +10%", "mod": {"defense": 0.10}},
    "vampire": {"name": "Кровь вампира", "img": "smallicon/artefacts/artefakt_wampire_blood.png",
                "effect": "Потери в бою -10%", "mod": {"losses": -0.10}},
}
EXPEDITION_TIME = 1800      # базовое время экспедиции, сек
EXPEDITION_FIND = 0.35      # шанс найти артефакт

# ---------------------------------------------------------------------------
# Генерал: опыт за бой, уровни, бонусы.
# ---------------------------------------------------------------------------
GENERAL_XP_LEVEL = [0, 100, 250, 500, 900, 1500, 2400, 3600, 5200, 7200, 10000,
                    13500, 18000, 23500, 30000, 38000, 48000, 60000, 75000, 93000]
GENERAL_ATK_PER_LVL = 0.02   # +2% атаки армии за уровень генерала
GENERAL_DEF_PER_LVL = 0.02
GENERAL_SKILLS = {
    "assault":  {"name": "Штурм",       "effect": "+4% атаки за очко"},
    "shield":   {"name": "Щит",         "effect": "+4% защиты за очко"},
    "logistics":{"name": "Логистика",   "effect": "+6% скорости за очко"},
    "plunder":  {"name": "Мародёрство", "effect": "+8% добычи за очко"},
}

# ---------------------------------------------------------------------------
# Религии (храм)
# ---------------------------------------------------------------------------
RELIGIONS = {
    "sun":   {"name": "Культ Солнца",  "effect": "Добыча еды +10%", "mod": {"food": 0.10}},
    "moon":  {"name": "Культ Луны",    "effect": "Маг. атака +10%", "mod": {"matk": 0.10}},
    "earth": {"name": "Культ Земли",   "effect": "Защита стен +15%", "mod": {"wall": 0.15}},
    "war":   {"name": "Культ Войны",   "effect": "Атака +5%, потери +5%", "mod": {"attack": 0.05, "losses": 0.05}},
}

# Медали залов славы (иконки из bonus_status)
MEDALS = {
    "attack":  {"name": "За доблесть",   "imgs": ["smallicon/bonus_status/medalbronze.png", "smallicon/bonus_status/medalsiver.png", "smallicon/bonus_status/medalgold.png"]},
    "defense": {"name": "За оборону",    "imgs": ["smallicon/bonus_status/Crossbronze.png", "smallicon/bonus_status/Crosssilver.png", "smallicon/bonus_status/Crossgold.png"]},
    "economy": {"name": "За хозяйство",  "imgs": ["smallicon/bonus_status/torbabronze.png", "smallicon/bonus_status/torbagold.png", "smallicon/bonus_status/torbagold.png"]},
    "rating":  {"name": "Владыка",       "imgs": ["smallicon/bonus_status/coronalbronze.png", "smallicon/bonus_status/coronalsilver.png", "smallicon/bonus_status/coronalgold.png"]},
    "rank":    {"name": "Ранг альянса",  "imgs": ["smallicon/bonus_status/rangbronze.png", "smallicon/bonus_status/rangsilver.png", "smallicon/bonus_status/ranggold.png"]},
}

SMILES = ["smile", "sad", "angry", "kiss", "heart", "wok", "notund", "Uvula"]

# ---------------------------------------------------------------------------
# Формулы
# ---------------------------------------------------------------------------
def build_cost(bid, lvl):
    """Стоимость постройки уровня lvl (1-based)."""
    base = BUILDINGS[bid]["cost"]
    k = COST_GROWTH ** (lvl - 1)
    return {r: int(base[r] * k) for r in RESOURCES}

def build_time(bid, lvl, townhall_lvl, race, sci_eng=0):
    t = BUILDINGS[bid]["time"] * (TIME_GROWTH ** (lvl - 1))
    t *= RACES[race]["build_k"]
    t *= max(0.3, 1.0 - 0.04 * townhall_lvl)      # ратуша ускоряет стройку
    t *= max(0.5, 1.0 - 0.03 * sci_eng)           # наука «Инженерия»
    return max(5, t / SPEED)

def production_per_hour(bid, lvl, race, sci_eco=0, religion=None):
    b = BUILDINGS[bid]
    if "prod" not in b or lvl <= 0:
        return 0.0
    p = PROD_BASE * b.get("prod_k", 1.0) * (PROD_GROWTH ** (lvl - 1)) * lvl ** 0.15
    p *= RACES[race]["prod_k"]
    p *= 1.0 + 0.03 * sci_eco
    if religion == "sun" and b["prod"] == "food":
        p *= 1.10
    return p * SPEED

def storage_capacity(lvl):
    return int(BASE_STORAGE * (STORAGE_GROWTH ** lvl))

def hide_capacity(lvl):
    return int(BASE_HIDE * (HIDE_GROWTH ** lvl)) if lvl > 0 else 0

def houses_capacity(bid, lvl):
    return BUILDINGS[bid].get("houses", 0) * lvl

def train_cost(uid, count):
    u = ALL_UNITS[uid]
    return {r: u["cost"][r] * count for r in RESOURCES}

def train_time(uid, count, race, barracks_lvl=1):
    u = ALL_UNITS[uid]
    t = u["time"] * count * RACES[race]["train_k"]
    t *= max(0.4, 1.0 - 0.03 * barracks_lvl)
    return max(3, t / SPEED)

def science_cost(sid, lvl):
    base = SCIENCES[sid]["cost"]
    k = SCI_COST_GROWTH ** (lvl - 1)
    return {r: int(base[r] * k) for r in RESOURCES}

def science_time(sid, lvl):
    return max(10, SCIENCES[sid]["time"] * (SCI_TIME_GROWTH ** (lvl - 1)) / SPEED)

def general_level(xp):
    lvl = 0
    for i, need in enumerate(GENERAL_XP_LEVEL):
        if xp >= need:
            lvl = i
    return lvl

ALL_UNITS = {}
for _r in RACES:
    ALL_UNITS.update(units_for_race(_r))

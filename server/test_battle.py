# -*- coding: utf-8 -*-
"""Юнит-тесты боевого ядра: контр-классы, осада, стойки, тактики.

Запуск: python3 server/test_battle.py
Ядро battle_core — чистая математика, БД не нужна.
"""
import os, random, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import game_data as G
from engine import battle_core, group_power, army_siege_power

PASSED = 0

def check(name, cond, detail=""):
    global PASSED
    if not cond:
        print("FAIL", name, detail)
        sys.exit(1)
    PASSED += 1
    print("PASS", name)

def avg_battles(att, dfn, ctx, n=60):
    """Средние результаты по n боям (сглаживаем удачу)."""
    wins = a_dead = d_dead = wall = 0.0
    for i in range(n):
        r = battle_core(att, dfn, ctx, rnd=random.Random(i * 7919))
        wins += 1 if r["win"] else 0
        a_dead += sum(r["att_dead"].values())
        d_dead += sum(r["def_dead"].values())
        wall += r["wall_after"]
    return {"win_rate": wins / n, "att_dead": a_dead / n, "def_dead": d_dead / n,
            "wall": wall / n}

BASE = {"att_k": 1.0, "def_k": 1.0, "wall": 0, "stance": "wall",
        "formation": "balance", "kind": "attack"}

# --- 1. Контры: копейщики против кавалерии сильнее, чем против пехоты той же цены
pikes = {"javelineer": 20}
power_vs_cav = group_power(pikes, "att", {"knight": 10})
power_vs_inf = group_power(pikes, "att", {"swordman": 20})
check("копейщики получают бонус против кавалерии",
      power_vs_cav > power_vs_inf * 1.3,
      f"{power_vs_cav:.0f} vs {power_vs_inf:.0f}")

# --- 2. Кавалерия рвёт стрелков и магов
cav_vs_range = group_power({"knight": 10}, "att", {"arbalet": 20})
cav_vs_pike = group_power({"knight": 10}, "att", {"javelineer": 20})
check("кавалерия сильнее против стрелков, чем против копий",
      cav_vs_range > cav_vs_pike, f"{cav_vs_range:.0f} vs {cav_vs_pike:.0f}")

# --- 3. Валькирия — анти-маг
valk_vs_mage = group_power({"valkiriya": 5}, "att", {"mage": 20})
valk_vs_inf = group_power({"valkiriya": 5}, "att", {"swordman": 20})
check("валькирия сильнее против магов", valk_vs_mage > valk_vs_inf * 1.4,
      f"{valk_vs_mage:.0f} vs {valk_vs_inf:.0f}")

# --- 4. Равные силы, стены помогают обороне
r_nowall = avg_battles({"swordman": 30}, {"swordman": 30}, dict(BASE))
r_wall10 = avg_battles({"swordman": 30}, {"swordman": 30}, dict(BASE, wall=10))
check("без стен равный бой ~50/50", 0.25 < r_nowall["win_rate"] < 0.75,
      f"{r_nowall['win_rate']:.2f}")
check("стены ур.10 резко снижают шансы атакующего",
      r_wall10["win_rate"] < r_nowall["win_rate"] - 0.2,
      f"{r_wall10['win_rate']:.2f} vs {r_nowall['win_rate']:.2f}")

# --- 5. Осада ломает стены и уравнивает шансы (у порога перелома боя)
plain_army = {"swordman": 55}
siege_army = {"swordman": 55, "katapulta": 8}
r_plain = avg_battles(plain_army, {"swordman": 30}, dict(BASE, wall=10))
r_siege = avg_battles(siege_army, {"swordman": 30}, dict(BASE, wall=10))
check("катапульты сносят стены за бой", r_siege["wall"] < 6.5, f"стена после: {r_siege['wall']:.1f}")
check("с осадой шансы против стен заметно лучше",
      r_siege["win_rate"] > r_plain["win_rate"] + 0.15,
      f"{r_siege['win_rate']:.2f} vs {r_plain['win_rate']:.2f}")

# --- 6. Набег ломает стены вдвое слабее штурма
r_raid = avg_battles(siege_army, {"swordman": 30}, dict(BASE, wall=10, kind="raid"))
check("в набеге стены страдают меньше", r_raid["wall"] > r_siege["wall"] + 1.5,
      f"{r_raid['wall']:.1f} vs {r_siege['wall']:.1f}")

# --- 7. Тактики: клин добавляет атаки и потерь, черепаха бережёт солдат
r_wedge = avg_battles({"swordman": 30}, {"swordman": 30}, dict(BASE, formation="wedge"))
r_turtle = avg_battles({"swordman": 30}, {"swordman": 30}, dict(BASE, formation="turtle"))
check("клин выигрывает чаще ровного строя", r_wedge["win_rate"] > r_nowall["win_rate"],
      f"{r_wedge['win_rate']:.2f} vs {r_nowall['win_rate']:.2f}")
check("черепаха теряет меньше клина", r_turtle["att_dead"] < r_wedge["att_dead"],
      f"{r_turtle['att_dead']:.1f} vs {r_wedge['att_dead']:.1f}")

# --- 8. Стойка «Скрытность» гарантирует выживание половины армии
r = battle_core({"knight": 50}, {"swordman": 20}, dict(BASE, stance="hide"),
                rnd=random.Random(1))
survivors = sum(r["def_alive"].values())
check("скрытность спасает минимум спрятанную половину", survivors >= 10,
      f"выжило {survivors} из 20")

# --- 9. Вылазка полезна без стен, вредна с высокими стенами
r_sally_nowall = avg_battles({"swordman": 30}, {"swordman": 30}, dict(BASE, stance="sally"))
check("вылазка без стен обороняется лучше", r_sally_nowall["win_rate"] < r_nowall["win_rate"] + 0.05,
      f"{r_sally_nowall['win_rate']:.2f}")
r_sally_wall = avg_battles({"swordman": 48}, {"swordman": 30}, dict(BASE, stance="sally", wall=10))
r_wall_wall = avg_battles({"swordman": 48}, {"swordman": 30}, dict(BASE, stance="wall", wall=10))
check("вылазка при высоких стенах хуже обороны за стенами",
      r_sally_wall["win_rate"] > r_wall_wall["win_rate"] + 0.1,
      f"атакующему легче: {r_sally_wall['win_rate']:.2f} vs {r_wall_wall['win_rate']:.2f}")

# --- 10. Разгромное превосходство: победа быстрая и почти без потерь
r_stomp = avg_battles({"knight": 60}, {"rebel": 5}, dict(BASE))
check("подавляющая сила побеждает всегда", r_stomp["win_rate"] == 1.0)
check("и почти без потерь", r_stomp["att_dead"] < 2, f"{r_stomp['att_dead']:.2f}")

# --- 11. Пустой замок: победа без потерь, но осада всё равно ломает стены
r = battle_core({"katapulta": 5, "swordman": 5}, {}, dict(BASE, wall=6), rnd=random.Random(2))
check("пустой замок берётся без потерь", r["win"] and not r["att_dead"])
check("осада ломает стены и пустого замка", r["wall_after"] < 6, f"{r['wall_after']:.1f}")

# --- 12. Мораль: множитель def_k реально работает
r_morale = avg_battles({"swordman": 30}, {"swordman": 30}, dict(BASE, def_k=1.25))
check("бонус морали усиливает оборону", r_morale["win_rate"] < r_nowall["win_rate"],
      f"{r_morale['win_rate']:.2f} vs {r_nowall['win_rate']:.2f}")

# --- 13. Осадная мощь армий считается корректно
check("осадная мощь: 6 катапульт + гигант",
      army_siege_power({"katapulta": 6, "giant": 1, "swordman": 10}) == 63)

# --- 14. Отчёт по раундам заполнен
r = battle_core({"swordman": 25}, {"javelineer": 20}, dict(BASE, wall=3), rnd=random.Random(3))
check("в отчёте есть раунды с деталями",
      len(r["rounds"]) >= 1 and all("att_loss" in x and "pa" in x for x in r["rounds"]))

print(f"\nБОЕВОЕ ЯДРО: {PASSED} проверок пройдено")

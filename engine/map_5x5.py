from __future__ import annotations

import random
from dataclasses import dataclass, field

from engine.models import Device, Element, Monster, Obstacle, TerrainPatch, VendingMachine

GRID_N = 5
CELL_SIZE = 100.0
MAP_SIZE = GRID_N * CELL_SIZE  # 500m x 500m (10-15 分鐘吃雞戰場規模)

# 5x5 區域生態矩陣 (依據 docs/map-5x5-design.md)
ZONE_LAYOUT: list[list[str]] = [
    ["FOREST", "CITY", "HIGHGROUND", "WETLAND", "FOREST"],
    ["WETLAND", "CITY", "CONTEST", "CITY", "HIGHGROUND"],
    ["HIGHGROUND", "CONTEST", "BOSS_PLAZA", "CONTEST", "WETLAND"],
    ["CITY", "FOREST", "CONTEST", "SCRAPYARD", "FOREST"],
    ["FOREST", "WETLAND", "HIGHGROUND", "CITY", "SCRAPYARD"],
]

# 兩套縮圈節奏：由外到內依序預告、倒數掉落
# 外環 16 格 -> 次環 8 格 -> 中心 1 格
OUTER_RING = [
    (0, 0), (0, 1), (0, 2), (0, 3), (0, 4),
    (1, 4), (2, 4), (3, 4), (4, 4),
    (4, 3), (4, 2), (4, 1), (4, 0),
    (3, 0), (2, 0), (1, 0),
]
MID_RING = [
    (1, 1), (1, 2), (1, 3),
    (2, 3), (3, 3), (3, 2),
    (3, 1), (2, 1),
]
CENTER_CELL = (2, 2)


@dataclass
class ArenaMap:
    grid_status: list[list[str]] = field(default_factory=lambda: [["SAFE"] * GRID_N for _ in range(GRID_N)])
    grid_countdown: list[list[int]] = field(default_factory=lambda: [[0] * GRID_N for _ in range(GRID_N)])
    obstacles: list[Obstacle] = field(default_factory=list)
    devices: list[Device] = field(default_factory=list)
    terrains: list[TerrainPatch] = field(default_factory=list)
    vending_machines: list[VendingMachine] = field(default_factory=list)
    monsters: list[Monster] = field(default_factory=list)
    collapse_schedule: list[list[tuple[int, int]]] = field(default_factory=list)

    @staticmethod
    def cell_of(x: float, y: float) -> tuple[int, int]:
        col = max(0, min(GRID_N - 1, int(x // CELL_SIZE)))
        row = max(0, min(GRID_N - 1, int(y // CELL_SIZE)))
        return row, col

    @staticmethod
    def cell_center(row: int, col: int) -> tuple[float, float]:
        return (col + 0.5) * CELL_SIZE, (row + 0.5) * CELL_SIZE

    def is_cell_safe_after(self, row: int, col: int) -> bool:
        return self.grid_status[row][col] == "SAFE"

    def safe_cells(self, exclude_warning: bool = False) -> list[tuple[int, int]]:
        cells = []
        for r in range(GRID_N):
            for c in range(GRID_N):
                st = self.grid_status[r][c]
                if exclude_warning:
                    if st == "SAFE":
                        cells.append((r, c))
                elif st != "DROPPED":
                    cells.append((r, c))
        return cells


def build_collapse_schedule(mode: str = "COMPACT", rng: random.Random | None = None) -> list[list[tuple[int, int]]]:
    rng = rng or random.Random(42)
    outer = list(OUTER_RING)
    mid = list(MID_RING)
    rng.shuffle(outer)
    rng.shuffle(mid)

    if mode == "STANDARD":
        # 6 -> 6 -> 5 -> 4 -> 3 -> 2 -> 死鬥 (前 4 輪外環+中環共 24 格依 6,6,5,4,3 剩餘進死鬥)
        # 25 格扣到剩 1 格共 24 格：6 + 6 + 5 + 4 + 3 = 24
        seq = outer + mid
        return [
            seq[0:6],
            seq[6:12],
            seq[12:17],
            seq[17:21],
            seq[21:24],
        ]
    # COMPACT: 12 -> 9 -> 3 (留中心 1 格死鬥；合起來涵蓋外環 16 + 次環 8 = 24 格)
    return [
        outer[0:12],
        outer[12:16] + mid[0:5],
        mid[5:8],
    ]


def generate_arena_map(schedule_mode: str = "COMPACT", seed: int = 42) -> ArenaMap:
    rng = random.Random(seed)
    arena = ArenaMap()
    arena.collapse_schedule = build_collapse_schedule(schedule_mode, rng)

    obs_idx = 0
    dev_idx = 0
    ter_idx = 0
    mon_idx = 0

    for r in range(GRID_N):
        for c in range(GRID_N):
            zone = ZONE_LAYOUT[r][c]
            cx, cy = arena.cell_center(r, c)

            if zone == "FOREST":
                # 森林區：大面積雙層草叢埋伏帶 + 林木群 + 戰術木箱
                arena.terrains.append(TerrainPatch(f"ter_{ter_idx}", "GRASS", cx - 20.0, cy - 16.0, 20.0))
                ter_idx += 1
                arena.terrains.append(TerrainPatch(f"ter_{ter_idx}", "GRASS", cx + 18.0, cy + 14.0, 19.0))
                ter_idx += 1
                arena.terrains.append(TerrainPatch(f"ter_{ter_idx}", "GRASS", cx + 4.0, cy - 22.0, 14.0))
                ter_idx += 1
                for tx, ty in [(-28.0, 22.0), (26.0, -24.0), (-24.0, -28.0), (28.0, 24.0)]:
                    arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + tx, cy + ty, 5.5, 5.5, is_high=True, destructible=False, kind="TREE", elev_h=7.5))
                    obs_idx += 1
                for bx, by in [(-8.0, 8.0), (8.0, -8.0)]:
                    arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + bx, cy + by, 4.0, 4.0, is_high=False, destructible=True, hp=60.0, kind="CRATE", elev_h=1.8))
                    obs_idx += 1

            elif zone == "WETLAND":
                # 濕地區：大型湖泊 + 副水池 + 雙消防栓（電/冰元素連鎖高發區）
                arena.terrains.append(TerrainPatch(f"ter_{ter_idx}", "WATER", cx, cy, 26.0))
                ter_idx += 1
                arena.terrains.append(TerrainPatch(f"ter_{ter_idx}", "WATER", cx - 22.0, cy + 20.0, 14.0))
                ter_idx += 1
                arena.devices.append(Device(f"dev_{dev_idx}", "HYDRANT", cx - 25.0, cy + 16.0))
                dev_idx += 1
                arena.devices.append(Device(f"dev_{dev_idx}", "HYDRANT", cx + 15.0, cy - 22.0))
                dev_idx += 1
                for bx, by in [(22.0, -18.0), (-22.0, -18.0), (22.0, 18.0)]:
                    arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + bx, cy + by, 5.0, 4.0, is_high=False, destructible=True, hp=70.0, kind="CRATE", elev_h=1.8))
                    obs_idx += 1

            elif zone == "CITY":
                # 城市街區：四角街角高樓（可跳躍/飛行登頂）+ 十字路口戰術木箱 + 街頭汽車/電線/消防栓
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx - 26.0, cy - 24.0, 12.0, 11.0, is_high=True, destructible=False, kind="BUILDING", elev_h=9.6))
                obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + 26.0, cy + 22.0, 11.0, 10.0, is_high=True, destructible=False, kind="BUILDING", elev_h=11.0))
                obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + 25.0, cy - 24.0, 10.0, 9.0, is_high=True, destructible=False, kind="BUILDING", elev_h=8.4))
                obs_idx += 1
                # 道路兩側戰術 L 型半掩體（卡視野與對槍）
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx - 12.0, cy + 12.0, 5.5, 3.0, is_high=False, destructible=True, hp=65.0, kind="CRATE", elev_h=1.8))
                obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + 12.0, cy - 12.0, 3.0, 5.5, is_high=False, destructible=True, hp=65.0, kind="CRATE", elev_h=1.8))
                obs_idx += 1
                arena.devices.append(Device(f"dev_{dev_idx}", "CAR", cx + 8.0, cy - 4.0, radius=2.6))
                dev_idx += 1
                wire1 = f"dev_{dev_idx}"
                wire2 = f"dev_{dev_idx + 1}"
                arena.devices.append(Device(wire1, "WIRE", cx + 16.0, cy + 12.0, radius=3.0, linked_ids=[wire2]))
                arena.devices.append(Device(wire2, "WIRE", cx - 4.0, cy + 20.0, radius=3.0, linked_ids=[wire1]))
                dev_idx += 2
                arena.devices.append(Device(f"dev_{dev_idx}", "HYDRANT", cx - 18.0, cy + 18.0))
                dev_idx += 1

            elif zone == "SCRAPYARD":
                # 廢料場：平行貨櫃走廊（高 3.8m 跳躍可登頂）+ 4 台可爆汽車 + 可破壞鐵箱
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx - 18.0, cy - 12.0, 14.0, 5.5, is_high=True, destructible=False, kind="WALL", elev_h=3.8))
                obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + 18.0, cy + 12.0, 14.0, 5.5, is_high=True, destructible=False, kind="WALL", elev_h=3.8))
                obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx - 16.0, cy + 22.0, 6.0, 12.0, is_high=True, destructible=False, kind="WALL", elev_h=3.8))
                obs_idx += 1
                for bx, by in [(0.0, 0.0), (16.0, -16.0)]:
                    arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + bx, cy + by, 4.5, 4.5, is_high=False, destructible=True, hp=55.0, kind="CRATE", elev_h=1.8))
                    obs_idx += 1
                for dx, dy in [(6.0, -8.0), (-6.0, 12.0), (20.0, -20.0), (-22.0, -24.0)]:
                    arena.devices.append(Device(f"dev_{dev_idx}", "CAR", cx + dx, cy + dy, radius=2.6))
                    dev_idx += 1

            elif zone == "HIGHGROUND":
                # 高地區：階梯式制高台（2.0m -> 3.6m -> 5.2m 依序相鄰，普通跳躍可兩段跳登頂，高處享額外視野與射程優勢）
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + 1.0, cy, 13.0, 13.0, is_high=True, destructible=False, kind="WALL", elev_h=5.2))
                obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx - 10.5, cy, 9.0, 10.0, is_high=True, destructible=False, kind="WALL", elev_h=3.6))
                obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx - 19.0, cy, 8.0, 8.0, is_high=False, destructible=False, kind="CRATE", elev_h=2.0))
                obs_idx += 1

            elif zone == "CONTEST":
                # 交戰爭奪區：中央對稱四方掩體群（形成攻防十字戰壕）+ 轉角可爆車
                for dx, dy in [(-10.0, -10.0), (10.0, -10.0), (-10.0, 10.0), (10.0, 10.0)]:
                    arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + dx, cy + dy, 5.5, 4.0, is_high=False, destructible=True, hp=80.0, kind="CRATE", elev_h=1.8))
                    obs_idx += 1
                arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + 24.0, cy - 22.0, 9.0, 9.0, is_high=True, destructible=False, kind="BUILDING", elev_h=8.8))
                obs_idx += 1
                arena.devices.append(Device(f"dev_{dev_idx}", "CAR", cx + 18.0, cy + 18.0, radius=2.6))
                dev_idx += 1

            elif zone == "BOSS_PLAZA":
                # 中央 BOSS 廣場：4 座對稱高石台（4.1m 可跳躍登頂躲 BOSS 地面衝擊波）
                for dx, dy in [(-24.0, -24.0), (24.0, -24.0), (-24.0, 24.0), (24.0, 24.0)]:
                    arena.obstacles.append(Obstacle(f"obs_{obs_idx}", cx + dx, cy + dy, 8.0, 8.0, is_high=True, destructible=False, kind="WALL", elev_h=4.1))
                    obs_idx += 1

            # 交戰區（4 個次環核心格）額外配置區域元素菁英怪
            if zone == "CONTEST":
                ex, ey = cx - 18.0, cy - 16.0
                elite_elem_map = {
                    (1, 2): Element.FIRE,
                    (2, 1): Element.WATER,
                    (2, 3): Element.ELECTRIC,
                    (3, 2): Element.ICE,
                }
                e_elem = elite_elem_map.get((r, c), Element.FIRE)
                arena.monsters.append(
                    Monster(
                        id=f"elite_{r}_{c}",
                        is_boss=False,
                        is_elite=True,
                        kind="ELITE",
                        element=e_elem,
                        x=ex,
                        y=ey,
                        hp=150.0,
                        max_hp=150.0,
                        atk=15.0,
                        reward_coins=48,
                        home_x=ex,
                        home_y=ey,
                    )
                )

            # 零散怪物（元素怪 / 遠程砲手 / 衝鋒怪 / 一般巡邏怪，依區域生態配置）
            if zone != "BOSS_PLAZA":
                zone_mob_profiles = {
                    "FOREST": [("ELEMENTAL", Element.WIND), ("CHARGER", Element.NONE)],
                    "WETLAND": [("ELEMENTAL", Element.WATER), ("ELEMENTAL", Element.ICE)],
                    "CITY": [("ELEMENTAL", Element.ELECTRIC), ("RANGED", Element.NONE)],
                    "SCRAPYARD": [("ELEMENTAL", Element.FIRE), ("CHARGER", Element.NONE)],
                    "HIGHGROUND": [("RANGED", Element.WIND), ("RANGED", Element.ELECTRIC)],
                    "CONTEST": [("CHARGER", Element.NONE), ("ELEMENTAL", Element.FIRE)],
                }
                profiles = zone_mob_profiles.get(zone, [("NORMAL", Element.NONE)])
                count = 2 if rng.random() < 0.65 else 1
                for m_slot in range(count):
                    mx, my = cx, cy
                    for _attempt in range(12):
                        tx = max(6.0, min(MAP_SIZE - 6.0, cx + rng.uniform(-30.0, 30.0)))
                        ty = max(6.0, min(MAP_SIZE - 6.0, cy + rng.uniform(-30.0, 30.0)))
                        if not any(
                            abs(tx - o.x) <= o.width * 0.5 + 1.5 and abs(ty - o.y) <= o.height * 0.5 + 1.5
                            for o in arena.obstacles
                        ):
                            mx, my = tx, ty
                            break
                    mkind, melem = profiles[m_slot % len(profiles)]
                    base_hp = 72.0 if mkind == "ELEMENTAL" else (58.0 if mkind == "RANGED" else 68.0)
                    base_atk = 10.5 if mkind in ("ELEMENTAL", "CHARGER") else 9.5
                    coins = (20 if schedule_mode == "STANDARD" else 22) if mkind == "ELEMENTAL" else (12 if schedule_mode == "STANDARD" else 14)
                    arena.monsters.append(
                        Monster(
                            id=f"mob_{mon_idx}",
                            is_boss=False,
                            kind=mkind,
                            element=melem,
                            x=mx,
                            y=my,
                            hp=base_hp,
                            max_hp=base_hp,
                            atk=base_atk,
                            reward_coins=coins,
                            home_x=mx,
                            home_y=my,
                        )
                    )
                    mon_idx += 1

    # 每兩個地點一處交換所（有螢幕的販賣機）：25 格共配置 12 處
    vm_pairs = [
        ((0, 0), (0, 1)), ((0, 2), (0, 3)), ((0, 4), (1, 4)),
        ((1, 0), (2, 0)), ((1, 1), (1, 2)), ((1, 3), (2, 3)),
        ((2, 1), (3, 1)), ((2, 4), (3, 4)), ((3, 0), (4, 0)),
        ((3, 2), (3, 3)), ((4, 1), (4, 2)), ((4, 3), (4, 4)),
    ]
    for idx, (a, b) in enumerate(vm_pairs):
        ax, ay = arena.cell_center(*a)
        bx, by = arena.cell_center(*b)
        arena.vending_machines.append(
            VendingMachine(
                id=f"vm_{idx}",
                x=(ax + bx) / 2.0,
                y=(ay + by) / 2.0,
                grid_pair=f"{a}-{b}",
            )
        )

    return arena

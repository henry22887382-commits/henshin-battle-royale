from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field

from engine.models import Device, Element, Monster, Obstacle, TerrainPatch, VendingMachine
from engine.world_objects import DEVICE_DEFS, OBSTACLE_DEFS, ZONE_BLUEPRINTS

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
            bp = ZONE_BLUEPRINTS.get(zone, {})

            # 1. 區域地形
            for dx, dy, t_kind, rad in bp.get("terrains", ()):
                arena.terrains.append(TerrainPatch(f"ter_{ter_idx}", t_kind, cx + dx, cy + dy, rad))
                ter_idx += 1

            # 2. 區域立體結構與掩體（建築 / 階梯高台 / 斜坡 / 天橋 / 遺址石柱 / 林木 / 掩體箱）
            for dx, dy, w, h, o_kind, elev_h, ov in bp.get("obstacles", ()):
                o_def = OBSTACLE_DEFS.get(o_kind, OBSTACLE_DEFS["CRATE"])
                is_high = ov.get("is_high", o_def.default_is_high)
                destructible = ov.get("destructible", o_def.default_destructible)
                hp = ov.get("hp", o_def.default_hp)
                base_elev = ov.get("base_elev", 0.0)
                ramp_dir = ov.get("ramp_dir", "")
                style = ov.get("style", "")
                rot = ov.get("rot", 0)
                arena.obstacles.append(
                    Obstacle(
                        id=f"obs_{obs_idx}",
                        x=cx + dx,
                        y=cy + dy,
                        width=w,
                        height=h,
                        is_high=is_high,
                        destructible=destructible,
                        hp=hp,
                        kind=o_kind,
                        elev_h=elev_h,
                        base_elev=base_elev,
                        ramp_dir=ramp_dir,
                        style=style,
                        rot=rot,
                        max_hp=hp,
                    )
                )
                obs_idx += 1

            # 3. 區域互動裝置（汽車 / 消防栓 / 彈跳氣墊 / 油桶 / 液態氮罐 / 充能塔 / 蒸汽噴口）
            for dx, dy, d_kind, ov in bp.get("devices", ()):
                d_def = DEVICE_DEFS.get(d_kind)
                rad = ov.get("radius", d_def.default_radius if d_def else 1.8)
                hp = ov.get("hp", d_def.destructible_hp if d_def else 0.0)
                arena.devices.append(
                    Device(
                        id=f"dev_{dev_idx}",
                        kind=d_kind,
                        x=cx + dx,
                        y=cy + dy,
                        radius=rad,
                        hp=hp,
                        elev_h=ov.get("elev_h", 0.0),
                        params=dict(ov.get("params", {})),
                    )
                )
                dev_idx += 1

            # 4. 串聯電線對
            for (ax, ay), (bx, by) in bp.get("wire_pairs", ()):
                wire1 = f"dev_{dev_idx}"
                wire2 = f"dev_{dev_idx + 1}"
                arena.devices.append(Device(wire1, "WIRE", cx + ax, cy + ay, radius=3.0, linked_ids=[wire2]))
                arena.devices.append(Device(wire2, "WIRE", cx + bx, cy + by, radius=3.0, linked_ids=[wire1]))
                dev_idx += 2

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
                eid = f"elite_{r}_{c}"
                arena.monsters.append(
                    Monster(
                        id=eid,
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
                        patrol_hash=zlib.crc32(eid.encode()),
                    )
                )

            # 零散怪物（元素怪 / 遠程砲手 / 衝鋒怪 / 一般巡邏怪，依區域藍圖配置）
            profiles = bp.get("mob_profiles", [])
            if profiles:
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
                    mid = f"mob_{mon_idx}"
                    arena.monsters.append(
                        Monster(
                            id=mid,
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
                            patrol_hash=zlib.crc32(mid.encode()),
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

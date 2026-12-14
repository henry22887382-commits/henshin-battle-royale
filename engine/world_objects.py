"""世界物件、地形、互動裝置與區域藍圖的單一真實來源（完全模組化註冊表）。

新增任何障礙物、地形、互動裝置或區域配置只需在此檔案登錄資料，
若需特殊互動行為再於 engine/world_behaviors.py 使用裝飾器註冊，零侵入模擬核心。
"""
from __future__ import annotations

from typing import Any

from engine.models import DeviceDef, Element, Obstacle, ObstacleDef, StatusType, TerrainDef


OBSTACLE_DEFS: dict[str, ObstacleDef] = {
    "BUILDING": ObstacleDef(
        kind="BUILDING",
        name="高樓建築",
        standable=True,
        blocks_air=False,
        default_is_high=True,
        default_destructible=False,
        default_elev_h=9.6,
    ),
    "WALL": ObstacleDef(
        kind="WALL",
        name="高牆／貨櫃",
        standable=True,
        blocks_air=False,
        default_is_high=True,
        default_destructible=False,
        default_elev_h=3.8,
    ),
    "TERRACE": ObstacleDef(
        kind="TERRACE",
        name="石造高台",
        standable=True,
        blocks_air=False,
        default_is_high=True,
        default_destructible=False,
        default_elev_h=3.6,
    ),
    "RAMP": ObstacleDef(
        kind="RAMP",
        name="斜坡階梯",
        standable=True,
        blocks_air=False,
        is_ramp=True,
        default_is_high=False,
        default_destructible=False,
        default_elev_h=2.0,
    ),
    "BRIDGE": ObstacleDef(
        kind="BRIDGE",
        name="高架天橋",
        standable=True,
        blocks_air=False,
        is_bridge=True,
        default_is_high=False,
        default_destructible=False,
        default_elev_h=4.6,
    ),
    "PILLAR": ObstacleDef(
        kind="PILLAR",
        name="遺址石柱",
        standable=True,
        blocks_air=False,
        default_is_high=True,
        default_destructible=False,
        default_elev_h=4.5,
    ),
    "BOULDER": ObstacleDef(
        kind="BOULDER",
        name="天然巨岩",
        standable=True,
        blocks_air=False,
        default_is_high=True,
        default_destructible=False,
        default_elev_h=3.2,
    ),
    "TREE": ObstacleDef(
        kind="TREE",
        name="林木",
        standable=False,
        blocks_air=True,
        default_is_high=True,
        default_destructible=False,
        default_elev_h=7.5,
    ),
    "CRATE": ObstacleDef(
        kind="CRATE",
        name="戰術箱體",
        standable=True,
        blocks_air=False,
        default_is_high=False,
        default_destructible=True,
        default_hp=65.0,
        default_elev_h=1.8,
    ),
}


TERRAIN_DEFS: dict[str, TerrainDef] = {
    "GRASS": TerrainDef(
        kind="GRASS",
        name="草叢",
        stealth=True,
        default_ttl=-1,
    ),
    "WATER": TerrainDef(
        kind="WATER",
        name="水域",
        applies_status=StatusType.WET,
        status_duration=30,
        default_ttl=140,
    ),
    "FIRE": TerrainDef(
        kind="FIRE",
        name="火焰地帶",
        dot_damage=0.35,
        applies_status=StatusType.BURN,
        status_duration=40,
        default_ttl=120,
    ),
    "ICE": TerrainDef(
        kind="ICE",
        name="結冰地帶",
        slippery=True,
        freeze_rate=2.2,
        default_ttl=120,
    ),
    "STEAM": TerrainDef(
        kind="STEAM",
        name="高熱蒸汽",
        blocks_los=True,
        default_ttl=100,
    ),
    "POISON_CLOUD": TerrainDef(
        kind="POISON_CLOUD",
        name="毒霧領域",
        dot_damage=0.18,
        applies_status=StatusType.POISON,
        status_duration=55,
        default_ttl=140,
    ),
}


DEVICE_DEFS: dict[str, DeviceDef] = {
    "CAR": DeviceDef(
        kind="CAR",
        name="爆燃汽車",
        default_radius=2.6,
        reusable=False,
        trigger_elements=(Element.FIRE,),
        description="遭火系擊中後進入短引信並大範圍爆炸。",
    ),
    "HYDRANT": DeviceDef(
        kind="HYDRANT",
        name="消防栓",
        default_radius=1.6,
        reusable=False,
        trigger_on_hit=True,
        description="受擊破裂噴出水窪，可搭配電／冰系連鎖反應。",
    ),
    "WIRE": DeviceDef(
        kind="WIRE",
        name="高壓電線",
        default_radius=3.0,
        reusable=True,
        cooldown_ticks=25,
        trigger_elements=(Element.ELECTRIC,),
        description="受電系擊中時沿串聯電線導通並麻痺附近目標。",
    ),
    "JUMP_PAD": DeviceDef(
        kind="JUMP_PAD",
        name="彈跳氣墊",
        default_radius=2.2,
        reusable=True,
        cooldown_ticks=45,
        trigger_on_step=True,
        description="踩踏後立即彈射至高空並向前滑翔，無跳躍能力也能登頂。",
    ),
    "FUEL_BARREL": DeviceDef(
        kind="FUEL_BARREL",
        name="高壓油桶",
        default_radius=1.5,
        reusable=False,
        trigger_on_hit=True,
        trigger_elements=(Element.FIRE, Element.ELECTRIC),
        destructible_hp=18.0,
        description="遭攻擊或火／電觸發即刻爆炸並留下火焰地帶，可連鎖引爆。",
    ),
    "CRYO_TANK": DeviceDef(
        kind="CRYO_TANK",
        name="液態氮罐",
        default_radius=1.6,
        reusable=False,
        trigger_on_hit=True,
        trigger_elements=(Element.ICE, Element.FIRE, Element.ELECTRIC),
        destructible_hp=20.0,
        description="受擊破裂噴發大面積冰面並急速凍結範圍敵人。",
    ),
    "HEAL_BEACON": DeviceDef(
        kind="HEAL_BEACON",
        name="能量充能塔",
        default_radius=2.5,
        reusable=True,
        cooldown_ticks=160,
        trigger_on_step=True,
        description="踩入範圍立即回復變身能量與少量必殺槽，冷卻後可再次爭奪。",
    ),
    "STEAM_VENT": DeviceDef(
        kind="STEAM_VENT",
        name="地熱蒸汽噴口",
        default_radius=2.2,
        reusable=True,
        cooldown_ticks=90,
        trigger_on_step=True,
        trigger_elements=(Element.WATER, Element.FIRE),
        description="噴出高壓蒸汽雲遮蔽視線，同時將範圍內角色托升至高空。",
    ),
}


def get_obstacle_def(kind: str) -> ObstacleDef:
    return OBSTACLE_DEFS.get(kind, OBSTACLE_DEFS["CRATE"])


def get_terrain_def(kind: str) -> TerrainDef | None:
    return TERRAIN_DEFS.get(kind)


def get_device_def(kind: str) -> DeviceDef | None:
    return DEVICE_DEFS.get(kind)


def sample_obstacle_surface_elev(obs: Obstacle, x: float, y: float) -> float:
    """回傳某個座標 (x, y) 在障礙物上的頂面高度（支援平頂、斜坡線性插值與天橋）。"""
    if not obs.ramp_dir:
        return obs.elev_h
    half_w = max(0.01, obs.width * 0.5)
    half_h = max(0.01, obs.height * 0.5)
    if obs.ramp_dir == "E":
        t = (x - (obs.x - half_w)) / (2.0 * half_w)
    elif obs.ramp_dir == "W":
        t = ((obs.x + half_w) - x) / (2.0 * half_w)
    elif obs.ramp_dir == "S":
        t = (y - (obs.y - half_h)) / (2.0 * half_h)
    elif obs.ramp_dir == "N":
        t = ((obs.y + half_h) - y) / (2.0 * half_h)
    else:
        t = 1.0
    t = max(0.0, min(1.0, t))
    return obs.base_elev + (obs.elev_h - obs.base_elev) * t


def obstacle_passable_underneath(obs: Obstacle, foot_elev: float) -> bool:
    """高架天橋等懸空結構，只要下方淨空足夠（base_elev >= foot_elev + 1.8）即可從下方穿行。"""
    return obs.base_elev >= foot_elev + 1.8


# 7 大區域生態藍圖（完全資料驅動，供 engine/map_5x5.py 依藍圖生成）
# 每個 obstacle entry: (dx, dy, w, h, kind, elev_h, overrides_dict)
# 每個 terrain entry: (dx, dy, kind, radius)
# 每個 device entry: (dx, dy, kind, overrides_dict)
ZONE_BLUEPRINTS: dict[str, dict[str, Any]] = {
    "FOREST": {
        "terrains": [
            (-18.0, -16.0, "GRASS", 22.0),
            (18.0, 16.0, "GRASS", 21.0),
            (16.0, -20.0, "GRASS", 15.0),
        ],
        "obstacles": [
            # 密林樹群（高矮錯落：橡樹/高松/櫻花，留出林間中央小徑）
            (-32.0, -28.0, 6.5, 6.5, "TREE", 9.8, {"style": "OAK"}),
            (-22.0, -34.0, 5.5, 5.5, "TREE", 11.2, {"style": "PINE"}),
            (-34.0, 20.0, 6.2, 6.2, "TREE", 8.6, {"style": "SAKURA"}),
            (-26.0, 32.0, 5.8, 5.8, "TREE", 10.6, {"style": "PINE"}),
            (28.0, -30.0, 6.4, 6.4, "TREE", 11.0, {"style": "PINE"}),
            (36.0, -18.0, 5.8, 5.8, "TREE", 9.2, {"style": "OAK"}),
            (30.0, 26.0, 6.5, 6.5, "TREE", 9.6, {"style": "OAK"}),
            (18.0, 34.0, 5.6, 5.6, "TREE", 8.4, {"style": "SAKURA"}),
            # 兩座大型天然苔蘚巨岩 + 上岩斜坡
            (-2.0, 22.0, 11.0, 8.5, "BOULDER", 3.6, {"style": "MOSS_ROCK"}),
            (-11.0, 22.0, 7.0, 5.2, "RAMP", 3.6, {"ramp_dir": "E", "base_elev": 0.0, "style": "ROCK_RAMP"}),
            (24.0, 0.0, 9.5, 8.0, "BOULDER", 3.0, {"style": "MOSS_ROCK"}),
            (-9.0, 6.0, 4.2, 4.2, "CRATE", 1.8, {"destructible": True, "hp": 60.0}),
            (9.0, -7.0, 4.2, 4.2, "CRATE", 1.8, {"destructible": True, "hp": 60.0}),
        ],
        "devices": [
            (-16.0, -2.0, "JUMP_PAD", {}),
        ],
        "mob_profiles": [("ELEMENTAL", Element.WIND), ("CHARGER", Element.NONE)],
    },
    "WETLAND": {
        "terrains": [
            (0.0, 0.0, "WATER", 30.0),
            (-24.0, 22.0, "WATER", 17.0),
        ],
        "obstacles": [
            # 十字貫通架高木棧橋橫跨大湖（下方水域暢通，上方乾燥通行與對槍）
            (0.0, 0.0, 28.0, 5.0, "BRIDGE", 2.3, {"base_elev": 1.8, "style": "WOOD_BRIDGE"}),
            (0.0, 0.0, 5.0, 28.0, "BRIDGE", 2.3, {"base_elev": 1.8, "style": "WOOD_BRIDGE"}),
            (-18.0, 0.0, 8.0, 5.0, "RAMP", 2.3, {"ramp_dir": "E", "base_elev": 0.0, "style": "WOOD_RAMP"}),
            (18.0, 0.0, 8.0, 5.0, "RAMP", 2.3, {"ramp_dir": "W", "base_elev": 0.0, "style": "WOOD_RAMP"}),
            (0.0, -18.0, 5.0, 8.0, "RAMP", 2.3, {"ramp_dir": "S", "base_elev": 0.0, "style": "WOOD_RAMP"}),
            (0.0, 18.0, 5.0, 8.0, "RAMP", 2.3, {"ramp_dir": "N", "base_elev": 0.0, "style": "WOOD_RAMP"}),
            (28.0, -24.0, 5.5, 4.2, "CRATE", 1.8, {"destructible": True, "hp": 70.0}),
            (-28.0, -24.0, 5.5, 4.2, "CRATE", 1.8, {"destructible": True, "hp": 70.0}),
            (28.0, 24.0, 5.5, 4.2, "CRATE", 1.8, {"destructible": True, "hp": 70.0}),
        ],
        "devices": [
            (-28.0, 14.0, "HYDRANT", {}),
            (22.0, -26.0, "HYDRANT", {}),
            (-14.0, -24.0, "STEAM_VENT", {}),
        ],
        "mob_profiles": [("ELEMENTAL", Element.WATER), ("ELEMENTAL", Element.ICE)],
    },
    "CITY": {
        "terrains": [],
        "obstacles": [
            # 三層階梯式街廓（0m 街道 -> 4.2m 附樓露台與天橋 -> 7.4~8.4m 主樓頂，0 穿牆！）
            # 西北街廓：8.0m 霓虹主樓退居後方，前方貼齊 4.2m 附樓露台 + 人行道登橋階梯
            (-32.0, -27.0, 20.0, 18.0, "BUILDING", 8.0, {"style": "NEON_TOWER", "rot": 0}),
            (-17.0, -24.0, 10.0, 14.0, "BUILDING", 4.2, {"style": "APARTMENT", "rot": 0}),
            (-17.0, -13.0, 4.4, 8.0, "RAMP", 4.2, {"ramp_dir": "N", "base_elev": 0.0, "style": "STEEL_RAMP"}),
            # 東北街廓：8.4m 商辦主樓退居後方，前方轉角 4.2m 大露台同時承接雙向天橋
            (34.0, -27.0, 20.0, 18.0, "BUILDING", 8.4, {"style": "OFFICE", "rot": 180}),
            (18.0, -19.0, 12.0, 14.0, "BUILDING", 4.2, {"style": "OFFICE", "rot": 180}),
            # 東南街廓：7.8m 公寓主樓退居後方，前方貼齊 4.2m 附樓露台 + 東側人行道登橋階梯
            (28.0, 31.0, 20.0, 18.0, "BUILDING", 7.8, {"style": "APARTMENT", "rot": 180}),
            (19.0, 17.0, 14.0, 10.0, "BUILDING", 4.2, {"style": "APARTMENT", "rot": 180}),
            (30.0, 14.5, 8.0, 4.4, "RAMP", 4.2, {"ramp_dir": "W", "base_elev": 0.0, "style": "STEEL_RAMP"}),
            # 西南街廓：7.4m 城市哨塔主樓
            (-26.0, 26.0, 18.0, 16.0, "BUILDING", 7.4, {"style": "WATCHTOWER", "rot": 270}),
            # 橫跨主幹道的雙向空中天橋（兩端精準 gap=0 貼齊同高 4.2m 露台，絕不插進高樓實牆！）
            (0.0, -21.5, 24.0, 4.6, "BRIDGE", 4.2, {"base_elev": 3.6, "style": "SKYBRIDGE"}),
            (18.0, 0.0, 4.6, 24.0, "BRIDGE", 4.2, {"base_elev": 3.6, "style": "SKYBRIDGE"}),
            # 人行道轉角戰術掩體
            (-12.5, 13.0, 5.0, 3.2, "CRATE", 1.8, {"destructible": True, "hp": 65.0}),
            (12.5, 27.0, 3.2, 5.0, "CRATE", 1.8, {"destructible": True, "hp": 65.0}),
        ],
        "devices": [
            (6.0, -4.0, "CAR", {"radius": 2.6}),
            (-6.0, 16.0, "CAR", {"radius": 2.6}),
            (-13.0, 18.5, "HYDRANT", {}),
            (0.0, -14.0, "JUMP_PAD", {}),
            (-11.5, -9.5, "FUEL_BARREL", {}),
        ],
        "wire_pairs": [
            ((9.5, 9.5), (-4.0, 22.0)),
        ],
        "mob_profiles": [("ELEMENTAL", Element.ELECTRIC), ("RANGED", Element.NONE)],
    },
    "SCRAPYARD": {
        "terrains": [],
        "obstacles": [
            # 大型貨櫃堆場巷道（18m 標準長貨櫃群）+ 雙鋼板斜坡上貨櫃頂
            (-22.0, -16.0, 18.0, 6.0, "WALL", 3.8, {"style": "CONTAINER"}),
            (22.0, 16.0, 18.0, 6.0, "WALL", 3.8, {"style": "CONTAINER"}),
            (-22.0, 22.0, 6.0, 18.0, "WALL", 3.8, {"style": "CONTAINER"}),
            (22.0, -20.0, 6.0, 18.0, "WALL", 3.8, {"style": "CONTAINER"}),
            (-8.5, -16.0, 9.0, 5.0, "RAMP", 3.8, {"ramp_dir": "W", "base_elev": 0.0, "style": "STEEL_RAMP"}),
            (8.5, 16.0, 9.0, 5.0, "RAMP", 3.8, {"ramp_dir": "E", "base_elev": 0.0, "style": "STEEL_RAMP"}),
            (0.0, 0.0, 5.0, 5.0, "CRATE", 1.8, {"destructible": True, "hp": 55.0}),
            (-12.0, 4.0, 4.8, 4.8, "CRATE", 1.8, {"destructible": True, "hp": 55.0}),
        ],
        "devices": [
            (6.0, -8.0, "CAR", {"radius": 2.6}),
            (-6.0, 12.0, "CAR", {"radius": 2.6}),
            (14.0, -24.0, "CAR", {"radius": 2.6}),
            (-26.0, -28.0, "CAR", {"radius": 2.6}),
            (10.0, 2.0, "FUEL_BARREL", {}),
            (-14.0, -4.0, "FUEL_BARREL", {}),
            (2.0, 24.0, "STEAM_VENT", {}),
        ],
        "mob_profiles": [("ELEMENTAL", Element.FIRE), ("CHARGER", Element.NONE)],
    },
    "HIGHGROUND": {
        "terrains": [],
        "obstacles": [
            # 真實比例三層階梯山丘台地（佔地 56x44m，不再是三個孤立小石塊！）
            (-4.0, 0.0, 56.0, 44.0, "TERRACE", 2.2, {"is_high": False, "style": "STONE_TERRACE"}),
            (2.0, 0.0, 38.0, 30.0, "TERRACE", 4.2, {"style": "STONE_TERRACE"}),
            (8.0, 0.0, 20.0, 18.0, "TERRACE", 6.2, {"style": "STONE_TERRACE"}),
            # 三段寬闊盤山斜坡道（西側入山 0->2.2m、南側山腰 2.2->4.2m、北側登頂 4.2->6.2m，底端貼齊下層台地不懸空）
            (-36.5, 0.0, 10.0, 7.5, "RAMP", 2.2, {"ramp_dir": "E", "base_elev": 0.0, "style": "STONE_RAMP"}),
            (-6.0, 18.0, 8.0, 7.6, "RAMP", 4.2, {"ramp_dir": "N", "base_elev": 2.2, "style": "STONE_RAMP"}),
            (8.0, -11.75, 7.5, 6.5, "RAMP", 6.2, {"ramp_dir": "S", "base_elev": 4.2, "style": "STONE_RAMP"}),
        ],
        "devices": [
            (28.0, 0.0, "JUMP_PAD", {}),
            (-16.0, -26.0, "CRYO_TANK", {}),
        ],
        "mob_profiles": [("RANGED", Element.WIND), ("RANGED", Element.ELECTRIC)],
    },
    "CONTEST": {
        "terrains": [],
        "obstacles": [
            # 戰術競技要塞：雙對角大型哨塔（7.6m/7.2m，可二段飛登頂）+ 中央十字掩體戰壕
            (26.0, -25.0, 15.0, 13.0, "BUILDING", 7.6, {"style": "WATCHTOWER", "rot": 90}),
            (-26.0, 25.0, 14.0, 12.0, "BUILDING", 7.2, {"style": "WATCHTOWER", "rot": 270}),
            (-11.0, -11.0, 6.5, 4.5, "CRATE", 1.8, {"destructible": True, "hp": 80.0}),
            (11.0, -11.0, 6.5, 4.5, "CRATE", 1.8, {"destructible": True, "hp": 80.0}),
            (-11.0, 11.0, 6.5, 4.5, "CRATE", 1.8, {"destructible": True, "hp": 80.0}),
            (11.0, 11.0, 6.5, 4.5, "CRATE", 1.8, {"destructible": True, "hp": 80.0}),
        ],
        "devices": [
            (18.0, 18.0, "CAR", {"radius": 2.6}),
            (0.0, 0.0, "HEAL_BEACON", {}),
            (-18.0, -18.0, "CRYO_TANK", {}),
            (14.0, -22.0, "JUMP_PAD", {}),
        ],
        "mob_profiles": [("CHARGER", Element.NONE), ("ELEMENTAL", Element.FIRE)],
    },
    "BOSS_PLAZA": {
        "terrains": [],
        "obstacles": [
            # 直徑 ~76m 羅馬競技場／遺址決戰神殿：四角大型高台看台 + 寬闊登台石階 + 4 根高大符文石柱
            (-27.0, -27.0, 18.0, 16.0, "TERRACE", 4.2, {"style": "RUIN_DAIS"}),
            (27.0, -27.0, 18.0, 16.0, "TERRACE", 4.2, {"style": "RUIN_DAIS"}),
            (-27.0, 27.0, 18.0, 16.0, "TERRACE", 4.2, {"style": "RUIN_DAIS"}),
            (27.0, 27.0, 18.0, 16.0, "TERRACE", 4.2, {"style": "RUIN_DAIS"}),
            (-14.5, -27.0, 8.0, 5.5, "RAMP", 4.2, {"ramp_dir": "W", "base_elev": 0.0, "style": "STONE_RAMP"}),
            (14.5, 27.0, 8.0, 5.5, "RAMP", 4.2, {"ramp_dir": "E", "base_elev": 0.0, "style": "STONE_RAMP"}),
            (27.0, -15.5, 5.5, 8.0, "RAMP", 4.2, {"ramp_dir": "N", "base_elev": 0.0, "style": "STONE_RAMP"}),
            (-27.0, 15.5, 5.5, 8.0, "RAMP", 4.2, {"ramp_dir": "S", "base_elev": 0.0, "style": "STONE_RAMP"}),
            (-14.0, 0.0, 4.2, 4.2, "PILLAR", 6.2, {"style": "RUIN_PILLAR"}),
            (14.0, 0.0, 4.2, 4.2, "PILLAR", 6.2, {"style": "RUIN_PILLAR"}),
            (0.0, -14.0, 4.2, 4.2, "PILLAR", 6.2, {"style": "RUIN_PILLAR"}),
            (0.0, 14.0, 4.2, 4.2, "PILLAR", 6.2, {"style": "RUIN_PILLAR"}),
        ],
        "devices": [
            (27.0, -8.0, "JUMP_PAD", {}),
            (-27.0, 8.0, "JUMP_PAD", {}),
            (-36.0, 0.0, "HEAL_BEACON", {}),
            (36.0, 0.0, "HEAL_BEACON", {}),
        ],
        "mob_profiles": [],
    },
}


def export_world_schema() -> dict[str, Any]:
    """提供給 arena/build_sdk.py 自動同步到 PROTOCOL.json 與 arena_sdk.py 的世界物件規格表。"""
    return {
        "obstacles": {
            k: {
                "name": v.name,
                "standable": v.standable,
                "blocks_air": v.blocks_air,
                "is_ramp": v.is_ramp,
                "is_bridge": v.is_bridge,
                "default_is_high": v.default_is_high,
                "default_destructible": v.default_destructible,
                "default_elev_h": v.default_elev_h,
            }
            for k, v in OBSTACLE_DEFS.items()
        },
        "terrains": {
            k: {
                "name": v.name,
                "stealth": v.stealth,
                "slippery": v.slippery,
                "blocks_los": v.blocks_los,
                "dot_damage": v.dot_damage,
                "applies_status": v.applies_status.value if v.applies_status else None,
            }
            for k, v in TERRAIN_DEFS.items()
        },
        "devices": {
            k: {
                "name": v.name,
                "default_radius": v.default_radius,
                "reusable": v.reusable,
                "cooldown_ticks": v.cooldown_ticks,
                "trigger_on_step": v.trigger_on_step,
                "trigger_on_hit": v.trigger_on_hit,
                "trigger_elements": [e.value for e in v.trigger_elements],
                "description": v.description,
            }
            for k, v in DEVICE_DEFS.items()
        },
    }

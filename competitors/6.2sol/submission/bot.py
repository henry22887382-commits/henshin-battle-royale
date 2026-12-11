"""Single-file tournament entry. All decisions use only the public observation."""
from math import atan2, cos, hypot, pi, sin

from arena_sdk import ARMOR_DATA, FINISHER_DATA, POWER_DATA, BaseArenaBot, BotAction, run_bot


CONTROL = ('STUN', 'PARALYZE', 'FREEZE', 'SLEEP')
RANGED = {'ARROW', 'SPREAD', 'WAVE', 'FLAME', 'CANNON'}
POWER_RANK = {
    'time_power': 99, 'bloody_wolf': 96, 'perfect_lion': 95, 'fire_bird': 92,
    'wood_turtle': 90, 'motor': 89, 'circuit': 87, 'deadly_snake': 86,
    'telekinesis': 84, 'absolute_iron': 83, 'chaos_qilin': 81, 'forest_cat': 79,
    'water_dragon': 78, 'engine_core': 91, 'metal_lion': 76, 'mind_read': 75,
    'silent_eagle': 73, 'killer_rabbit': 72, 'blink': 71, 'iron_shell': 70,
    'stretch': 69, 'invisible': 67, 'giant_strength': 66, 'earth_dragon': 64,
}
WEAPON = {
    'triple_cannon': 38, 'flamethrower': 32, 'wind_armor': 31, 'ice_armor': 30,
    'electric_armor': 29, 'fire_armor': 29, 'water_armor': 27, 'pew_bow': 26,
    'reaper_scythe': 26, 'stun_baton': 24, 'agile_whip': 24, 'stretch_spear': 22,
    'creation_gauntlet': 23, 'hypnosis_flute': 14, 'poison_dagger': 20,
    'finisher_sword': 18, 'breaker_hammer': 17, 'clumsy_musket': 18,
    'bounce_staff': 19, 'mole_claws': 17, 'impact_shield': 13,
}
ACTIVE_RANGE = {
    'time_power': 11.0, 'bloody_wolf': 8.0, 'perfect_lion': 8.5,
    'wood_turtle': 6.7, 'circuit': 7.0, 'deadly_snake': 5.5,
    'telekinesis': 8.3, 'absolute_iron': 6.0, 'chaos_qilin': 8.0,
    'water_dragon': 7.0, 'metal_lion': 6.0, 'mind_read': 7.0,
    'stretch': 7.0, 'giant_strength': 5.0,
}
ANGLES = (0, .34, -.34, .68, -.68, 1.06, -1.06, 1.52, -1.52, 2.15, -2.15, pi)


def unit(dx, dy):
    d = hypot(dx, dy)
    return (dx / d, dy / d) if d > 1e-7 else (0.0, 0.0)


def velocity(entity):
    vx, vy = entity.get('vx', 0.0), entity.get('vy', 0.0)
    # Some entities do not move or report velocities. Cap extrapolation across pushes.
    mag = hypot(vx, vy)
    if mag > 3.0:
        return vx / 20, vy / 20
    if mag > .9:
        return vx * .9 / mag, vy * .9 / mag
    return vx, vy


def controlled(entity, threshold=0):
    states = entity.get('statuses') or ()
    if isinstance(states, dict):
        return any(states.get(s, 0) > threshold for s in CONTROL)
    for s in states:
        if isinstance(s, str) and s in CONTROL:
            return True
        if isinstance(s, dict) and s.get('kind', s.get('type', s.get('status'))) in CONTROL:
            if s.get('ticks', s.get('remaining_ticks', 99)) > threshold:
                return True
    return False


def armor_value(aid):
    a = ARMOR_DATA.get(aid, {})
    return (12 + WEAPON.get(aid, 0) + 42 * a.get('def_bonus', 0)
            + 42 * a.get('atk_bonus', 0) + 65 * a.get('speed_bonus', 0)
            + 12 * a.get('projectile_immune', False) + 11 * bool(a.get('auto_cleanse_cost'))
            + 5 * a.get('grants_z_mobility', False) + 4 * a.get('has_armor_finisher', False))


def fin_value(fid):
    f = FINISHER_DATA.get(fid, {})
    return (f.get('damage', 0) + 2 * f.get('range_radius', 0)
            + 14 * (f.get('applies_status') in CONTROL) + 95 * bool(f.get('freeze_time_ticks'))
            + 5 * f.get('is_3d', False) - 12 * (f.get('slot_cost', 1) - 1))


def weapon_for(power_id, armor_ids, mode):
    p = POWER_DATA.get(power_id, {})
    armor = [(aid, ARMOR_DATA[aid]) for aid in armor_ids if aid in ARMOR_DATA and ARMOR_DATA[aid]['changes_basic_attack']]
    if armor and str(mode).upper() not in ('POWER', 'POWER_SPECIAL', 'SPECIAL_ATTACK'):
        aid, a = armor[0]
        if mode in armor_ids:
            aid, a = mode, ARMOR_DATA[mode]
        ranged = a['attack_style'] in RANGED
        return a['attack_range'], a['attack_damage'], a['is_3d_ranged'], a['proj_speed'] if ranged else 0, aid
    if p.get('has_special_attack') and (mode is None or str(mode).upper() in ('POWER', 'POWER_SPECIAL', 'SPECIAL', 'SPECIAL_ATTACK')):
        return p['special_attack_range'], p['special_attack_damage'], p['special_attack_3d'], 1.70 if p['special_attack_range'] >= 6 else 0.0, power_id
    return 2.6 + p.get('melee_range_bonus', 0), 9.0, False, 0, ''


class MySubmissionBot(BaseArenaBot):
    name = '6.2sol'

    def on_init(self, fighter_id, static_map):
        super().on_init(fighter_id, static_map)
        self.vms = static_map.get('vending_machines', [])
        self.schedule_mode = static_map.get('schedule_mode', 'COMPACT')
        self.tick = 0
        self.sent = {}
        self.prev = None
        self.stuck = 0
        self.heading = (0.0, 0.0)
        self.turn_sign = 1
        self.blacklist = {}
        self.last_goal = None
        self.last_enemy_tick = -500
        self.last_enemy = None
        self.samples = {}
        self.speed = 0.65
        self.visits = [0] * 25
        self.roam = None
        self.farm_state = None
        self.focus_id = None
        self.air_history = {}
        self.safe_since = 1
        self.last_safe_count = 25

    def draft_decide(self, draft_state):
        cards = draft_state.get('cards', [])
        if not cards:
            return {'decision': 'SELECT', 'power_id': ''}
        best = max(cards, key=lambda c: POWER_RANK.get(c.get('id'), 60))
        if (POWER_RANK.get(best['id'], 60) < 73 and draft_state.get('coins', 0) >= 20
                and draft_state.get('reroll_count', 0) == 0):
            return {'decision': 'REROLL', 'power_id': ''}
        return {'decision': 'SELECT', 'power_id': best['id']}

    def pos(self, entity, extra=0.0):
        x, y = entity['x'], entity['y']
        k = entity.get('id')
        if k in self.samples:
            vx, vy = self.samples[k][3:5]
        else:
            vx, vy = velocity(entity)
        if entity.get('casting') or entity.get('switching') or controlled(entity):
            vx = vy = 0.0
        return max(.1, min(499.9, x + vx * (3 + extra))), max(.1, min(499.9, y + vy * (3 + extra)))

    def decide(self, obs):
        self.tick += 1
        t = self.tick
        me = obs['self']
        x, y = me['x'], me['y']
        human = me['form'] == 'HUMAN'
        z = me.get('z_layer', 0)
        elev = me.get('elev', 0)
        p_id = me.get('power', '')
        p = POWER_DATA.get(p_id, {})
        cd = me.get('cooldowns', {})
        armors = me.get('armors', [])
        finishers = me.get('finishers', [])
        energy = me.get('energy', 0.0)
        cap = me.get('max_energy', 100.0) or 100.0
        en = energy / cap
        locked = (me.get('casting_ticks', 0) > 1 or me.get('switching_ticks', 0) > 1
                  or controlled(me, 1))
        usable = me.get('apm_remaining', 0) > 0 and not locked
        slot_energy = me.get('finisher_slots_energy', 0)
        es = [e for e in obs.get('visible_fighters', []) if e.get('id') != me.get('id')]
        monsters = obs.get('visible_monsters', [])
        for e in [me] + es + monsters[:16]:
            key = e.get('id')
            if key is None:
                continue
            prev = self.samples.get(key)
            vx, vy = velocity(e)
            if prev and 1 <= t - prev[0] <= 4:
                dt = t - prev[0]
                dx, dy = (e['x'] - prev[1]) / dt, (e['y'] - prev[2]) / dt
                if hypot(dx, dy) < 1.35:
                    vx, vy = (.82 * dx + .18 * vx, .82 * dy + .18 * vy)
            self.samples[key] = (t, e['x'], e['y'], vx, vy)
        if t % 256 == 0:
            self.samples = {k: v for k, v in self.samples.items() if t - v[0] < 120}
        move_len = hypot(*self.heading)
        if self.prev and move_len > .75 and not locked:
            travel = hypot(x - self.prev[0], y - self.prev[1])
            self.stuck = min(40, self.stuck + 1) if travel < .07 else max(0, self.stuck - 2)
            if .25 < travel < 1.3 and not human:
                self.speed = self.speed * .94 + travel * .06
        else:
            self.stuck = max(0, self.stuck - 1)
        self.prev = x, y
        speed = .42 if human else max(.50, min(.95, self.speed))
        px, py = self.pos(me)
        if hypot(px - x, py - y) > 2.6:
            px, py = x, y
        cell = obs.get('cell_size', 100) or 100
        grid = obs.get('grid_status') or [['SAFE'] * 5] * 5
        countdown = obs.get('grid_countdown') or []
        cols, rows = len(grid[0]), len(grid)
        width, height = cols * cell, rows * cell

        def rc(qx, qy):
            return min(rows - 1, max(0, int(qy // cell))), min(cols - 1, max(0, int(qx // cell)))

        def state(qx, qy):
            r, c = rc(qx, qy)
            return grid[r][c]

        def eta(qx, qy):
            r, c = rc(qx, qy)
            if isinstance(countdown, list) and r < len(countdown) and isinstance(countdown[r], list) and c < len(countdown[r]):
                return countdown[r][c] or 0
            return 0

        def ready(kind, key=None, gap=5):
            return usable and t - self.sent.get(kind, -1000) >= gap and (not key or cd.get(key, 0) <= 1)

        ri, ci = rc(px, py)
        if rows == 5 and cols == 5:
            self.visits[ri * 5 + ci] += 1
        st = grid[ri][ci]
        safe = [(r, c) for r, row in enumerate(grid) for c, val in enumerate(row) if val == 'SAFE']
        if len(safe) != self.last_safe_count:
            self.safe_since, self.last_safe_count = t, len(safe)
        evac = st != 'SAFE' or state(x, y) != 'SAFE'
        center = (width / 2, height / 2)
        if safe:
            def exit_point(r, c):
                margin = 6.0
                return (max(c * cell + margin, min((c + 1) * cell - margin, px)),
                        max(r * cell + margin, min((r + 1) * cell - margin, py)))
            exits = [exit_point(r, c) for r, c in safe]
            safe_exit = min(exits, key=lambda q: hypot(q[0] - px, q[1] - py) + .06 * hypot(q[0] - center[0], q[1] - center[1]))
            safe_center = min(((cell * (c + .5), cell * (r + .5)) for r, c in safe),
                              key=lambda q: .54 * hypot(q[0] - px, q[1] - py) + hypot(q[0] - center[0], q[1] - center[1]))
        else:
            safe_center = safe_exit = center

        enemy_rows = []
        for e in es:
            ex, ey = self.pos(e)
            enemy_rows.append((hypot(ex - px, ey - py), e, ex, ey))
        enemy_rows.sort(key=lambda a: a[0])
        near = enemy_rows[0] if enemy_rows else None
        ed = near[0] if near else 999.0
        if near:
            self.last_enemy_tick = t
            self.last_enemy = near[2:4]
        mob_rows = sorted(((hypot(m['x'] - px, m['y'] - py), m) for m in monsters), key=lambda a: a[0])
        md = mob_rows[0][0] if mob_rows else 999.0
        goal, why = safe_center, 'patrol'
        action, arg, kind, slot = 'NONE', '', '', 0
        aim = None
        focus = None
        urgent = None
        melee_defense = False
        desired_stop = .55
        mode = me.get('attack_mode', 'ARMOR')
        reach, _, attack3d, projectile_speed, weapon_id = weapon_for(p_id, armors, mode)
        if mode != 'ARMOR' and p.get('has_special_attack') and weapon_id != p_id:
            reach, _, attack3d, projectile_speed, weapon_id = weapon_for(p_id, (), 'POWER')
        has_weapon = any(ARMOR_DATA.get(a, {}).get('changes_basic_attack') for a in armors)
        core_dist = hypot(px - safe_center[0], py - safe_center[1])
        first_phase_end = 2050 if self.schedule_mode == 'STANDARD' else 1200
        rotating = (not evac and len(safe) < 25 and core_dist > (78 if len(safe) > 5 else 34)
                    and t - self.safe_since > 70)

        # Nearby collision geometry is reused by line-of-fire and the movement sampler.
        obstacles = []
        if not z:
            for o in obs.get('visible_obstacles', [])[:55]:
                ox, oy = o.get('x'), o.get('y')
                if ox is None or oy is None or o.get('destroyed'):
                    continue
                rad = o.get('radius', o.get('r', 0)) or 0
                w, h = o.get('w', o.get('width', 0)) or 0, o.get('h', o.get('height', 0)) or 0
                if not (rad or (w and h)):
                    continue
                if abs(ox - px) > max(w, rad) + 31 or abs(oy - py) > max(h, rad) + 31:
                    continue
                # Ground cover can be traversed; only solid elevated objects block movement.
                label = str(o.get('kind', o.get('type', ''))).upper()
                if label in ('GRASS', 'BUSH', 'ICE', 'WATER', 'STEAM', 'FIRE', 'NONE'):
                    continue
                obstacles.append((ox, oy, rad, w * .5, h * .5, o.get('elev', o.get('height_class', 1))))

        def blocked(qx, qy, pad=.5):
            for ox, oy, rad, hw, hh, high in obstacles:
                dx, dy = qx - ox, qy - oy
                if rad and dx * dx + dy * dy < (rad + pad) ** 2:
                    return True
                if hw and abs(dx) < hw + pad and abs(dy) < hh + pad:
                    return True
            return False

        def line_clear(qx, qy):
            length = hypot(qx - px, qy - py)
            if not obstacles or length < 3:
                return True
            checks = min(13, max(2, int(length / 1.5)))
            for i in range(1, checks):
                a = i / checks
                if blocked(px + (qx - px) * a, py + (qy - py) * a, -.10):
                    return False
            return True

        hazards = []
        for ter in obs.get('visible_terrains', [])[:26]:
            label = ter.get('kind')
            if label in ('FIRE', 'POISON', 'POISON_MIST', 'ICE'):
                tx, ty, tr = ter['x'], ter['y'], ter.get('r', 0)
                if hypot(tx - px, ty - py) < tr + 9:
                    hazards.append((tx, ty, tr, 3.4 if label == 'FIRE' else 1.65))

        danger = []
        for w in obs.get('visible_warnings', [])[:12]:
            wx, wy, r = w['x'], w['y'], w['r']
            wt = max(1.0, w.get('eta_ticks', 1) - 3)
            wd = hypot(px - wx, py - wy)
            if wd <= r + (7.0 if wt < 15 else 3.0):
                danger.append((wx, wy, r + .8, wt))
                if wd < r + .75:
                    risk = (r + 1.25 - wd) / (wt + 3)
                    if urgent is None or risk > urgent[0]:
                        ux, uy = unit(px - wx, py - wy)
                        if not (ux or uy):
                            ux, uy = unit(safe_exit[0] - px, safe_exit[1] - py)
                        urgent = risk, ux or (1.0 if not uy else 0.0), uy, wt, 'warning'
        shots = []
        for q in obs.get('visible_projectiles', [])[:42]:
            if q.get('owner_id') == me.get('id') or (q.get('z_layer', 0) != z and not q.get('is_3d')):
                continue
            vx, vy = q.get('vx', 0), q.get('vy', 0)
            v2 = vx * vx + vy * vy
            if v2 < .01:
                continue
            qx, qy = q['x'] + 3 * vx, q['y'] + 3 * vy
            dx, dy = px - qx, py - qy
            hit_t = (dx * vx + dy * vy) / v2
            lim = min(9.0, q.get('ttl_ticks', 12) - 2)
            if not -1.1 < hit_t <= lim + 1.5:
                continue
            miss = hypot(dx - vx * hit_t, dy - vy * hit_t)
            rad = q.get('radius', .6) + .95
            if miss < rad + 3.6:
                shots.append((qx, qy, vx, vy, rad, lim))
            if -.6 < hit_t < 6.0 and miss < rad + .25:
                ux, uy = unit(dx - vx * hit_t, dy - vy * hit_t)
                if not (ux or uy):
                    ux, uy = unit(-vy, vx)
                risk = (rad + 1.0 - miss) / (hit_t + 2.0)
                if urgent is None or risk > urgent[0]:
                    urgent = risk, ux, uy, max(0, hit_t), 'projectile'

        # Read bars cautiously: a full human gets extra reserve, an endangered human transforms now.
        if human:
            if en >= (.60 if ed < 27 or md < 12 or evac or urgent or len(safe) <= 2 else .98) and ready('TRANSFORM'):
                action = 'TRANSFORM'
            if evac:
                goal, why = safe_exit, 'zone_human'
            elif near and ed < 33:
                ux, uy = unit(px - near[2], py - near[3])
                goal, why = (px + 22 * ux, py + 22 * uy), 'human_flee'
            elif md < 9:
                m = mob_rows[0][1]
                ux, uy = unit(px - m['x'], py - m['y'])
                goal, why = (px + 14 * ux, py + 14 * uy), 'human_avoid_pve'
            elif self.last_enemy and t - self.last_enemy_tick < 60 and hypot(px - self.last_enemy[0], py - self.last_enemy[1]) < 24:
                ux, uy = unit(px - self.last_enemy[0], py - self.last_enemy[1])
                goal, why = (px + 9 * ux, py + 9 * uy), 'regen_cover'
            else:
                goal, why = (px, py), 'regen'
        else:
            # Score threats by vulnerability and whether our current weapon can hit their layer.
            for d, e, ex, ey in enemy_rows:
                if state(ex, ey) == 'DROPPED' and not e.get('z_layer'):
                    continue
                score = d - 12 * (e.get('form') == 'HUMAN') - 7 * bool(e.get('low_energy_fx'))
                score -= 4 * bool(e.get('casting') or e.get('switching'))
                score -= 4 * controlled(e)
                score += 9 * (e.get('z_layer', 0) != z and not attack3d)
                score += 6 * (self.focus_id not in (None, e.get('id')))
                if focus is None or score < focus[0]:
                    focus = score, d, e, ex, ey
            if focus:
                self.focus_id = focus[2].get('id')
            else:
                self.focus_id = None

            # Only stop to equip or shop when a safer window is available.
            if not evac and not urgent and ed > 13 and md > 3.5:
                if ready('SWAP_ARMOR', gap=11):
                    bag = [a for a in me.get('bag_armors', []) if a in ARMOR_DATA and a not in armors]
                    if bag:
                        best = max(bag, key=armor_value)
                        idx = len(armors)
                        if idx < me.get('armor_slots', 1):
                            action, arg, slot, why = 'SWAP_ARMOR', best, idx, 'equip_armor'
                        elif armors:
                            idx = min(range(len(armors)), key=lambda i: armor_value(armors[i]))
                            if armor_value(best) > armor_value(armors[idx]) + 3:
                                action, arg, slot, why = 'SWAP_ARMOR', best, idx, 'upgrade_armor'
                if action == 'NONE' and ready('SWAP_FINISHER', gap=11):
                    bag = [f for f in me.get('bag_finishers', []) if f in FINISHER_DATA and f not in finishers
                           and FINISHER_DATA[f]['slot_cost'] <= me.get('max_finisher_slots_energy', 1)]
                    if bag:
                        best = max(bag, key=fin_value)
                        idx = len(finishers)
                        if idx < me.get('finisher_slots', 1):
                            action, arg, slot, why = 'SWAP_FINISHER', best, idx, 'equip_finisher'
                        elif finishers:
                            idx = min(range(len(finishers)), key=lambda i: fin_value(finishers[i]))
                            if fin_value(best) > fin_value(finishers[idx]) + 3:
                                action, arg, slot, why = 'SWAP_FINISHER', best, idx, 'upgrade_finisher'
            if self.stuck > 21 and self.last_goal is not None:
                tx, ty = self.last_goal
                self.blacklist[(int(tx / 4), int(ty / 4))] = t + 110
                if self.stuck == 22 or self.stuck % 10 == 0:
                    self.turn_sign *= -1
            if t % 127 == 0 and self.blacklist:
                self.blacklist = {k: v for k, v in self.blacklist.items() if v > t}

            def available(qx, qy):
                return state(qx, qy) == 'SAFE' and self.blacklist.get((int(qx / 4), int(qy / 4)), 0) <= t

            engage = False
            if (action == 'NONE' and ready('SWITCH_ATTACK_MODE', gap=35) and p.get('has_special_attack') and not evac
                    and ((not has_weapon and mode == 'ARMOR') or (has_weapon and mode != 'ARMOR'
                         and weapon_for(p_id, armors, 'ARMOR')[0] >= max(9, reach + 1.0)))):
                action, why = 'SWITCH_ATTACK_MODE', 'set_weapon'
            if focus:
                _, fd, e, ex, ey = focus
                vuln = e.get('form') == 'HUMAN' or e.get('low_energy_fx')
                engage = (fd < max(17.0, reach + 4) or vuln and fd < 39 or len(safe) <= 3 and fd < 42)
                if not state(ex, ey) == 'SAFE' and fd > 8.5:
                    engage = False
            if evac:
                goal, why = safe_exit, 'zone_escape'
            elif engage:
                _, fd, e, ex, ey = focus
                enemy_reach, _, enemy3d, _, _ = weapon_for(e.get('power'), e.get('armors') or [], None)
                ux, uy = unit(ex - px, ey - py)
                hunt = e.get('form') == 'HUMAN'
                soft = hunt or e.get('low_energy_fx') or e.get('casting') or e.get('switching')
                enemy_special = bool(e.get('special_form')) and not me.get('special_form_active')
                low_kit = not finishers and (reach < 4.5 or weapon_id in ('clumsy_musket', 'hypnosis_flute'))
                approach_risk = (not soft and not hunt and len(safe) > 4 and not me.get('special_form_active')
                                 and (enemy_special or (low_kit and en < .83 and (enemy_reach > reach + .7 or bool(e.get('armors'))))))
                disadvantaged = (en < (.24 if soft else .43 if len(safe) > 4 else .35)
                                 and not me.get('special_form_active')) or approach_risk
                same_layer = (e.get('z_layer', 0) == z and abs(e.get('elev', 0) - elev) < 2.0)
                can_hit = same_layer or attack3d
                spacing = max(1.25, min(reach * .73, reach - .85))
                if reach >= 7 and enemy_reach < reach - 1.8:
                    spacing = max(spacing, min(reach * .85, max(enemy_reach + 2.5, ACTIVE_RANGE.get(e.get('power'), 0) + .65)))
                if soft:
                    spacing = max(1.1, min(spacing, reach * .52))
                tgtx, tgty = self.pos(e, min(5.0, fd * .19))
                disadvantage_range = not soft and fd > 4 and len(safe) > 3 and en < .62 and reach + 1.25 < enemy_reach
                if (disadvantaged and not hunt) or (not can_hit and fd < 11) or (disadvantage_range and not me.get('special_form_active')):
                    goal, why = (px - 17 * ux, py - 17 * uy), 'kite_low_energy'
                elif fd < spacing - .65 and reach > 3.2:
                    goal, why = (px - 6 * ux - uy * 1.9 * self.turn_sign, py - 6 * uy + ux * 1.9 * self.turn_sign), 'kite_range'
                elif fd > spacing + .7:
                    goal, why = (tgtx - ux * spacing, tgty - uy * spacing), 'close_range'
                else:
                    goal, why = (px - uy * 3.2 * self.turn_sign, py + ux * 3.2 * self.turn_sign), 'strafe'
                melee_defense = (fd < enemy_reach + .1 and not soft and e.get('form') != 'HUMAN'
                                 and not (z != e.get('z_layer', 0) and not enemy3d))
                if action.startswith('SWAP'):
                    action, arg, slot = 'NONE', '', 0
            else:
                # Route by reward per detour. Use the same policy for drops, shop, and airdrops.
                options = []
                for dr in obs.get('visible_drops', [])[:36]:
                    dx, dy = dr['x'], dr['y']
                    if not available(dx, dy):
                        continue
                    dist = hypot(dx - px, dy - py)
                    label = str(dr.get('kind', dr.get('type', ''))).upper()
                    val = 18
                    if 'COIN' in label:
                        val = 15
                    elif 'ENHANCER' in label or 'T3' in label:
                        val = 48
                    elif 'ARMOR' in label and not armors or 'FINISHER' in label and not finishers:
                        val = 31
                    options.append((val - .75 * dist, dx, dy, 'loot', dr, dist))
                coins = me.get('coins', 0)
                costs = me.get('shop_costs') or {}
                level = me.get('power_level', 1)
                want, value = '', 0
                if coins >= costs.get('upgrade_power', 9999) and level < 3:
                    want, value = 'UPGRADE_POWER', 44 if level == 2 else 37
                if coins >= costs.get('draw', 9999) and (not armors or (not finishers and level >= 2)):
                    if not want or (not armors and level < 2 and reach < 5):
                        want, value = 'DRAW_ITEM', 43 if not armors else 32
                if not want and coins >= costs.get('upgrade_driver', 9999) and (me.get('armor_slots', 1) < 2 or me.get('finisher_slots', 1) < 2):
                    want, value = 'UPGRADE_DRIVER', 32
                if not want and coins >= costs.get('draw', 9999) and (len(armors) < me.get('armor_slots', 1) or len(finishers) < me.get('finisher_slots', 1) or (not has_weapon and not p.get('has_special_attack')) or (armors and max(map(armor_value, armors)) < 35)):
                    want, value = 'DRAW_ITEM', 29
                if not want and len(me.get('bag_armors', [])) + len(me.get('bag_finishers', [])) >= 3:
                    want, value = 'SELL_EXTRA', 19
                if want and en > .16:
                    for v in (obs.get('known_vending_machines') or self.vms):
                        if not isinstance(v, dict) or 'x' not in v or not available(v['x'], v['y']):
                            continue
                        dx, dy = v['x'], v['y']
                        dist = hypot(dx - px, dy - py)
                        options.append((value - .48 * dist, dx, dy, 'shop', want, dist))
                for a in obs.get('airdrops', []):
                    ax, ay = a['x'], a['y']
                    if not available(ax, ay):
                        continue
                    dist = hypot(ax - px, ay - py)
                    wait = max(0, a.get('eta_ticks', 9999) - dist / speed)
                    if a.get('landed'):
                        if not self.air_history.get(a.get('id')):
                            self.air_history[a.get('id')] = t
                        age = t - self.air_history[a.get('id')]
                        if age < 150 and dist < 95 and ed > 20:
                            options.append((51 - .55 * dist - .22 * age, ax, ay, 'airdrop', a, dist))
                    elif wait <= 85 and dist <= 150 and ed > 20:
                        options.append((50 - .45 * dist - .20 * wait, ax, ay, 'airdrop', a, dist))
                if en > .22:
                    for dist, m in mob_rows[:8]:
                        boss = m.get('is_boss') or str(m.get('kind', '')).upper() == 'BOSS'
                        if not available(m['x'], m['y']) or boss and (en < .67 or reach < 6 or ed < 22):
                            continue
                        hp = m.get('hp', 55)
                        if self.farm_state and self.farm_state[0] == m.get('id') and t - self.farm_state[2] > 125:
                            continue
                        options.append(((24 if not boss else 22) + max(0, (55 - hp) * .17) - .56 * dist, m['x'], m['y'], 'farm', m, dist))
                if rotating:
                    options.append((13 if len(safe) >= 5 else 21, *safe_center, 'rotate_in', None, core_dist))
                if options:
                    val, ox, oy, label, data, dist = max(options, key=lambda a: a[0])
                    if val > -6:
                        goal, why = (ox, oy), label
                        if label == 'loot':
                            desired_stop = .4
                            pickup = 2.45 + p.get('pickup_radius_bonus', 0)
                            if hypot(x - ox, y - oy) <= pickup and ready('INTERACT', gap=7) and action == 'NONE':
                                action, kind = 'INTERACT', 'PICKUP'
                                goal = (px, py)
                        elif label == 'shop':
                            desired_stop = 2.55
                            if hypot(x - ox, y - oy) <= 4.1 and ready('INTERACT', gap=23) and action == 'NONE' and ed > 15 and md > 5.5:
                                action, kind = 'INTERACT', data
                                goal = (px, py)
                        elif label == 'farm':
                            key, hp = data.get('id'), data.get('hp', 55)
                            if not self.farm_state or self.farm_state[0] != key or hp < self.farm_state[1]:
                                self.farm_state = (key, hp, t)
                            ux, uy = unit(ox - px, oy - py)
                            ideal = max(1.25, reach * .67)
                            ox, oy = self.pos(data)
                            if dist < ideal - 1.0 and reach > 4:
                                goal = px - ux * 4, py - uy * 4
                            else:
                                goal = ox - ux * ideal, oy - uy * ideal
                            if action == 'NONE' and ready('ATTACK', 'attack', 5) and dist <= reach - .18 + speed * .4 and line_clear(ox, oy):
                                tx, ty = self.pos(data, min(7.5, dist / projectile_speed) if projectile_speed else .7)
                                action, aim = 'ATTACK', (tx, ty)
                            elif action == 'NONE' and not urgent and ready('FINISHER', 'finisher', 8) and data.get('hp', 55) >= 16 and en > .26 and ed > 26:
                                for i, f_id in enumerate(finishers):
                                    f = FINISHER_DATA.get(f_id, {})
                                    if (f.get('damage', 0) >= 18 and not f.get('dash_distance') and f_id != 'divine_judgment' and dist <= f.get('range_radius', 0) - .4 and slot_energy >= f['slot_cost']
                                            and line_clear(ox, oy) and (slot_energy >= 1.95 or en < .52 or data.get('is_boss'))):
                                        action, slot, aim = 'FINISHER', i, (ox, oy)
                                        break
                            if action == 'NONE' and ready('POWER_ACTIVE', 'power_active', 7) and dist <= ACTIVE_RANGE.get(p_id, 0) and p_id not in ('time_power', 'wood_turtle', 'mind_read') and line_clear(ox, oy):
                                action, aim = 'POWER_ACTIVE', (ox, oy)
                        elif label == 'airdrop':
                            desired_stop = 2.8
                if why == 'patrol':
                    if len(safe) <= 4 or en < .33:
                        goal = safe_center
                    else:
                        if (self.roam is None or t >= self.roam[0] or state(*self.roam[1]) != 'SAFE'
                                or hypot(self.roam[1][0] - px, self.roam[1][1] - py) < 7 or self.stuck > 18):
                            cand = []
                            for r, c in safe:
                                qx, qy = (c + .5) * cell, (r + .5) * cell
                                ds = hypot(qx - px, qy - py)
                                if ds > 14:
                                    v = self.visits[r * 5 + c] if rows == 5 and cols == 5 else 0
                                    cand.append((.65 * ds + .38 * hypot(qx - center[0], qy - center[1]) + min(v, 700) * .24, qx, qy))
                            self.roam = (t + 260, min(cand)[1:] if cand else safe_center)
                        if len(safe) == 25 and t > first_phase_end - 110 and core_dist > 155:
                            goal, why = safe_center, 'rotate_in'
                        else:
                            goal = self.roam[1]

            # Spend reserve on a concrete fight, not simply because the form is unlocked.
            if (action == 'NONE' and not evac and not urgent and ready('DETRANSFORM', gap=25)
                    and 0.0 < en < (.42 if core_dist < 85 or len(safe) <= 5 else .30) and ed > 33 and md > 10 and t - self.last_enemy_tick > 58
                    and (len(safe) > 1 or en < .29)):
                action, why = 'DETRANSFORM', 'safe_recharge'
            if action == 'NONE' and near and not evac and not urgent and why == 'kite_low_energy' and ed < 11 and en < .48:
                if p_id in ('blink', 'forest_cat', 'motor', 'invisible') and ready('POWER_ACTIVE', 'power_active', 9):
                    action = 'POWER_ACTIVE'
                elif ready('DODGE', 'dodge', 12) and hypot(goal[0] - px, goal[1] - py) > 6 and state(px + (goal[0] - px) * .32, py + (goal[1] - py) * .32) == 'SAFE':
                    action = 'DODGE'
            if focus and (engage or focus[1] < 9) and not urgent and action not in ('DETRANSFORM',):
                _, fd, e, ex, ey = focus
                same_layer = (e.get('z_layer', 0) == z and abs(e.get('elev', 0) - elev) < 2.0)
                enemy_human = e.get('form') == 'HUMAN'
                e_controlled = controlled(e, 4)
                clear = line_clear(ex, ey)
                if (not evac and fd < max(9.5, reach + 1) and not enemy_human and en >= .47 and clear
                        and me.get('special_form_unlocked') and not me.get('special_form_active') and ready('SPECIAL_FORM', gap=16)):
                    action, aim = 'SPECIAL_FORM', (ex, ey)
                if action == 'NONE' and ready('FINISHER', 'finisher', 7) and not evac and (not enemy_human or fd > reach - .3 or not ready('ATTACK', 'attack', 5)):
                    opts = []
                    for i, fid in enumerate(finishers):
                        f = FINISHER_DATA.get(fid, {})
                        if not f or slot_energy + .001 < f['slot_cost'] or not (same_layer or f['is_3d'] or f['freeze_time_ticks']):
                            continue
                        if f['freeze_time_ticks'] and fd < 13.0 and en > .25:
                            opts.append((fin_value(fid), i, (ex, ey)))
                            continue
                        if not f['damage'] and enemy_human:
                            continue
                        fr = f['range_radius']
                        dash = f['dash_distance']
                        fx, fy = self.pos(e, 1.3)
                        if fid == 'divine_judgment':
                            fx, fy = self.pos(e, 8.0 if not e_controlled else 0.0)
                        ux, uy = unit(fx - px, fy - py)
                        landing = (px + ux * dash, py + uy * dash)
                        if dash and state(*landing) != 'SAFE':
                            continue
                        if dash and fd < dash and fid != 'final_impact':
                            if abs(fd - dash) > fr - .6:
                                continue
                        if fd < max(fr - .26, fr + .58 * dash - .55) and (clear or fid == 'divine_judgment'):
                            opts.append((fin_value(fid), i, (fx, fy)))
                    if opts:
                        _, slot, aim = max(opts)
                        action = 'FINISHER'
                attack_possible = (clear and (same_layer or attack3d) and fd <= reach - .12 + speed * .4)
                active_r = ACTIVE_RANGE.get(p_id, 0)
                if (action == 'NONE' and ready('POWER_ACTIVE', 'power_active', 7) and clear and not evac
                        and (same_layer or p_id in ('time_power', 'telekinesis', 'perfect_lion'))
                        and fd < active_r and (not enemy_human or not attack_possible) and (not e_controlled or not attack_possible or p_id == 'time_power')):
                    action, aim = 'POWER_ACTIVE', self.pos(e, 1.0)
                if action == 'NONE' and attack_possible and ready('ATTACK', 'attack', 5):
                    lead = .7 if not projectile_speed else max(.4, min(8.5, fd / projectile_speed - .5))
                    tx, ty = self.pos(e, lead)
                    if line_clear(tx, ty):
                        action, aim = 'ATTACK', (tx, ty)
                if (action == 'NONE' and not evac and fd < 4.9 and same_layer and ready('ARMOR_SPECIAL', 'armor_special', 10)):
                    for i, aid in enumerate(armors):
                        a = ARMOR_DATA.get(aid, {})
                        if a.get('has_armor_finisher') and slot_energy >= a.get('armor_finisher_cost', 1.0) and clear:
                            action, slot, aim = 'ARMOR_SPECIAL', i, (ex, ey)
                            break
                if (action == 'NONE' and not evac and not z and me.get('has_z_mobility') and attack3d
                        and not e.get('z_layer') and fd < min(9.5, reach + 1) and not enemy_human
                        and not e_controlled and ready('Z_MOBILITY', 'z_mobility', 31)):
                    action, aim = 'Z_MOBILITY', (ex, ey)
                if (action == 'NONE' and melee_defense and not e_controlled and not me.get('defending')
                        and cd.get('attack', 0) >= 3 and ready('DEFEND', 'defend', 15) and not evac):
                    action, aim = 'DEFEND', (ex, ey)
            if (action == 'NONE' and p_id in ('motor', 'engine_core') and ready('POWER_ACTIVE', 'power_active', 9)
                    and (p_id == 'motor' and hypot(goal[0] - px, goal[1] - py) > 19
                         or p_id == 'engine_core' and .28 < en < .68 and ed > 15 and not urgent)):
                action = 'POWER_ACTIVE'
            if evac:
                exit_distance = hypot(goal[0] - px, goal[1] - py)
                if not z and me.get('has_z_mobility') and (st == 'DROPPED' or eta(px, py) <= 10) and ready('Z_MOBILITY', 'z_mobility', 30):
                    action = 'Z_MOBILITY'
                elif exit_distance > 5 and ready('DODGE', 'dodge', 12) and (eta(px, py) > 0 and eta(px, py) < exit_distance / speed + 10):
                    action, aim = 'DODGE', None

        if urgent:
            risk, ux, uy, time_left, hazard = urgent
            if not evac or eta(px, py) > 12:
                goal, why = (px + 11 * ux, py + 11 * uy), 'avoid_' + hazard
            if not human and me.get('invuln_ticks', 0) <= 4 and (time_left <= 4.3 or hazard == 'warning' and time_left <= 7 and risk > .42):
                if ready('DODGE', 'dodge', 11):
                    action, aim, kind, arg = 'DODGE', None, '', ''
                elif hazard == 'projectile' and ready('DEFEND', 'defend', 13):
                    action, aim, kind, arg = 'DEFEND', None, '', ''
            elif action == 'INTERACT' or action.startswith('SWAP'):
                action, aim, kind, arg = 'NONE', None, '', ''

        # Bounded local steering: compare movement rays for progress, wall clearance, grid safety,
        # and relative projectile motion. Switch sides only when the previous ray is obstructed.
        threat_rays = []
        if why in ('human_flee', 'kite_low_energy', 'regen_cover'):
            for d, e, ex, ey in enemy_rows[:3]:
                if d < 31 and e.get('form') != 'HUMAN':
                    threat_rays.append((d, ex, ey, 1.7 if human else .93))
        gx, gy = goal[0] - px, goal[1] - py
        gdist = hypot(gx, gy)
        mvx = mvy = 0.0
        if gdist > desired_stop and not locked:
            ux, uy = unit(gx, gy)
            look = min(8.0, max(2.4, gdist))
            best = -1e30
            if not obstacles and not shots and not danger and not hazards and not threat_rays and not evac and state(px + ux * look, py + uy * look) == 'SAFE' and 1.2 < px + ux * look < width - 1.2 and 1.2 < py + uy * look < height - 1.2:
                mvx, mvy = ux, uy
            else:
                theta = atan2(uy, ux)
                inside = blocked(px, py, .52)
                for delta in ANGLES:
                    ax, ay = cos(theta + delta * self.turn_sign), sin(theta + delta * self.turn_sign)
                    value = 2.8 * (ux * ax + uy * ay) + .45 * (self.heading[0] * ax + self.heading[1] * ay)
                    if self.stuck > 6:
                        value -= .85 * (self.heading[0] * ax + self.heading[1] * ay)
                    for fraction in (.26, .56, 1.0):
                        qx, qy = px + ax * look * fraction, py + ay * look * fraction
                        if not (.8 <= qx <= width - .8 and .8 <= qy <= height - .8):
                            value -= 9.0 if fraction < .5 else 3.8
                        s = state(qx, qy)
                        if s == 'DROPPED':
                            value -= (7.5 if not z else 2.6) if st != 'DROPPED' else .7
                        elif s == 'WARNING' and st == 'SAFE':
                            value -= 2.8
                        if obstacles and blocked(qx, qy, .52):
                            value -= (1.3 if inside else 7.4) * (1.1 - .42 * fraction)
                    for d, ex, ey, wt in threat_rays:
                        far = hypot(px + ax * look - ex, py + ay * look - ey)
                        value += wt * (far - d) / look
                    for hx, hy, hr, hcost in hazards:
                        old_dist = hypot(px - hx, py - hy)
                        new_dist = hypot(px + ax * look - hx, py + ay * look - hy)
                        if new_dist < hr + .4:
                            value -= hcost * (1.0 if old_dist > hr or new_dist < old_dist else .30)
                    for wx, wy, rad, wt in danger:
                        wt = min(13.0, wt)
                        near_blast = hypot(px + ax * speed * wt - wx, py + ay * speed * wt - wy)
                        if near_blast < rad:
                            value -= 2.0 + .55 * (rad - near_blast)
                    for qx, qy, vx, vy, rad, lim in shots:
                        dx, dy = px - qx, py - qy
                        rvx, rvy = vx - ax * speed, vy - ay * speed
                        tt = max(0.0, min(lim, (dx * rvx + dy * rvy) / max(.02, rvx * rvx + rvy * rvy)))
                        miss = hypot(dx - rvx * tt, dy - rvy * tt)
                        if miss < rad:
                            value -= (rad - miss + .5) * 2.4 / (1 + .10 * tt)
                    if value > best:
                        best, mvx, mvy = value, ax, ay
            scale = min(.9999, gdist / max(.7, speed))
            mvx, mvy = mvx * scale, mvy * scale
        if not usable:
            action, kind, arg, slot = 'NONE', '', '', 0
        if action in ('SWAP_ARMOR', 'SWAP_FINISHER', 'DETRANSFORM') or (action == 'INTERACT' and kind != 'PICKUP'):
            mvx = mvy = 0.0
        self.heading = mvx, mvy
        self.last_goal = goal
        if aim is None:
            ax, ay = unit(mvx, mvy)
            if not (ax or ay):
                ax, ay = me.get('facing_x', 1.0), me.get('facing_y', 0.0)
        else:
            # The world moves before primary actions; compensate for our own movement as well.
            ax, ay = unit(aim[0] - px - mvx * speed, aim[1] - py - mvy * speed)
        if action != 'NONE':
            self.sent[action] = t
        return BotAction(move_x=mvx, move_y=mvy, aim_x=ax * .9999, aim_y=ay * .9999, action=action,
                         slot_index=slot, item_id=arg, interact_kind=kind, reason=why)


if __name__ == '__main__':
    run_bot(MySubmissionBot)

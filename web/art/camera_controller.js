// ============================================================================
// web/art/camera_controller.js — 雙層阻尼鏡頭跟隨、動態景深縮放與觀戰自動導播模組
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art || (global.__Art = {});

  class CameraController {
    constructor() {
      this.locked = true;
      this.spectateTargetId = null;
      this.autoDirector = true;
      this._lookX = 0;
      this._lookY = 0;
      this._lastSwitchMs = 0;
    }

    setLocked(v) {
      this.locked = Boolean(v);
      return this.locked;
    }

    toggleLock() {
      this.locked = !this.locked;
      return this.locked;
    }

    setSpectateTarget(id) {
      this.spectateTargetId = id || null;
      this._lastSwitchMs = performance.now();
    }

    pickDirectorTarget(state) {
      if (!state || !Array.isArray(state.fighters)) return null;
      const alive = state.fighters.filter(f => f.form !== "ELIMINATED" && f.visible !== false);
      if (alive.length === 0) return null;
      if (alive.length === 1) return alive[0].id;

      let bestId = alive[0].id;
      let bestScore = -1e9;
      for (const f of alive) {
        let minEnemyD = 999;
        for (const o of alive) {
          if (o.id === f.id) continue;
          const d = Math.hypot(o.x - f.x, o.y - f.y);
          if (d < minEnemyD) minEnemyD = d;
        }
        let score = Math.max(0, 40 - minEnemyD) * 1.8;
        if (f.pending_finisher_id) score += 28;
        if (f.attack_anim_ticks > 0) score += 14;
        if (f.glide_style) score += 12;
        if (f.z_layer === 1) score += 8;
        if (f.energy < 35) score += 10;
        if (f.id === this.spectateTargetId) score += 6; // 防抖黏著權重
        if (score > bestScore) {
          bestScore = score;
          bestId = f.id;
        }
      }
      return bestId;
    }

    _resolveTarget(state, controlledId, replayMode, followControlled) {
      if (!state || !Array.isArray(state.fighters)) return null;
      if (controlledId && !replayMode) {
        if (!followControlled || !this.locked) return null;
        const cf = state.fighters.find(f => f.id === controlledId);
        if (cf && cf.form !== "ELIMINATED") return cf;
      }
      if (!followControlled && !this.autoDirector && !this.spectateTargetId) return null;

      let targetId = this.spectateTargetId;
      const current = targetId ? state.fighters.find(f => f.id === targetId) : null;
      const now = performance.now();
      const currentInvalid = !current || current.form === "ELIMINATED" || current.visible === false;
      if (this.autoDirector && (currentInvalid || now - this._lastSwitchMs >= 2500)) {
        const picked = this.pickDirectorTarget(state);
        if (picked && picked !== targetId) {
          this.spectateTargetId = picked;
          this._lastSwitchMs = now;
          targetId = picked;
        } else if (currentInvalid) {
          this.spectateTargetId = null;
          targetId = null;
        }
      } else if (currentInvalid) {
        return null;
      }
      if (!targetId) return null;
      const tf = state.fighters.find(f => f.id === targetId);
      return (tf && tf.form !== "ELIMINATED" && tf.visible !== false) ? tf : null;
    }

    snapToTarget(state, art, camTarget, controlledId) {
      if (!state || !camTarget) return false;
      let cf = controlledId ? state.fighters.find(f => f.id === controlledId && f.form !== "ELIMINATED") : null;
      if (!cf && this.spectateTargetId) {
        cf = state.fighters.find(f => f.id === this.spectateTargetId && f.form !== "ELIMINATED" && f.visible !== false);
      }
      if (!cf) cf = state.fighters.find(f => f.form !== "ELIMINATED" && f.visible !== false);
      if (!cf) return false;
      const ip = art && art.getInterpolatedEntityPos ? art.getInterpolatedEntityPos("fighter", cf.id) : null;
      const fx = ip ? ip.x : cf.x;
      const fy = ip ? ip.y : cf.y;
      const fe = ip ? ip.elev : (cf.elev || 0);
      this._lookX = 0;
      this._lookY = 0;
      this.locked = true;
      camTarget.set(fx, fe, fy);
      return true;
    }

    update({ state, art, dt, controlledId, replayMode, followControlled, mouseWorldPos, camTarget, camViewSize, zoomOffset }) {
      const cf = this._resolveTarget(state, controlledId, replayMode, followControlled);
      if (!cf) return null;

      const ip = art && art.getInterpolatedEntityPos ? art.getInterpolatedEntityPos("fighter", cf.id) : null;
      const fx = ip ? ip.x : cf.x;
      const fy = ip ? ip.y : cf.y;
      const fe = ip ? ip.elev : (cf.elev || 0);

      // 雙層阻尼：滑鼠 2.5m 死區 + 低頻前瞻 + 角色速度微前導
      let goalLookX = (cf.vx || 0) * 1.4;
      let goalLookY = (cf.vy || 0) * 1.4;
      if (controlledId && cf.id === controlledId && mouseWorldPos && !replayMode) {
        const dx = mouseWorldPos.x - fx;
        const dy = mouseWorldPos.y - fy;
        const d = Math.hypot(dx, dy);
        if (d > 2.5) {
          const shift = Math.min(3.0, (d - 2.5) * 0.22);
          goalLookX += (dx / d) * shift;
          goalLookY += (dy / d) * shift;
        }
      }

      const bodyAlpha = 1 - Math.exp(-14.0 * dt);
      const lookAlpha = 1 - Math.exp(-5.0 * dt);
      const zoomAlpha = 1 - Math.exp(-7.5 * dt);

      this._lookX += (goalLookX - this._lookX) * lookAlpha;
      this._lookY += (goalLookY - this._lookY) * lookAlpha;

      camTarget.x += ((fx + this._lookX) - camTarget.x) * bodyAlpha;
      camTarget.y += (fe - camTarget.y) * bodyAlpha;
      camTarget.z += ((fy + this._lookY) - camTarget.z) * bodyAlpha;

      let baseView = cf.z_layer === 1
        ? 22.5
        : (16.5 + Math.min(6.5, Math.max(0, fe) * 0.65));
      if (cf.glide_style) baseView += 2.0;
      if (cf.pending_finisher_id) baseView += 3.5;

      const desiredView = Math.max(11, Math.min(42, baseView + (zoomOffset || 0)));
      const nextViewSize = camViewSize + (desiredView - camViewSize) * zoomAlpha;

      return {
        camViewSize: nextViewSize,
        targetId: cf.id,
        changed: true,
      };
    }
  }

  Art.CameraController = CameraController;
})(window);

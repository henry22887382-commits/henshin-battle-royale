// ============================================================================
// web/art/vfx/dispatcher.js — 統一 VFX 事件分派器（委派至各類別 VFX 模組）
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    parseHex, elementColors,
    handleSlash, handleWhip, handlePunch, handleThrust, handleSlam,
    spawnElemReaction,
    handleTransformBurst, handleBeamStrike, handleTimeFreeze, handleRevert, handleKO, handleRing,
    handleWarningRing, handleHitSpark, handleDashTrail, handleExplosion, handleLobBomb, handleLightningArc,
  } = Art;

  function resetVfxCursor(engine, st) {
    if (!engine.seenVfxIds) engine.seenVfxIds = new Set();
    engine.seenVfxIds.clear();
    if (st && Array.isArray(st.vfx)) {
      for (const v of st.vfx) {
        if (v && v.id !== undefined) engine.seenVfxIds.add(v.id);
      }
    }
  }

  function processNewVfx(engine, vfxList, suppressVfx = false) {
    if (!Array.isArray(vfxList)) return;
    if (!engine.seenVfxIds) engine.seenVfxIds = new Set();

    for (const v of vfxList) {
      if (v.id === undefined || engine.seenVfxIds.has(v.id)) continue;
      engine.seenVfxIds.add(v.id);
      if (engine.seenVfxIds.size > 400) {
        engine.seenVfxIds = new Set(Array.from(engine.seenVfxIds).slice(-200));
      }
      if (suppressVfx) continue;

      const wx = v.x || 0, wz = v.y || 0, wy = (v.elev != null ? v.elev : (v.z || 0) * 4.5);
      const ec = elementColors(v.element);
      const colHex = v.color ? parseHex(v.color) : ec.main;

      switch (v.kind) {
        case "SLASH":
        case "HEAVY_SLASH":
          handleSlash(engine, v, wx, wy, wz);
          break;
        case "WHIP":
          handleWhip(engine, v, wx, wy, wz);
          break;
        case "PUNCH":
          handlePunch(engine, v, wx, wy, wz);
          break;
        case "THRUST":
        case "STAB":
          handleThrust(engine, v, wx, wy, wz);
          break;
        case "SLAM":
        case "BASH":
          handleSlam(engine, v, wx, wy, wz);
          break;
        case "ELEM_REACTION":
          spawnElemReaction(engine, v, wx, wy, wz, v.r || 4.0);
          break;
        case "TRANSFORM_BURST":
          handleTransformBurst(engine, v, wx, wy, wz, colHex);
          break;
        case "BEAM_STRIKE":
          handleBeamStrike(engine, v, wx, wy, wz);
          break;
        case "TIME_FREEZE_RING":
          handleTimeFreeze(engine, wx, wy, wz);
          break;
        case "REVERT_BURST":
          handleRevert(engine, v, wx, wy, wz, colHex);
          break;
        case "KO_BURST":
          handleKO(engine, v, wx, wy, wz);
          break;
        case "RING":
          handleRing(engine, v, wx, wy, wz, colHex);
          break;
        case "WARNING_RING":
          handleWarningRing(engine, v, wx, wy, wz, colHex);
          break;
        case "HIT_SPARK":
          handleHitSpark(engine, v, wx, wy, wz);
          break;
        case "DASH_TRAIL":
          handleDashTrail(engine, v, wx, wy, wz, colHex);
          break;
        case "EXPLOSION":
          handleExplosion(engine, v, wx, wy, wz);
          break;
        case "LOB_BOMB":
          handleLobBomb(engine, v, wx, wy, wz);
          break;
        case "LIGHTNING_ARC":
          handleLightningArc(engine, v, wx, wy, wz, colHex);
          break;
        default:
          break;
      }
    }
  }

  Object.assign(Art, {
    resetVfxCursor,
    processNewVfx,
  });
})(window);

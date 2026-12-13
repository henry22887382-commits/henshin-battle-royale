// ============================================================================
// web/art/vfx/elements.js — 五元素標準爆發與 9 種元素反應（100% 體素飄浮顆粒）
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    emitSparks, emitPuffs, emitChips,
    emitVoxelRing, emitVoxelHelix, spawnLightning3D,
    VfxRegistry, runRegisteredVfx, registerElementVfx, registerReactionVfx,
  } = Art;

  // ---- 五元素標準飄浮顆粒爆發（各元素專屬體素幾何，告別單一爆米花）----
  function burstFire(engine, wx, wy, wz, radius, intensity = 1.0) {
    // 跳動立體餘燼方塊與火舌（pEmber）＋高速火星（pSpark）
    const cnt = Math.max(12, Math.round(14 * intensity));
    for (let i = 0; i < cnt; i++) {
      const a = (i / cnt) * Math.PI * 2 + (Math.random() - 0.5) * 0.25;
      const rr = radius * (0.22 + Math.random() * 0.72);
      engine.pEmber.emit({
        x: wx + Math.cos(a) * rr, y: wy + 0.25 + Math.random() * 0.45, z: wz + Math.sin(a) * rr,
        vx: Math.cos(a) * 4.2 * intensity, vy: 2.8 + Math.random() * 4.2 * intensity, vz: Math.sin(a) * 4.2 * intensity,
        drag: 2.2, rise: 2.2, life: 0.42 + Math.random() * 0.24, pop: 0.035,
        s0: 0.95 * intensity, s1: 0.35 * intensity,
        color: i % 3 === 0 ? 0xFEF08A : (i % 2 === 0 ? 0xFF7A1E : 0xDC2626),
        sx: 5, sy: 6,
      });
    }
    emitSparks(engine, wx, wy + 0.8, wz, Math.round(12 * intensity), 0xF97316, 11 * intensity);
  }

  function burstWater(engine, wx, wy, wz, radius, intensity = 1.0) {
    // 空心水滴氣泡（pDrop）＋切水浪薄片（pRibbon）
    const drops = Math.max(14, Math.round(16 * intensity));
    for (let i = 0; i < drops; i++) {
      const a = (i / drops) * Math.PI * 2 + Math.random() * 0.3;
      const spd = (2.6 + Math.random() * radius * 0.95) * intensity;
      engine.pDrop.emit({
        x: wx + Math.cos(a) * 0.4, y: wy + 0.45, z: wz + Math.sin(a) * 0.4,
        vx: Math.cos(a) * spd, vy: 3.4 + Math.random() * 4.2, vz: Math.sin(a) * spd,
        g: 16, drag: 1.2, life: 0.48 + Math.random() * 0.24, pop: 0.03,
        s0: 0.92, s1: 0.45, color: i % 3 === 0 ? 0xE0F2FE : 0x38BDF8, floor: 0.06,
        sy: 4,
      });
    }
    emitVoxelRing(engine, wx, wy + 0.35, wz, radius * 0.85, 0x38BDF8, { altColor: 0xBAE6FD, layer: "ribbon", count: Math.round(10 * intensity), rise: 0.8, size: 0.85, life: 0.38 });
  }

  function burstElectric(engine, wx, wy, wz, radius, intensity = 1.0) {
    const bolts = Math.max(4, Math.round(5 * intensity));
    for (let i = 0; i < bolts; i++) {
      const a = (i / bolts) * Math.PI * 2 + Math.random() * 0.4;
      spawnLightning3D(
        engine, wx, wy + 0.9, wz,
        wx + Math.cos(a) * radius * 0.95, wy + 0.2 + Math.random() * 1.1, wz + Math.sin(a) * radius * 0.95,
        i % 2 === 0 ? 0xFACC15 : 0x67E8F9, 0.16 * Math.min(1.4, intensity), 6
      );
    }
    emitSparks(engine, wx, wy + 0.8, wz, Math.round(14 * intensity), 0xFDE047, 13 * intensity);
  }

  function burstIce(engine, wx, wy, wz, radius, intensity = 1.0) {
    // 純飄浮六角冰晶雪花（pCrystal）＋銳利冰刃片（pShard），不種靜態地刺
    emitVoxelRing(engine, wx, wy + 0.65, wz, radius * 0.92, 0xBAE6FD, { altColor: 0x67E8F9, layer: "crystal", count: Math.round(16 * intensity), rise: 1.5, size: 0.92, life: 0.56 });
    emitVoxelRing(engine, wx, wy + 0.45, wz, radius * 0.78, 0x38BDF8, { altColor: 0xE0F2FE, layer: "shard", count: Math.round(14 * intensity), rise: 2.0, size: 0.85, life: 0.44 });
  }

  function burstWind(engine, wx, wy, wz, radius, intensity = 1.0) {
    // 雙股高速切風薄片螺旋（pRibbon）＋外圍氣流刃
    emitVoxelHelix(engine, wx, wy + 0.1, wz, radius * 0.65, 3.2 * intensity, 0x4ADE80, 0xECFDF5, {
      strands: 2, steps: 12, layer: "ribbon", life: 0.48,
    });
    emitVoxelRing(engine, wx, wy + 0.55, wz, radius * 0.88, 0x86EFAC, { altColor: 0xECFDF5, layer: "ribbon", count: Math.round(12 * intensity), rise: 1.8, size: 0.88, life: 0.40 });
  }

  // 內建 5 元素直接註冊進 VfxRegistry.elements（與外部擴充共用同一張表）
  registerElementVfx("FIRE", burstFire);
  registerElementVfx("WATER", burstWater);
  registerElementVfx("ELECTRIC", burstElectric);
  registerElementVfx("ICE", burstIce);
  registerElementVfx("WIND", burstWind);

  function burstByElement(engine, elem, wx, wy, wz, radius, intensity = 1.0) {
    const fn = elem && VfxRegistry.elements[elem];
    if (fn) return fn(engine, wx, wy, wz, radius, intensity);
    emitSparks(engine, wx, wy + 0.7, wz, Math.round(10 * intensity), 0xE2E8F0, 9 * intensity);
  }

  // ---- 9 種內建元素反應統一註冊進 VfxRegistry.reactions（零 if/else 鏈）----
  registerReactionVfx("EVAPORATE", (engine, { wx, wy, wz, r }) => {
    emitPuffs(engine, wx, wy + 0.4, wz, 16, 0xF8FAFC, r * 0.62, 1.35, 3.8);
    emitVoxelRing(engine, wx, wy + 0.35, wz, r * 0.85, 0xF8FAFC, { layer: "puff", count: 14, rise: 3.0, size: 1.0, grow: true, life: 0.55 });
  });
  registerReactionVfx("ELECTRO_WATER", (engine, { wx, wy, wz, r }) => {
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2 + Math.random() * 0.25;
      spawnLightning3D(engine, wx, wy + 0.65, wz, wx + Math.cos(a) * r * 0.98, wy + 0.2, wz + Math.sin(a) * r * 0.98, i % 2 === 0 ? 0xFACC15 : 0x38BDF8, 0.17, 6);
    }
    emitVoxelRing(engine, wx, wy + 0.22, wz, r * 0.95, 0x38BDF8, { altColor: 0xFACC15, layer: "spark", count: 22, life: 0.40 });
  });
  registerReactionVfx("ELECTRO_SHOCK", (engine, { wx, wy, wz, r }) => {
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * Math.PI * 2 + Math.random() * 0.5;
      spawnLightning3D(engine, wx + Math.cos(a) * 0.3, wy + 0.2, wz + Math.sin(a) * 0.3, wx + Math.cos(a + 1.1) * r * 0.85, wy + 2.2, wz + Math.sin(a + 1.1) * r * 0.85, i % 2 === 0 ? 0xFDE047 : 0x67E8F9, 0.16, 6);
    }
    emitSparks(engine, wx, wy + 1.0, wz, 14, 0xFACC15, 12);
  });
  registerReactionVfx("WIND_FIRE", (engine, { wx, wy, wz, r }) => {
    emitVoxelHelix(engine, wx, wy + 0.1, wz, r * 0.78, 5.2, 0xFF7A1E, 0xFDE047, { strands: 3, steps: 16, layer: "ember", life: 0.68 });
    burstFire(engine, wx, wy, wz, r, 1.15);
  });
  registerReactionVfx("FREEZE_WATER", (engine, { wx, wy, wz, r }) => {
    emitVoxelRing(engine, wx, wy + 0.35, wz, r * 0.96, 0xBAE6FD, { altColor: 0x67E8F9, layer: "crystal", count: 20, rise: 1.3, size: 0.95, life: 0.58 });
    emitVoxelRing(engine, wx, wy + 0.55, wz, r * 0.78, 0x38BDF8, { altColor: 0xF0F9FF, layer: "shard", count: 14, rise: 2.0, size: 0.82, life: 0.46 });
  });
  registerReactionVfx("SHATTER", (engine, { wx, wy, wz, r }) => {
    emitVoxelRing(engine, wx, wy + 0.85, wz, r * 0.95, 0x67E8F9, { altColor: 0xFFFFFF, layer: "shard", count: 20, rise: 2.0, life: 0.42 });
    emitVoxelRing(engine, wx, wy + 1.0, wz, r * 0.72, 0xBAE6FD, { layer: "crystal", count: 12, rise: 2.6, life: 0.48 });
    emitSparks(engine, wx, wy + 0.9, wz, 14, 0xFFFFFF, 14);
    engine.pStar.emit({ x: wx, y: wy + 1.0, z: wz, life: 0.28, pop: 0.025, s0: 1.55, s1: 2.1, color: 0xBAE6FD });
    engine.onShake(0.35);
  });
  registerReactionVfx("WAKE_CRIT", (engine, { wx, wy, wz, r }) => {
    emitVoxelRing(engine, wx, wy + 1.0, wz, r * 1.05, 0xA855F7, { implode: true, layer: "rune", count: 16, life: 0.28 });
    emitVoxelRing(engine, wx, wy + 1.0, wz, r * 0.95, 0xFACC15, { altColor: 0xDDD6FE, layer: "note", count: 14, rise: 2.4, life: 0.46 });
    engine.pStar.emit({ x: wx, y: wy + 1.1, z: wz, life: 0.30, pop: 0.025, s0: 1.7, s1: 2.2, color: 0xFACC15 });
    engine.onShake(0.32);
  });
  registerReactionVfx("IGNITE", (engine, { wx, wy, wz, r }) => {
    burstFire(engine, wx, wy, wz, r * 0.9, 1.0);
    emitPuffs(engine, wx, wy + 0.6, wz, 7, 0x334155, r * 0.5, 0.95, 2.8);
  });
  registerReactionVfx("HYDRANT_BURST", (engine, { wx, wy, wz, r }) => {
    for (let i = 0; i < 24; i++) {
      const a = Math.random() * Math.PI * 2;
      const spd = 2.0 + Math.random() * 5.2;
      engine.pDrop.emit({
        x: wx + Math.cos(a) * 0.25, y: wy + 0.6, z: wz + Math.sin(a) * 0.25,
        vx: Math.cos(a) * spd, vy: 6.5 + Math.random() * 5.5, vz: Math.sin(a) * spd,
        g: 18, drag: 0.9, life: 0.54 + Math.random() * 0.28, pop: 0.03,
        s0: 1.05, s1: 0.45, color: i % 3 === 0 ? 0xE0F2FE : 0x38BDF8, floor: 0.08, sy: 5,
      });
    }
    emitVoxelRing(engine, wx, wy + 0.4, wz, r * 0.85, 0xBAE6FD, { altColor: 0x38BDF8, layer: "ribbon", count: 12, rise: 2.0, life: 0.42 });
  });

  function spawnElemReaction(engine, v, wx, wy, wz, r) {
    runRegisteredVfx(VfxRegistry.reactions, v.reaction || "", engine, { v, wx, wy, wz, r });
  }

  Object.assign(Art, {
    burstFire, burstWater, burstElectric, burstIce, burstWind, burstByElement,
    spawnElemReaction,
  });
})(window);

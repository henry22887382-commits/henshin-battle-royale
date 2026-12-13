// ============================================================================
// web/art/vfx/rules_aura.js — 領域／規則／必殺環／變身覺醒類別（100% 體素飄浮顆粒）
// 徹底移除光滑半圓穹頂與光滑圓環，全面使用體素方塊與飄浮粒子
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    addActiveFx,
    emitSparks, emitPuffs, emitChips,
    emitVoxelRing, emitVoxelHelix, emitVoxelColumn,
    spawnLightning3D,
    burstFire, burstWater, burstElectric, burstIce, burstByElement,
    VfxRegistry, runRegisteredVfx,
  } = Art;

  // 神之御數專用：純體素方塊 12 刻度時鐘陣 + 逆轉驟停體素指針
  function spawnVoxelClockDial(engine, wx, wy, wz, radius = 8.5) {
    const grp = new THREE.Group();
    grp.position.set(wx, wy + 0.35, wz);
    const tickGeo = new THREE.BoxGeometry(0.32, 0.20, 0.95);
    const tickMat = new THREE.MeshBasicMaterial({ color: 0xC084FC });
    const majorMat = new THREE.MeshBasicMaterial({ color: 0xFACC15 });
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2;
      const isMajor = (i % 3 === 0);
      const tk = new THREE.Mesh(tickGeo, isMajor ? majorMat : tickMat);
      tk.position.set(Math.sin(a) * radius, 0.05, Math.cos(a) * radius);
      tk.rotation.y = a;
      if (isMajor) tk.scale.set(1.5, 1.4, 1.45);
      grp.add(tk);
    }
    const hourGeo = new THREE.BoxGeometry(0.24, 0.18, radius * 0.52);
    hourGeo.translate(0, 0.12, radius * 0.26);
    const minGeo = new THREE.BoxGeometry(0.16, 0.18, radius * 0.78);
    minGeo.translate(0, 0.18, radius * 0.39);
    const handMat = new THREE.MeshBasicMaterial({ color: 0xFEF08A });
    const hourHand = new THREE.Mesh(hourGeo, handMat);
    const minHand = new THREE.Mesh(minGeo, handMat);
    grp.add(hourHand, minHand);

    addActiveFx(engine, {
      mesh: grp, age: 0, life: 1.30,
      mats: [tickMat, majorMat, handMat], geos: [tickGeo, hourGeo, minGeo],
      update(dt, u) {
        const pop = Math.min(1.0, 0.2 + u * 6.0);
        const fade = u > 0.72 ? Math.max(0.02, (1 - u) / 0.28) : 1.0;
        grp.scale.set(pop, fade, pop);
        const spinFactor = Math.max(0, 1 - u * 1.45);
        minHand.rotation.y -= dt * 15.0 * spinFactor;
        hourHand.rotation.y -= dt * 4.2 * spinFactor;
      },
    });
  }

  // 體素粒子構成的天際光柱（相容外部直接呼叫 spawn3DBeam）
  function spawn3DBeam(engine, wx, wz, radius, height, colorHex, life = 0.48) {
    emitVoxelColumn(engine, wx, 0.1, wz, Math.max(0.8, radius), height, colorHex, 0xFFFFFF, {
      count: Math.max(24, Math.min(54, Math.round(height * 2.0))),
      life,
    });
  }

  // ---- 必殺技 / 武裝必殺專屬 RING 特效註冊表（各招專屬體素幾何：音符／毒泡／雪花／符文／餘燼／飄帶）----
  const FINISHER_RING_FX = {
    // 安魂搖籃曲：上升飄浮的體素八分音符 ♪（pNote）＋夢幻星塵（pStar）＋空心淡紫符文圈（0 爆米花！）
    requiem_lullaby(engine, wx, wy, wz, r) {
      emitVoxelRing(engine, wx, wy + 0.45, wz, r * 0.90, 0xDDD6FE, { altColor: 0xA855F7, layer: "note", count: 18, rise: 2.4, size: 0.95, life: 0.92 });
      emitVoxelRing(engine, wx, wy + 0.75, wz, r * 0.58, 0xE9D5FF, { altColor: 0xC084FC, layer: "star", count: 12, rise: 2.8, size: 0.65, life: 0.85 });
      emitVoxelRing(engine, wx, wy + 0.25, wz, r * 0.96, 0xA855F7, { altColor: 0xDDD6FE, layer: "rune", count: 16, rise: 1.4, size: 0.75, life: 0.76 });
      engine.onShake(0.18);
    },

    // 惡毒投擲落地爆開：大量冒起爆裂的空心螢光綠／紫體素毒泡環（pDrop）＋毒液晶濺（pShard）＋極少量底層毒霧
    venom_throw(engine, wx, wy, wz, r) {
      emitVoxelRing(engine, wx, wy + 0.35, wz, r * 0.92, 0x4ADE80, { altColor: 0xA855F7, layer: "drop", count: 24, rise: 2.6, size: 1.05, life: 0.76 });
      emitVoxelRing(engine, wx, wy + 0.55, wz, r * 0.62, 0xA855F7, { altColor: 0x86EFAC, layer: "drop", count: 16, rise: 3.2, size: 0.85, life: 0.84 });
      emitVoxelRing(engine, wx, wy + 0.30, wz, r * 0.80, 0x84CC16, { altColor: 0x9333EA, layer: "shard", count: 14, rise: 1.8, size: 0.78, life: 0.48 });
      emitPuffs(engine, wx, wy + 0.25, wz, 6, 0x581C87, r * 0.55, 1.05, 1.2);
      engine.onShake(0.28);
    },

    // 最終衝擊：橘金超載餘燼（pEmber）＋符文螺旋＋爆散星火
    final_impact(engine, wx, wy, wz, r) {
      emitVoxelHelix(engine, wx, wy + 0.2, wz, Math.min(3.0, r * 0.65), 3.8, 0xF97316, 0xFACC15, { strands: 2, steps: 10, layer: "ember", life: 0.48 });
      emitVoxelRing(engine, wx, wy + 0.35, wz, r * 1.0, 0xFACC15, { altColor: 0xF97316, layer: "spark", count: 22, life: 0.40 });
      emitSparks(engine, wx, wy + 0.9, wz, 16, 0xFACC15, 13);
      engine.onShake(0.38);
    },

    // 火熱一擊：三股火焰餘燼龍捲（pEmber）＋烈焰爆散
    blazing_strike(engine, wx, wy, wz, r) {
      emitVoxelHelix(engine, wx, wy + 0.1, wz, r * 0.72, 4.6, 0xFF7A1E, 0xFDE047, { strands: 3, steps: 14, layer: "ember", life: 0.58 });
      burstFire(engine, wx, wy, wz, r, 1.3);
      engine.onShake(0.36);
    },

    // 流水衝浪：海藍雙股切水飄帶螺旋（pRibbon）＋水滴泡泡飛濺（pDrop）
    tidal_surf(engine, wx, wy, wz, r) {
      emitVoxelHelix(engine, wx, wy + 0.1, wz, r * 0.75, 3.6, 0x38BDF8, 0xE0F2FE, { strands: 2, steps: 14, layer: "ribbon", life: 0.54 });
      burstWater(engine, wx, wy, wz, r, 1.35);
      engine.onShake(0.30);
    },

    // 霹靂圓圈：六角陣列落雷＋跳動高壓電火花顆粒圈
    thunder_circle(engine, wx, wy, wz, r) {
      for (let i = 0; i < 6; i++) {
        const a = (i / 6) * Math.PI * 2;
        const tx = wx + Math.cos(a) * r * 0.82;
        const tz = wz + Math.sin(a) * r * 0.82;
        spawnLightning3D(engine, tx, wy + 8.5, tz, tx, wy + 0.15, tz, i % 2 === 0 ? 0xFACC15 : 0x38BDF8, 0.18, 6);
      }
      emitVoxelRing(engine, wx, wy + 0.3, wz, r * 0.98, 0xFACC15, { altColor: 0x67E8F9, layer: "spark", count: 24, life: 0.42 });
      burstElectric(engine, wx, wy, wz, r, 1.25);
      engine.onShake(0.38);
    },

    // 永凍迴旋：逆旋六角雪花雙螺旋（pCrystal）＋外圈銳利冰刃（pShard）
    permafrost_spin(engine, wx, wy, wz, r) {
      emitVoxelHelix(engine, wx, wy + 0.1, wz, r * 0.78, 3.8, 0xBAE6FD, 0x38BDF8, { strands: 2, steps: 14, ccw: true, layer: "crystal", life: 0.56 });
      burstIce(engine, wx, wy, wz, r * 0.95, 1.15);
      engine.onShake(0.32);
    },

    // 氣功拳：向內聚氣符文微粒＋向外切風氣壓爆散
    ki_fist(engine, wx, wy, wz, r) {
      emitVoxelRing(engine, wx, wy + 1.0, wz, Math.max(2.6, r * 1.2), 0x38BDF8, { implode: true, layer: "rune", count: 14, life: 0.26 });
      emitVoxelRing(engine, wx, wy + 1.0, wz, Math.max(3.0, r * 1.3), 0x4ADE80, { altColor: 0xE0F2FE, layer: "ribbon", count: 16, life: 0.36 });
    },

    // 反射斗篷（武裝必殺）：紫銀空心符文方框（pRuneBit）＋晶刃向外彈開
    reflect_cloak(engine, wx, wy, wz, r) {
      emitVoxelRing(engine, wx, wy + 0.9, wz, r * 1.0, 0xA855F7, { altColor: 0xE0F2FE, layer: "rune", count: 20, rise: 1.4, life: 0.50 });
      emitVoxelRing(engine, wx, wy + 0.9, wz, r * 0.85, 0xE9D5FF, { layer: "shard", count: 14, rise: 1.0, life: 0.42 });
      engine.onShake(0.30);
    },

    // 三連重砲（武裝必殺）：砲口餘燼（pEmber）與真實硝煙塊
    triple_cannon(engine, wx, wy, wz, r) {
      burstFire(engine, wx, wy + 0.4, wz, r * 0.78, 1.15);
      emitPuffs(engine, wx, wy + 0.9, wz, 8, 0x475569, 1.8, 1.05, 2.4);
      engine.onShake(0.34);
    },
  };

  // ---- 變身 / 特殊形態覺醒 / 魔物重生 / Boss 現身 ----
  function handleTransformBurst(engine, v, wx, wy, wz, colHex) {
    const r = v.r || 4.0;
    const sub = v.subtype || "";
    if (runRegisteredVfx(VfxRegistry.transforms, sub, engine, { v, wx, wy, wz, r, colHex })) return;

    if (sub === "awaken") {
      // 特殊形態覺醒：三股黃金升華螺旋顆粒流＋衝天金色顆粒柱＋星雨（低遮蔽無中心死白）
      emitVoxelColumn(engine, wx, wy + 0.1, wz, 1.7, 14, 0xFACC15, 0xFDE047, { count: 34, life: 0.64 });
      emitVoxelHelix(engine, wx, wy + 0.1, wz, 2.5, 6.2, 0xFACC15, 0xF59E0B, { strands: 3, steps: 14, life: 0.72 });
      emitVoxelRing(engine, wx, wy + 0.35, wz, r * 1.05, 0xFDE047, { altColor: 0xF59E0B, layer: "star", count: 16, rise: 2.6, life: 0.64 });
      emitSparks(engine, wx, wy + 1.2, wz, 20, 0xFACC15, 14);
      engine.onShake(0.50);
      return;
    }

    if (sub === "boss_spawn") {
      // Boss 現身：暗紫體素深淵柱＋六道紫雷＋大範圍暗紫飄浮灰燼
      emitVoxelColumn(engine, wx, wy + 0.1, wz, 2.6, 20, 0x9333EA, 0xF43F5E, { count: 48, life: 0.78 });
      emitVoxelRing(engine, wx, wy + 0.35, wz, r * 1.2, 0xA855F7, { altColor: 0xF43F5E, count: 28, rise: 2.2, life: 0.68 });
      for (let i = 0; i < 6; i++) {
        const a = (i / 6) * Math.PI * 2;
        spawnLightning3D(engine, wx, wy + 10, wz, wx + Math.cos(a) * r, wy + 0.2, wz + Math.sin(a) * r, 0xC084FC, 0.20, 7);
      }
      engine.onShake(0.70);
      return;
    }

    if (sub === "monster_spawn") {
      // 魔物重生：貼地向內收斂的青色體素微粒
      emitVoxelRing(engine, wx, wy + 0.25, wz, r * 0.95, 0x38BDF8, { altColor: 0xBAE6FD, implode: true, count: 16, rise: 1.6, size: 0.65, life: 0.50 });
      return;
    }

    // 一般變身：青藍雙股螺旋上衝體素顆粒＋爆散星火（低遮蔽）
    emitVoxelHelix(engine, wx, wy + 0.1, wz, 1.8, 4.4, colHex, 0x7DD3FC, { strands: 2, steps: 12, life: 0.52 });
    emitVoxelRing(engine, wx, wy + 0.35, wz, r * 0.88, colHex, { altColor: 0x7DD3FC, layer: "spark", count: 16, rise: 1.4, life: 0.42 });
    engine.onShake(0.28);
  }

  // ---- 天降光柱（聖裁 / Boss 天雷）----
  function handleBeamStrike(engine, v, wx, wy, wz) {
    const r = v.r || 6.0;
    if (runRegisteredVfx(VfxRegistry.skills, v.finisher_id || "", engine, { v, wx, wy, wz, r, kind: v.kind })) return;
    if (v.finisher_id === "divine_judgment") {
      // 聖裁：天際傾瀉金橙體素光柱顆粒＋四道落地聖雷＋低遮蔽星爆（無死白遮蔽）
      emitVoxelColumn(engine, wx, wy + 0.2, wz, r * 0.42, 20, 0xFACC15, 0xF59E0B, { count: 42, downward: true, life: 0.60 });
      emitVoxelRing(engine, wx, wy + 0.3, wz, r * 1.1, 0xFACC15, { altColor: 0xF59E0B, layer: "spark", count: 26, rise: 1.8, life: 0.52 });
      emitVoxelRing(engine, wx, wy + 1.0, wz, r * 0.75, 0xFDE047, { layer: "star", count: 12, rise: 2.8, life: 0.54 });
      for (let i = 0; i < 4; i++) {
        const a = (i / 4) * Math.PI * 2 + 0.4;
        spawnLightning3D(engine, wx, 24, wz, wx + Math.cos(a) * r * 0.78, wy + 0.15, wz + Math.sin(a) * r * 0.78, 0xFDE047, 0.22, 8);
      }
      engine.onShake(0.70);
    } else {
      emitVoxelColumn(engine, wx, wy + 0.2, wz, r * 0.42, 20, 0xA855F7, 0xFACC15, { count: 44, downward: true, life: 0.58 });
      emitVoxelRing(engine, wx, wy + 0.28, wz, r * 1.0, 0xC084FC, { altColor: 0xFACC15, layer: "spark", count: 24, life: 0.48 });
      for (let i = 0; i < 3; i++) {
        const a = (i / 3) * Math.PI * 2;
        spawnLightning3D(engine, wx, 20, wz, wx + Math.cos(a) * r * 0.65, wy + 0.15, wz + Math.sin(a) * r * 0.65, 0xFACC15, 0.22, 7);
      }
      engine.onShake(0.65);
    }
  }

  // ---- 神之御數（時間暫停）----
  function handleTimeFreeze(engine, wx, wy, wz) {
    spawnVoxelClockDial(engine, wx, wy, wz, 8.5);
    emitVoxelRing(engine, wx, wy + 0.6, wz, 13.0, 0xA855F7, { altColor: 0xFACC15, implode: true, layer: "spark", count: 32, rise: 1.4, life: 0.72 });
    emitVoxelHelix(engine, wx, wy + 0.2, wz, 3.8, 5.5, 0xA855F7, 0xFDE047, { strands: 2, steps: 16, ccw: true, life: 0.85 });
    engine.onShake(0.60);
  }

  // ---- 解除變身 / 淘汰 / 一般 RING ----
  function handleRevert(engine, v, wx, wy, wz, colHex) {
    const isForced = (v.color === "#ef4444");
    emitVoxelRing(engine, wx, wy + 0.9, wz, v.r || 2.6, colHex, {
      implode: !isForced, layer: isForced ? "shard" : "rune", count: isForced ? 20 : 14, life: 0.44,
    });
    if (isForced) {
      emitSparks(engine, wx, wy + 1.0, wz, 12, 0xFCA5A5, 11);
      engine.onShake(0.30);
    }
  }

  function handleKO(engine, v, wx, wy, wz) {
    emitVoxelColumn(engine, wx, wy + 0.2, wz, 1.6, 13, 0xEF4444, 0xF59E0B, { count: 30, life: 0.52 });
    emitVoxelRing(engine, wx, wy + 0.5, wz, (v.r || 5.5) * 1.0, 0xEF4444, { altColor: 0xFACC15, layer: "chip", count: 24, rise: 1.6, life: 0.54 });
    emitSparks(engine, wx, wy + 1.2, wz, 22, 0xEF4444, 14);
    engine.onShake(0.65);
  }

  function handleRing(engine, v, wx, wy, wz, colHex) {
    const r = v.r || 3.5;
    const fid = v.finisher_id || "";
    if (runRegisteredVfx(VfxRegistry.skills, fid, engine, { v, wx, wy, wz, r, colHex, kind: v.kind })) return;
    if (fid && FINISHER_RING_FX[fid]) {
      FINISHER_RING_FX[fid](engine, wx, wy, wz, r);
    } else if (v.element && v.element !== "NONE") {
      burstByElement(engine, v.element, wx, wy, wz, r, 0.95);
    } else {
      emitVoxelRing(engine, wx, wy + 0.3, wz, r * 0.9, colHex, { layer: "spark", count: 16, life: 0.38 });
    }
  }

  Object.assign(Art, {
    spawn3DBeam,
    FINISHER_RING_FX,
    handleTransformBurst,
    handleBeamStrike,
    handleTimeFreeze,
    handleRevert,
    handleKO,
    handleRing,
  });
})(window);

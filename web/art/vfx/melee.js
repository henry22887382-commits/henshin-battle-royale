// ============================================================================
// web/art/vfx/melee.js — 近戰／斬擊／突刺／重砸類別（100% 體素飄浮顆粒＋硬邊刀光）
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    elementColors,
    buildSolidCrescentGeo, addActiveFx,
    emitSparks, emitPuffs, emitChips,
    emitVoxelRing, emitVoxelHelix, emitVoxelColumn,
    VfxRegistry, runRegisteredVfx,
  } = Art;

  // 高對比三層體素鋸齒刀光（硬邊不透明主弧 + 亮色刃邊 + 外緣體素方塊齒紋 + 沿弧飛濺顆粒）
  // 嚴格對齊實際命中半徑 radius（外緣 = radius）與目標方向 yaw = atan2(dz, dx)
  function spawnSlashArc3D(engine, wx, wy, wz, yaw, radius, colorHex, isHeavy = false, tilt = 0, opts = {}) {
    const coreHex = opts.coreColor ?? (isHeavy ? colorHex : 0xFEF9C3);
    const isWhip = !!opts.isWhip;
    const flip = opts.flip ?? ((engine._slashFlip = -(engine._slashFlip || -1)));
    const arcAng = opts.arcAngle ?? (isWhip ? Math.PI * 1.42 : (isHeavy ? Math.PI * 1.24 : Math.PI * 1.08));

    const grp = new THREE.Group();
    grp.position.set(wx, wy, wz);
    // Three.js rotation.y 逆時針為正，故對齊 XZ 平面 atan2(dz, dx) 必須取 -yaw！
    const startRotY = -yaw - flip * (arcAng * 0.34);
    grp.rotation.y = startRotY;
    grp.rotation.z = tilt || ((Math.random() - 0.5) * 0.32);

    // 1. 主體厚實硬邊月牙（不透明飽和色，外緣精準貼齊 radius）
    const innerRatio = isWhip ? 0.64 : (isHeavy ? 0.40 : 0.48);
    const geoOuter = buildSolidCrescentGeo(radius * innerRatio, radius, arcAng, isHeavy ? 0.28 : 0.19, 18);
    const matOuter = new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide });
    const mOuter = new THREE.Mesh(geoOuter, matOuter);

    // 2. 銳利亮色刃口帶（細長高對比邊線，絕不塗白中心）
    const geoEdge = buildSolidCrescentGeo(radius * (isWhip ? 0.84 : 0.78), radius * 1.01, arcAng * 0.92, isHeavy ? 0.34 : 0.24, 16);
    const matEdge = new THREE.MeshBasicMaterial({ color: coreHex, side: THREE.DoubleSide });
    const mEdge = new THREE.Mesh(geoEdge, matEdge);
    mEdge.position.y = 0.05;

    // 3. 暗色／內緣收邊（增加層次立體感，避免刀光單薄素面）
    const geoBack = buildSolidCrescentGeo(radius * (innerRatio - 0.08), radius * (innerRatio + 0.14), arcAng * 0.86, 0.10, 14);
    const matBack = new THREE.MeshBasicMaterial({ color: 0x0F172A, side: THREE.DoubleSide, transparent: true, opacity: 0.42 });
    const mBack = new THREE.Mesh(geoBack, matBack);
    mBack.position.y = -0.04;

    grp.add(mBack, mOuter, mEdge);

    // 4. 外弧體素鋸齒方塊群（讓圓弧帶有明確體素塊感與外框邊界）
    const teethCount = isHeavy ? 11 : 8;
    const toothSize = Math.max(0.16, Math.min(0.38, radius * 0.068));
    const toothGeo = new THREE.BoxGeometry(toothSize * 1.35, toothSize * 0.72, toothSize * 0.95);
    for (let i = 0; i < teethCount; i++) {
      const u = (i + 0.5) / teethCount;
      const a = (u - 0.5) * arcAng * 0.92;
      const env = Math.sin(u * Math.PI);
      const rTooth = radius * (0.94 + 0.08 * (i % 2));
      const tk = new THREE.Mesh(toothGeo, i % 2 === 0 ? matEdge : matOuter);
      tk.position.set(Math.cos(a) * rTooth, 0.08 * env, Math.sin(a) * rTooth);
      tk.rotation.y = -a;
      const sc = 0.55 + 0.75 * env;
      tk.scale.set(sc, sc, sc);
      grp.add(tk);
    }

    const life = isHeavy ? 0.27 : (isWhip ? 0.22 : 0.19);
    const sweepSpeed = isHeavy ? 5.8 : 7.4;
    addActiveFx(engine, {
      mesh: grp, age: 0, life,
      mats: [matOuter, matEdge, matBack], geos: [geoOuter, geoEdge, geoBack, toothGeo],
      update(dt, u) {
        grp.rotation.y += flip * sweepSpeed * dt;
        const scXZ = (0.86 + u * 0.22) * (1.0 - Math.pow(u, 2.8));
        const scY = Math.max(0.05, 1.0 - u * u);
        grp.scale.set(Math.max(0.04, scXZ), scY, Math.max(0.04, scXZ));
      },
    });

    // 5. 沿精準外弧（0.82R ~ 1.04R）噴出飽滿體素火星與方塊碎屑，普攻在混戰中也一眼清晰
    const sparkCount = isHeavy ? 20 : 14;
    for (let i = 0; i < sparkCount; i++) {
      const u = i / Math.max(1, sparkCount - 1);
      const a = yaw + (u - 0.5) * arcAng;
      const rr = radius * (0.80 + Math.random() * 0.24);
      const tangX = -Math.sin(a) * flip;
      const tangZ = Math.cos(a) * flip;
      engine.pSpark.emit({
        x: wx + Math.cos(a) * rr, y: wy + (Math.random() - 0.5) * 0.35, z: wz + Math.sin(a) * rr,
        vx: Math.cos(a) * (6.5 + radius * 0.9) + tangX * 4.5,
        vy: 1.4 + Math.random() * 2.6,
        vz: Math.sin(a) * (6.5 + radius * 0.9) + tangZ * 4.5,
        g: 12, drag: 3.6, life: 0.22 + Math.random() * 0.10, pop: 0.025,
        s0: isHeavy ? 1.12 : 0.95, s1: 0.28,
        color: i % 3 === 0 ? coreHex : colorHex,
      });
    }
    const shardCount = isHeavy ? 10 : 6;
    for (let i = 0; i < shardCount; i++) {
      const a = yaw + ((i + 0.5) / shardCount - 0.5) * arcAng * 0.88;
      const rr = radius * 0.92;
      engine.pShard.emit({
        x: wx + Math.cos(a) * rr, y: wy + 0.05, z: wz + Math.sin(a) * rr,
        vx: Math.cos(a) * 4.2, vy: 1.2 + Math.random() * 1.6, vz: Math.sin(a) * 4.2,
        drag: 3.0, rise: 0.6, life: 0.26 + Math.random() * 0.12, pop: 0.025,
        s0: isHeavy ? 0.92 : 0.68, s1: 0.22,
        color: i % 2 === 0 ? colorHex : coreHex,
        sx: 8, sy: 8,
      });
    }
  }

  // 純體素方柱穿刺槍芒（100% 體素方塊堆疊、無光滑圓錐，長度精準對齊突刺射程 + 尖端爆星）
  function spawnThrustCone3D(engine, wx, wy, wz, yaw, length, colorHex, opts = {}) {
    const coreHex = opts.coreColor ?? 0xFEF9C3;
    const isStab = !!opts.isStab;
    const dx = Math.sin(yaw), dz = Math.cos(yaw);
    const tx = wx + dx * length;
    const tz = wz + dz * length;

    const grp = new THREE.Group();
    grp.position.set(wx + dx * length * 0.5, wy, wz + dz * length * 0.5);
    grp.rotation.y = yaw;

    const wOuter = isStab ? 0.34 : 0.52;
    const outerGeo = new THREE.BoxGeometry(wOuter, wOuter, length * 0.96);
    const coreGeo = new THREE.BoxGeometry(wOuter * 0.48, wOuter * 0.48, length * 1.06);
    const finGeo = new THREE.BoxGeometry(wOuter * 1.65, wOuter * 0.42, length * 0.28);
    const matOuter = new THREE.MeshBasicMaterial({ color: colorHex });
    const matCore = new THREE.MeshBasicMaterial({ color: coreHex });

    const mOuter = new THREE.Mesh(outerGeo, matOuter);
    const mCore = new THREE.Mesh(coreGeo, matCore);
    const mFinH = new THREE.Mesh(finGeo, matOuter);
    mFinH.position.z = length * 0.18;
    const mFinV = new THREE.Mesh(finGeo, matOuter);
    mFinV.position.z = length * 0.18;
    mFinV.rotation.z = Math.PI * 0.5;
    grp.add(mOuter, mCore, mFinH, mFinV);

    addActiveFx(engine, {
      mesh: grp, age: 0, life: 0.20,
      mats: [matOuter, matCore], geos: [outerGeo, coreGeo, finGeo],
      update(dt, u) {
        grp.rotation.z += 15 * dt;
        const sc = Math.max(0.04, 1.0 - u * u * u);
        grp.scale.set(sc, sc, 1.0 + u * 0.16);
      },
    });

    // 沿槍身噴灑高速體素火星 + 尖端精準爆星（對齊標準化前的高辨識打擊感）
    const steps = Math.max(7, Math.min(14, Math.round(length * 2.4)));
    for (let i = 0; i < steps; i++) {
      const t = i / steps;
      const spread = (1 - t) * 0.38;
      engine.pSpark.emit({
        x: wx + dx * (length * t) + (Math.random() - 0.5) * spread,
        y: wy + (Math.random() - 0.5) * spread,
        z: wz + dz * (length * t) + (Math.random() - 0.5) * spread,
        vx: dx * (12 + t * 8), vy: (Math.random() - 0.5) * 1.4, vz: dz * (12 + t * 8),
        g: 0, drag: 3.2, life: 0.20 + t * 0.08, pop: 0.02,
        s0: 1.1 - t * 0.4, s1: 0.25, color: i % 3 === 0 ? coreHex : colorHex,
      });
    }
    engine.pStar.emit({ x: tx, y: wy + 0.05, z: tz, life: 0.20, pop: 0.02, s0: 1.35, s1: 2.2, color: coreHex });
    emitSparks(engine, tx, wy, tz, 10, colorHex, 11);
  }

  // 水平／交叉體素裂線爆發（沿線高速爆散發光方塊顆粒）
  function emitSlashLineBurst(engine, wx, wy, wz, yaw, radius, colorMain, colorCore = 0xFFFFFF, count = 22) {
    const dx = Math.cos(yaw), dz = Math.sin(yaw);
    for (let i = 0; i < count; i++) {
      const u = (i / Math.max(1, count - 1)) * 2 - 1;
      const px = wx + dx * u * radius;
      const pz = wz + dz * u * radius;
      engine.pSpark.emit({
        x: px, y: wy + (Math.random() - 0.5) * 0.3, z: pz,
        vx: -dz * (Math.random() - 0.5) * 8 + dx * u * 5,
        vy: 1.2 + Math.random() * 2.6,
        vz: dx * (Math.random() - 0.5) * 8 + dz * u * 5,
        g: 6, drag: 3.2, life: 0.26 + Math.random() * 0.16, pop: 0.02,
        s0: 1.15, s1: 0.3, color: i % 3 === 0 ? colorCore : colorMain,
      });
    }
  }

  // ---- SLASH / WHIP 分派（精準對齊後端 _melee_hit / 必殺技真實命中範圍）----
  function handleSlash(engine, v, wx, wy, wz) {
    const ec = elementColors(v.element);
    const hasTarget = (v.tx !== undefined && v.ty !== undefined);
    const dist = hasTarget ? Math.hypot(v.tx - v.x, v.ty - v.y) : 0;
    const yaw = (hasTarget && dist > 0.05) ? Math.atan2(v.ty - v.y, v.tx - v.x) : 0;
    const isWhip = (v.kind === "WHIP");
    const rawR = v.r || (dist > 0.4 ? dist : 3.2);
    const fid = v.finisher_id || "";
    if (runRegisteredVfx(VfxRegistry.skills, fid, engine, { v, wx, wy, wz, r: rawR, yaw, kind: v.kind })) return;

    if (fid === "iaido_finisher") {
      // 必殺・拔刀：精準對齊 fin.range_radius，赤紅＋銀邊雙層體素一閃 + 血櫻碎塊（無中心塗白）
      const r = Math.max(4.0, rawR);
      spawnSlashArc3D(engine, wx, wy + 1.1, wz, yaw, r, 0xF43F5E, true, 0, { coreColor: 0xFDA4AF, flip: 1 });
      spawnSlashArc3D(engine, wx, wy + 1.32, wz, yaw + 0.12, r * 0.88, 0xFB7185, true, 0.12, { coreColor: 0xFFE4E6, flip: -1 });
      emitSlashLineBurst(engine, wx, wy + 1.15, wz, yaw, r, 0xF43F5E, 0xFDA4AF, 24);
      emitChips(engine, wx, wy + 1.2, wz, 16, 0xFDA4AF, 11);
      emitVoxelRing(engine, wx, wy + 0.4, wz, r * 0.92, 0xF43F5E, { altColor: 0xFDA4AF, layer: "spark", count: 20, life: 0.36 });
      engine.pStar.emit({ x: wx, y: wy + 1.25, z: wz, life: 0.24, pop: 0.02, s0: 1.25, s1: 1.6, color: 0xF43F5E });
      engine.onShake(0.55);
      return;
    }

    if (fid === "sacred_dance") {
      // 神聖之舞：交錯金色體素刀光 + 飄散金色符文方框與星火
      const r = Math.max(3.2, rawR);
      spawnSlashArc3D(engine, wx, wy + 1.05, wz, yaw, r, 0xFACC15, false, 0.38, { coreColor: 0xFEF9C3, flip: 1 });
      spawnSlashArc3D(engine, wx, wy + 1.05, wz, yaw + 0.32, r * 0.90, 0xF59E0B, false, -0.38, { coreColor: 0xFEF08A, flip: -1 });
      emitSlashLineBurst(engine, wx, wy + 1.1, wz, yaw, r * 0.95, 0xFACC15, 0xFEF9C3, 14);
      emitVoxelRing(engine, wx, wy + 1.1, wz, r * 0.78, 0xFEF08A, { altColor: 0xFACC15, layer: "rune", count: 10, rise: 2.2, size: 0.72, life: 0.46 });
      engine.onShake(0.18);
      return;
    }

    if (fid === "reaper_scythe") {
      // 死神鐮刀：後端以自身為圓心半徑 6.2 橫掃 -> 外緣精準對齊 6.2 + 向內收捲暗影晶刃
      const r = Math.max(5.0, rawR * 0.96);
      spawnSlashArc3D(engine, wx, wy + 1.1, wz, yaw, r, 0x9333EA, true, 0.22, { coreColor: 0xF43F5E, arcAngle: Math.PI * 1.45, flip: 1 });
      spawnSlashArc3D(engine, wx, wy + 1.1, wz, yaw, r * 0.88, 0xEF4444, true, -0.22, { coreColor: 0xFDA4AF, arcAngle: Math.PI * 1.35, flip: -1 });
      emitVoxelRing(engine, wx, wy + 0.9, wz, r * 0.96, 0x7E22CE, { altColor: 0xEF4444, implode: true, layer: "shard", count: 20, life: 0.42 });
      emitSparks(engine, wx, wy + 1.0, wz, 18, 0xF43F5E, 14);
      engine.onShake(0.45);
      return;
    }

    if (fid === "finisher_sword") {
      // 必殺劍斬：後端在前方 tx,ty 半徑 5.2 爆發 -> 寬幅青綠重斬精準涵蓋前方命中區
      const r = Math.max(5.2, rawR * 1.12);
      spawnSlashArc3D(engine, wx, wy + 1.05, wz, yaw, r, 0x4ADE80, true, 0.20, { coreColor: 0xE0F2FE, flip: 1 });
      spawnSlashArc3D(engine, wx, wy + 1.05, wz, yaw, r * 0.90, 0x38BDF8, true, -0.20, { coreColor: 0xBAE6FD, flip: -1 });
      emitSlashLineBurst(engine, wx, wy + 1.1, wz, yaw, r * 0.95, 0x38BDF8, 0xE0F2FE, 18);
      engine.onShake(0.36);
      return;
    }

    // 一般普攻 SLASH / WHIP：後端 _melee_hit 前緣可達 1.30 * r（鞭 1.34 * r），精準對齊實際命中範圍！
    const actualReach = rawR * (isWhip ? 1.34 : 1.30);
    const isHeavy = actualReach >= 5.2 || isWhip;
    spawnSlashArc3D(engine, wx, wy + 1.02, wz, yaw, actualReach, ec.main, isHeavy, 0, {
      coreColor: ec.core,
      isWhip,
    });
    if (isHeavy) engine.onShake(0.24);
  }

  // ---- THRUST / STAB 分派（精準對齊突刺實際長度與尖端命中點）----
  function handleThrust(engine, v, wx, wy, wz) {
    const ec = elementColors(v.element);
    const hasTarget = (v.tx !== undefined && v.ty !== undefined);
    const yaw = hasTarget ? Math.atan2(v.tx - v.x, v.ty - v.y) : 0;
    const rawDist = hasTarget ? Math.hypot(v.tx - v.x, v.ty - v.y) : (v.r || 3.2);
    const actualLen = Math.max(2.6, rawDist * 1.25);
    const isStab = (v.kind === "STAB");
    if (runRegisteredVfx(VfxRegistry.skills, v.finisher_id || "", engine, { v, wx, wy, wz, r: actualLen, dist: actualLen, yaw, kind: v.kind })) return;

    if (v.finisher_id === "assassin_art") {
      const tx = hasTarget ? v.tx : wx;
      const tz = hasTarget ? v.ty : wz;
      const isBackstab = (v.subtype === "backstab");
      spawnThrustCone3D(engine, wx, wy + 1.0, wz, yaw, Math.max(3.2, rawDist * 1.15), isBackstab ? 0xF43F5E : 0xA855F7, {
        coreColor: isBackstab ? 0xFFE4E6 : 0xE9D5FF,
        isStab: true,
      });
      emitVoxelRing(engine, tx, wy + 1.0, tz, 2.4, isBackstab ? 0xF43F5E : 0xA855F7, { altColor: 0x4C1D95, layer: "shard", count: 16, life: 0.34 });
      if (isBackstab) {
        emitSlashLineBurst(engine, tx, wy + 1.05, tz, yaw + 0.7, 2.8, 0xF43F5E, 0xFFE4E6, 14);
        emitSlashLineBurst(engine, tx, wy + 1.05, tz, yaw - 0.7, 2.8, 0xF43F5E, 0xFFE4E6, 14);
        engine.pStar.emit({ x: tx, y: wy + 1.15, z: tz, life: 0.26, pop: 0.02, s0: 1.65, s1: 2.2, color: 0xF43F5E });
        engine.onShake(0.42);
      }
      return;
    }

    spawnThrustCone3D(engine, wx, wy + 0.98, wz, yaw, actualLen, ec.main, {
      coreColor: ec.core,
      isStab,
    });
  }

  // ---- SLAM 分派 ----
  function handleSlam(engine, v, wx, wy, wz) {
    const ec = elementColors(v.element);
    const tx = v.tx !== undefined ? v.tx : wx;
    const tz = v.ty !== undefined ? v.ty : wz;
    const r = v.r || 4.0;
    const fid = v.finisher_id || "";
    if (runRegisteredVfx(VfxRegistry.skills, fid, engine, { v, wx: tx, wy, wz: tz, r, kind: v.kind })) return;

    if (fid === "true_final_fantasy_drop") {
      // 真・最終幻想墜擊（#1 最終衝擊 × #2 幻想墜擊，無屬性高空附魔重踢）：下墜金白超載氣柱 + 雙層切風氣壓波 + 震飛碎石
      emitVoxelColumn(engine, tx, wy + 0.2, tz, r * 0.34, 15, 0xFACC15, 0xFEF9C3, { count: 32, downward: true, layer: "rune", life: 0.46 });
      emitVoxelRing(engine, tx, wy + 0.30, tz, r * 1.05, 0xFACC15, { altColor: 0xFEF9C3, layer: "ribbon", count: 26, rise: 1.6, life: 0.48 });
      emitVoxelRing(engine, tx, wy + 0.65, tz, r * 0.85, 0xE0F2FE, { altColor: 0xFACC15, layer: "spark", count: 22, rise: 2.2, life: 0.42 });
      emitChips(engine, tx, wy + 0.35, tz, 22, 0x94A3B8, 13);
      engine.pStar.emit({ x: tx, y: wy + 0.9, z: tz, life: 0.24, pop: 0.02, s0: 1.35, s1: 1.8, color: 0xFACC15 });
      engine.onShake(0.70);
      return;
    }

    if (fid === "fantasy_drop") {
      // 幻想墜擊（高空無屬性重踢）：純粹下墜氣壓切風衝擊波 + 飛濺碎石
      emitVoxelRing(engine, tx, wy + 0.25, tz, r * 1.02, 0xE0F2FE, { altColor: 0xFFFFFF, layer: "ribbon", count: 22, rise: 1.4, life: 0.46 });
      emitVoxelRing(engine, tx, wy + 0.60, tz, r * 0.78, 0xBAE6FD, { layer: "spark", count: 16, rise: 2.0, life: 0.38 });
      emitChips(engine, tx, wy + 0.35, tz, 18, 0x94A3B8, 12);
      engine.onShake(0.50);
      return;
    }

    if (fid === "strangle_slam") {
      // 絞殺摔技：先向內收束暗紅晶刃 + 撞地碎石體素爆發
      emitVoxelRing(engine, tx, wy + 0.8, tz, r * 0.9, 0xEF4444, { implode: true, layer: "shard", count: 18, life: 0.28 });
      emitChips(engine, tx, wy + 0.35, tz, 18, 0x78716C, 12);
      emitSparks(engine, tx, wy + 0.6, tz, 16, 0xF97316, 13);
      emitPuffs(engine, tx, wy + 0.35, tz, 8, 0xCBD5E1, r * 0.45, 0.95, 1.8);
      engine.onShake(0.50);
      return;
    }

    if (fid === "creation_gauntlet") {
      // 創世拳套：黃金衝擊符文圈 + 上飄紫色催眠音符（pNote）+ 震飛碎石
      emitVoxelRing(engine, tx, wy + 0.35, tz, r * 0.95, 0xFACC15, { altColor: 0xFEF08A, layer: "rune", count: 18, rise: 1.6, life: 0.52 });
      emitVoxelRing(engine, tx, wy + 0.60, tz, r * 0.85, 0xC084FC, { altColor: 0xDDD6FE, layer: "note", count: 14, rise: 2.5, life: 0.66 });
      emitChips(engine, tx, wy + 0.3, tz, 14, 0xFDE047, 10);
      engine.onShake(0.45);
      return;
    }

    // 一般重砸（精準對齊後端 _aoe_hit 半徑 r）
    emitVoxelRing(engine, tx, wy + 0.25, tz, r, ec.main, { altColor: ec.core, layer: "spark", count: 20, life: 0.42 });
    emitChips(engine, tx, wy + 0.25, tz, 14, 0x94A3B8, 10);
    emitPuffs(engine, tx, wy + 0.3, tz, 10, 0xE2E8F0, r * 0.55, 1.15, 1.8);
    emitSparks(engine, tx, wy + 0.6, tz, 12, ec.core, 12);
    engine.pStar.emit({ x: tx, y: wy + 0.65, z: tz, life: 0.20, pop: 0.02, s0: 1.25, s1: 1.8, color: ec.core });
    engine.onShake(0.36);
  }

  Object.assign(Art, {
    spawnSlashArc3D,
    spawnThrustCone3D,
    emitSlashLineBurst,
    handleSlash,
    handleThrust,
    handleSlam,
  });
})(window);

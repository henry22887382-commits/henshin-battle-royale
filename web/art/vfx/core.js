// ============================================================================
// web/art/vfx/core.js — 實心體素飄浮顆粒核心系統與共用發射原語
// 嚴守「飄浮體素顆粒 / 實心體素方塊」統一畫風，不使用光滑球體或半圓穹頂
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    voxHash, VoxelMeshBuilder,
    lightningUnitGeo, lightningYellowMat, lightningWhiteMat,
    PROTECTED_GEOS, PROTECTED_MATS,
  } = Art;

  // ---- 6 種實心體素粒子原件幾何（帶 Vertex AO）----
  function buildBlobGeo(r, cols, seed, squash = 1.0, unit = 0.16, emissive = false) {
    const vb = new VoxelMeshBuilder(unit, 0.02);
    for (let x = -r; x <= r; x++) {
      for (let y = -r; y <= r; y++) {
        for (let z = -r; z <= r; z++) {
          const d = Math.hypot(x, y / squash, z);
          const v = voxHash(x, y, z, seed);
          if (d <= r * (0.58 + 0.48 * v)) {
            const c = cols[Math.floor(voxHash(x, y, z, seed + 7) * cols.length) % cols.length];
            vb.put(x, y, z, c, emissive);
          }
        }
      }
    }
    return vb.buildSingleGeometry(emissive);
  }

  function buildStarGeo(unit = 0.10) {
    const vb = new VoxelMeshBuilder(unit, 0.0);
    vb.fillBox(-5, 0, 0, 5, 0, 0, "!#FFFFFF");
    vb.fillBox(0, -5, 0, 0, 5, 0, "!#FFFFFF");
    vb.fillBox(0, 0, -5, 0, 0, 5, "!#FFFFFF");
    vb.fillBox(-1, -1, -1, 1, 1, 1, "!#FFF3A8");
    return vb.buildSingleGeometry(true);
  }

  function buildPixelRingGeo(unit = 0.22) {
    const vb = new VoxelMeshBuilder(unit, 0.02);
    for (let x = -9; x <= 9; x++) {
      for (let z = -9; z <= 9; z++) {
        const d = Math.hypot(x, z);
        if (d >= 7.2 && d <= 9.2 && voxHash(x, 0, z, 5) > 0.12) {
          vb.put(x, 0, z, voxHash(x, 1, z, 6) > 0.45 ? 0xFFFFFF : 0xE2E8F0, true);
        }
      }
    }
    return vb.buildSingleGeometry(true);
  }

  function buildSparkBarGeo() {
    return new THREE.BoxGeometry(0.14, 0.14, 0.72);
  }

  function buildChipGeo() {
    const vb = new VoxelMeshBuilder(0.10, 0.03);
    vb.fillBox(-1, 0, 0, 1, 0, 0, 0xFFFFFF);
    vb.fillBox(0, 1, 0, 1, 1, 0, 0xE2E8F0);
    return vb.buildSingleGeometry(false);
  }

  // ---- 7 種依類別獨立設計的體素顆粒原件（徹底告別單一爆米花球）----
  // 1. 銳利菱形晶刃片（冰碎／斬擊／背刺／破防）
  function buildShardGeo() {
    const vb = new VoxelMeshBuilder(0.09, 0.01);
    vb.fillBox(0, -3, 0, 0, 3, 0, 0xFFFFFF);
    vb.fillBox(-1, -1, 0, 1, 1, 0, 0xFFFFFF);
    vb.put(0, 0, -1, 0xE2E8F0);
    vb.put(0, 0, 1, 0xE2E8F0);
    return vb.buildSingleGeometry(false);
  }

  // 2. 立體跳動餘燼方塊／小火舌（火焰／熔岩／砲口）
  function buildEmberGeo() {
    const vb = new VoxelMeshBuilder(0.11, 0.01);
    vb.fillBox(-1, -1, -1, 1, 1, 1, 0xFFFFFF);
    vb.fillBox(0, 2, 0, 0, 3, 0, 0xFEF08A);
    return vb.buildSingleGeometry(false);
  }

  // 3. 六角十字體素冰晶雪花（冰霜／永凍／結冰）
  function buildCrystalGeo() {
    const vb = new VoxelMeshBuilder(0.08, 0.01);
    vb.fillBox(-3, 0, 0, 3, 0, 0, 0xFFFFFF);
    vb.fillBox(0, -3, 0, 0, 3, 0, 0xFFFFFF);
    vb.fillBox(0, 0, -3, 0, 0, 3, 0xFFFFFF);
    vb.put(-2, 2, 0, 0xE0F2FE); vb.put(2, -2, 0, 0xE0F2FE);
    vb.put(2, 2, 0, 0xE0F2FE); vb.put(-2, -2, 0, 0xE0F2FE);
    return vb.buildSingleGeometry(false);
  }

  // 4. 空心體素毒泡／水滴方環（毒霧氣泡／水流飛濺）
  function buildDropGeo() {
    const vb = new VoxelMeshBuilder(0.09, 0.01);
    for (let x = -2; x <= 2; x++) {
      for (let y = -2; y <= 2; y++) {
        const edge = (Math.abs(x) === 2 || Math.abs(y) === 2);
        const corner = (Math.abs(x) === 2 && Math.abs(y) === 2);
        if (edge && !corner) vb.put(x, y, 0, 0xFFFFFF);
      }
    }
    vb.put(-1, 1, 1, 0xFFFFFF); // 泡泡高光點
    return vb.buildSingleGeometry(false);
  }

  // 5. 高速切風薄片條（風刃／衝刺／水浪／速度螺旋，配 alignVel）
  function buildRibbonGeo() {
    return new THREE.BoxGeometry(0.42, 0.06, 1.05);
  }

  // 6. 體素八分音符 ♪（安魂搖籃曲／催眠睡眠專用）
  function buildNoteGeo() {
    const vb = new VoxelMeshBuilder(0.09, 0.01);
    vb.fillBox(-2, -3, 0, 0, -1, 0, 0xFFFFFF); // 音符頭
    vb.fillBox(0, -2, 0, 0, 4, 0, 0xFFFFFF);   // 符幹
    vb.fillBox(1, 2, 0, 2, 4, 0, 0xFFFFFF);    // 符尾
    vb.put(3, 1, 0, 0xFFFFFF);
    return vb.buildSingleGeometry(false);
  }

  // 7. 空心體素符文方框（時停／聖裁／覺醒／反射斗篷／領域規則專用）
  function buildRuneBitGeo() {
    const vb = new VoxelMeshBuilder(0.09, 0.01);
    vb.fillBox(-2, 2, 0, 2, 2, 0, 0xFFFFFF);
    vb.fillBox(-2, -2, 0, 2, -2, 0, 0xFFFFFF);
    vb.fillBox(-2, -1, 0, -2, 1, 0, 0xFFFFFF);
    vb.fillBox(2, -1, 0, 2, 1, 0, 0xFFFFFF);
    return vb.buildSingleGeometry(false);
  }

  function buildSolidCrescentGeo(innerR, outerR, arcAngle, thickness = 0.12, segs = 16) {
    const geo = new THREE.BufferGeometry();
    const pos = [];
    const idx = [];
    for (let i = 0; i <= segs; i++) {
      const u = i / segs;
      const a = (u - 0.5) * arcAngle;
      const taper = Math.sin(u * Math.PI);
      const rIn = outerR - (outerR - innerR) * (0.25 + 0.75 * taper);
      const ca = Math.cos(a), sa = Math.sin(a);
      pos.push(ca * rIn, 0, sa * rIn);
      pos.push(ca * outerR, thickness * taper, sa * outerR);
      if (i < segs) {
        const k = i * 2;
        idx.push(k, k + 1, k + 2, k + 1, k + 3, k + 2);
      }
    }
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    return geo;
  }

  // ---- 實心體素粒子池類別（零 GC InstancedMesh + Pop-and-Shrink）----
  class VoxelParticleLayer {
    constructor(scene, geo, mat, maxCount, opts = {}) {
      this.max = maxCount;
      this.flat = !!opts.flat;
      this.alignVel = !!opts.alignVel;
      this.mesh = new THREE.InstancedMesh(geo, mat, maxCount);
      this.mesh.frustumCulled = false;
      this.mesh.castShadow = !!opts.castShadow;
      this.mesh.receiveShadow = false;
      this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      this.mesh.visible = false;
      scene.add(this.mesh);

      this.pool = [];
      this.dummy = new THREE.Object3D();
      this._target = new THREE.Vector3();
      this._col = new THREE.Color();
      for (let i = 0; i < maxCount; i++) {
        this.pool.push({
          alive: false, age: 0, life: 1, pop: 0.05,
          x: 0, y: -999, z: 0, vx: 0, vy: 0, vz: 0,
          g: 0, drag: 0, rise: 0, s0: 1, s1: 1, floor: null,
          rx: 0, ry: 0, rz: 0, sx: 0, sy: 0, sz: 0,
          color: new THREE.Color(0xffffff),
        });
        this.dummy.position.set(0, -999, 0);
        this.dummy.scale.setScalar(0.0001);
        this.dummy.updateMatrix();
        this.mesh.setMatrixAt(i, this.dummy.matrix);
        this.mesh.setColorAt(i, this._col);
      }
      this.mesh.instanceMatrix.needsUpdate = true;
      if (this.mesh.instanceColor) this.mesh.instanceColor.needsUpdate = true;
      this.cursor = 0;
      this.aliveCount = 0;
    }

    emit(p) {
      const slotIdx = this.cursor;
      const slot = this.pool[slotIdx];
      this.cursor = (this.cursor + 1) % this.max;
      if (!slot.alive) this.aliveCount++;
      this.mesh.visible = true;
      slot.alive = true;
      slot.age = 0;
      slot.life = Math.max(0.05, p.life ?? 0.4);
      slot.pop = Math.max(0.015, p.pop ?? 0.05);
      slot.x = p.x; slot.y = p.y; slot.z = p.z;
      slot.vx = p.vx ?? 0; slot.vy = p.vy ?? 0; slot.vz = p.vz ?? 0;
      slot.g = p.g ?? 0; slot.drag = p.drag ?? 0; slot.rise = p.rise ?? 0;
      slot.s0 = p.s0 ?? 1.0; slot.s1 = p.s1 ?? slot.s0;
      slot.floor = p.floor ?? null;
      slot.rx = p.rx ?? Math.random() * 6.28;
      slot.ry = p.ry ?? Math.random() * 6.28;
      slot.rz = p.rz ?? Math.random() * 6.28;
      slot.sx = p.sx ?? 0; slot.sy = p.sy ?? 0; slot.sz = p.sz ?? 0;
      slot.color.setHex(p.color ?? 0xffffff);
      this.mesh.setColorAt(slotIdx, slot.color);
      this.colorDirty = true;
    }

    reset() {
      for (let i = 0; i < this.max; i++) {
        this.pool[i].alive = false;
        this.dummy.position.set(0, -999, 0);
        this.dummy.scale.setScalar(0.0001);
        this.dummy.updateMatrix();
        this.mesh.setMatrixAt(i, this.dummy.matrix);
      }
      this.aliveCount = 0;
      this.mesh.visible = false;
      this.mesh.instanceMatrix.needsUpdate = true;
    }

    update(dt) {
      if (this.aliveCount <= 0) return;
      let dirty = false;
      for (let i = 0; i < this.max; i++) {
        const p = this.pool[i];
        if (!p.alive) continue;
        dirty = true;
        p.age += dt;
        if (p.age >= p.life) {
          p.alive = false;
          this.aliveCount = Math.max(0, this.aliveCount - 1);
          this.dummy.position.set(0, -999, 0);
          this.dummy.scale.setScalar(0.0001);
          this.dummy.updateMatrix();
          this.mesh.setMatrixAt(i, this.dummy.matrix);
          continue;
        }
        const damp = p.drag > 0 ? Math.exp(-p.drag * dt) : 1.0;
        p.vx *= damp; p.vz *= damp;
        p.vy = p.vy * damp - p.g * dt;
        p.x += p.vx * dt;
        p.y += (p.vy + p.rise) * dt;
        p.z += p.vz * dt;
        if (p.floor !== null && p.y < p.floor) {
          p.y = p.floor;
          p.vy = Math.abs(p.vy) * 0.35;
          p.vx *= 0.65; p.vz *= 0.65;
        }
        const u = p.age / p.life;
        const popIn = Math.min(1.18, 0.25 + 0.93 * (p.age / p.pop));
        const shrinkOut = 1.0 - u * u * u;
        const s = Math.max(0.01, (p.s0 + (p.s1 - p.s0) * u) * Math.min(1.15, popIn) * shrinkOut);

        this.dummy.position.set(p.x, p.y, p.z);
        if (this.alignVel) {
          const spd = Math.hypot(p.vx, p.vy, p.vz);
          if (spd > 0.05) {
            this._target.set(p.x + p.vx, p.y + p.vy, p.z + p.vz);
            this.dummy.lookAt(this._target);
          }
          this.dummy.scale.set(s, s, s * (0.9 + Math.min(2.6, spd * 0.14)));
        } else if (this.flat) {
          this.dummy.rotation.set(0, p.ry + p.sy * p.age, 0);
          this.dummy.scale.set(s, 1.0, s);
        } else {
          this.dummy.rotation.set(p.rx + p.sx * p.age, p.ry + p.sy * p.age, p.rz + p.sz * p.age);
          this.dummy.scale.setScalar(s);
        }
        this.dummy.updateMatrix();
        this.mesh.setMatrixAt(i, this.dummy.matrix);
      }
      if (dirty) this.mesh.instanceMatrix.needsUpdate = true;
      if (this.colorDirty && this.mesh.instanceColor) {
        this.mesh.instanceColor.needsUpdate = true;
        this.colorDirty = false;
      }
      if (this.aliveCount <= 0) this.mesh.visible = false;
    }
  }

  // ---- activeFx 統一生命週期管理 ----
  const MAX_ACTIVE_FX = 96;
  function disposeFxItem(engine, fx) {
    if (!fx) return;
    if (fx.mesh) engine.scene.remove(fx.mesh);
    if (fx.mats) fx.mats.forEach((m) => { if (m && !PROTECTED_MATS.has(m)) m.dispose(); });
    if (fx.geos) fx.geos.forEach((g) => { if (g && !PROTECTED_GEOS.has(g)) g.dispose(); });
  }

  function addActiveFx(engine, fx) {
    if (fx.mesh) engine.scene.add(fx.mesh);
    engine.activeFx.push(fx);
    while (engine.activeFx.length > MAX_ACTIVE_FX) {
      disposeFxItem(engine, engine.activeFx.shift());
    }
  }

  function clearActiveFx(engine) {
    for (const fx of engine.activeFx) disposeFxItem(engine, fx);
    engine.activeFx.length = 0;
  }

  // ---- 基礎體素飄浮顆粒原語（全面取代光滑圓環與半圓球）----
  function emitSparks(engine, wx, wy, wz, count, hexColor, speed = 10) {
    for (let i = 0; i < count; i++) {
      const a = Math.random() * Math.PI * 2;
      const spd = speed * (0.45 + Math.random() * 0.85);
      engine.pSpark.emit({
        x: wx, y: wy, z: wz,
        vx: Math.cos(a) * spd, vy: 2.0 + Math.random() * 5.0, vz: Math.sin(a) * spd,
        g: 18, drag: 3.5, life: 0.22 + Math.random() * 0.22, pop: 0.03,
        s0: 0.9, s1: 0.4, color: hexColor, floor: 0.08,
      });
    }
  }

  function emitPuffs(engine, wx, wy, wz, count, hexColor, spread = 1.2, size = 1.0, rise = 2.0) {
    for (let i = 0; i < count; i++) {
      const a = Math.random() * Math.PI * 2;
      const rr = Math.random() * spread;
      engine.pPuff.emit({
        x: wx + Math.cos(a) * rr, y: wy + Math.random() * 0.4, z: wz + Math.sin(a) * rr,
        vx: Math.cos(a) * spread * 1.4, vy: 0.5 + Math.random() * 1.6, vz: Math.sin(a) * spread * 1.4,
        drag: 3.2, rise, life: 0.35 + Math.random() * 0.28, pop: 0.05,
        s0: size * 0.75, s1: size * 1.35, color: hexColor, sx: 1.5, sy: 2.0,
      });
    }
  }

  function emitChips(engine, wx, wy, wz, count, hexColor, speed = 7) {
    for (let i = 0; i < count; i++) {
      const a = Math.random() * Math.PI * 2;
      const spd = speed * (0.4 + Math.random() * 0.9);
      engine.pChip.emit({
        x: wx, y: wy + 0.3, z: wz,
        vx: Math.cos(a) * spd, vy: 3.5 + Math.random() * 5.0, vz: Math.sin(a) * spd,
        g: 22, drag: 1.2, life: 0.45 + Math.random() * 0.35, pop: 0.04,
        s0: 1.1, s1: 0.6, color: hexColor, floor: 0.06,
        sx: (Math.random() - 0.5) * 14, sy: (Math.random() - 0.5) * 14, sz: (Math.random() - 0.5) * 14,
      });
    }
  }

  // 依類別名稱解析對應體素粒子層（預設為符文方框而非爆米花！）
  function resolveLayer(engine, name, fallback = "rune") {
    const key = name || fallback;
    if (key === "spark") return engine.pSpark;
    if (key === "shard") return engine.pShard;
    if (key === "ember") return engine.pEmber;
    if (key === "crystal") return engine.pCrystal;
    if (key === "drop") return engine.pDrop;
    if (key === "ribbon") return engine.pRibbon;
    if (key === "note") return engine.pNote;
    if (key === "rune") return engine.pRuneBit;
    if (key === "star") return engine.pStar;
    if (key === "chip") return engine.pChip;
    if (key === "fire") return engine.pFire;
    if (key === "smoke") return engine.pSmoke;
    if (key === "puff") return engine.pPuff;
    return engine.pRuneBit || engine.pSpark;
  }

  // 飄浮體素顆粒環（向外擴散 / 向內收束 / 上升漂浮，依類別選擇專屬形狀，預設非爆米花）
  function emitVoxelRing(engine, wx, wy, wz, radius, colorHex, opts = {}) {
    const count = opts.count ?? Math.max(12, Math.min(30, Math.round(radius * 3.8)));
    const implode = !!opts.implode;
    const rise = opts.rise ?? 0.9;
    const life = opts.life ?? 0.46;
    const speed = opts.speed ?? (radius * 2.2);
    const size = opts.size ?? 0.85;
    const altCol = opts.altColor ?? colorHex;
    const layer = resolveLayer(engine, opts.layer, "rune");

    for (let i = 0; i < count; i++) {
      const a = (i / count) * Math.PI * 2 + (Math.random() - 0.5) * 0.16;
      const startR = implode ? radius * (0.85 + Math.random() * 0.25) : radius * (0.16 + Math.random() * 0.16);
      const dir = implode ? -1 : 1;
      const spd = speed * (0.75 + Math.random() * 0.45);
      layer.emit({
        x: wx + Math.cos(a) * startR,
        y: wy + (Math.random() - 0.5) * 0.25,
        z: wz + Math.sin(a) * startR,
        vx: Math.cos(a) * spd * dir,
        vy: 0.35 + Math.random() * 0.9,
        vz: Math.sin(a) * spd * dir,
        drag: opts.drag ?? 3.6,
        rise,
        life: life * (0.82 + Math.random() * 0.36),
        pop: 0.035,
        s0: size,
        s1: size * (opts.grow ? 1.25 : 0.35),
        color: i % 3 === 0 ? altCol : colorHex,
        sx: (Math.random() - 0.5) * 6,
        sy: (Math.random() - 0.5) * 6,
      });
    }
  }

  // 飄浮體素螺旋粒子柱（真實獨立飄浮顆粒沿雙/三股螺旋旋升）
  function emitVoxelHelix(engine, wx, wy, wz, radius, height, color1, color2, opts = {}) {
    const strands = opts.strands ?? 2;
    const steps = opts.steps ?? 16;
    const life = opts.life ?? 0.58;
    const spinDir = opts.ccw ? -1 : 1;
    const size = opts.size ?? 0.78;

    for (let s = 0; s < strands; s++) {
      const phase = (s / strands) * Math.PI * 2;
      for (let i = 0; i < steps; i++) {
        const t = i / Math.max(1, steps - 1);
        const ang = phase + spinDir * t * Math.PI * 3.5;
        const rr = radius * (0.35 + 0.65 * t);
        const tangentX = -Math.sin(ang) * spinDir;
        const tangentZ = Math.cos(ang) * spinDir;
        const mainLayer = resolveLayer(engine, opts.layer, opts.fire ? "ember" : "ribbon");
        const layer = (i % 3 === 0) ? engine.pSpark : mainLayer;
        layer.emit({
          x: wx + Math.cos(ang) * rr,
          y: wy + t * height * 0.68,
          z: wz + Math.sin(ang) * rr,
          vx: tangentX * (3.2 + rr * 0.9) + Math.cos(ang) * 0.8,
          vy: (height * 0.85) + Math.random() * 1.2,
          vz: tangentZ * (3.2 + rr * 0.9) + Math.sin(ang) * 0.8,
          drag: 2.2,
          rise: 1.5,
          life: life * (0.65 + 0.55 * t),
          pop: 0.04,
          s0: size * (0.75 + Math.sin(t * Math.PI) * 0.55),
          s1: size * 0.3,
          color: s % 2 === 0 ? color1 : color2,
          sx: 4.5, sy: 6.0,
        });
      }
    }
  }

  // 飄浮體素光柱（密集上衝／下墜的發光體素方塊流，取代光滑圓柱）
  function emitVoxelColumn(engine, wx, wy, wz, radius, height, colorMain, colorCore = 0xFFFFFF, opts = {}) {
    const count = opts.count ?? 36;
    const downward = !!opts.downward;
    const life = opts.life ?? 0.52;
    for (let i = 0; i < count; i++) {
      const t = i / count;
      const a = Math.random() * Math.PI * 2;
      const rr = Math.random() * radius;
      const isCore = rr < radius * 0.42;
      const outerLayer = resolveLayer(engine, opts.layer, "rune");
      const layer = isCore ? engine.pSpark : outerLayer;
      layer.emit({
        x: wx + Math.cos(a) * rr,
        y: wy + t * height,
        z: wz + Math.sin(a) * rr,
        vx: Math.cos(a) * (isCore ? 0.6 : 1.6),
        vy: downward ? -(9.0 + Math.random() * 8.0) : (5.5 + Math.random() * 6.5),
        vz: Math.sin(a) * (isCore ? 0.6 : 1.6),
        drag: 1.8,
        rise: downward ? -2.0 : 2.5,
        life: life * (0.7 + Math.random() * 0.5),
        pop: 0.03,
        s0: isCore ? 1.05 : 0.88,
        s1: 0.25,
        color: isCore ? colorCore : colorMain,
        sx: 3.0, sy: 5.0,
      });
    }
  }

  // 像素折線閃電（純方塊段組成，風格 100% 統一）
  function spawnLightning3D(engine, x1, y1, z1, x2, y2, z2, colorHex = 0xFACC15, thickness = 0.18, segs = 7) {
    const grp = new THREE.Group();
    const useSharedYellow = (colorHex === 0xFACC15);
    const mat = useSharedYellow ? lightningYellowMat : new THREE.MeshBasicMaterial({ color: colorHex });
    const coreMat = lightningWhiteMat;
    const pts = [];
    for (let i = 0; i <= segs; i++) {
      const t = i / segs;
      const jit = (i === 0 || i === segs) ? 0 : 0.72;
      pts.push(new THREE.Vector3(
        x1 + (x2 - x1) * t + (Math.random() - 0.5) * jit,
        y1 + (y2 - y1) * t + (Math.random() - 0.5) * jit * 0.5,
        z1 + (z2 - z1) * t + (Math.random() - 0.5) * jit
      ));
    }
    for (let i = 0; i < segs; i++) {
      const a = pts[i], b = pts[i + 1];
      const len = a.distanceTo(b);
      if (len < 0.05) continue;
      const seg = new THREE.Mesh(lightningUnitGeo, mat);
      const mid = a.clone().add(b).multiplyScalar(0.5);
      seg.position.copy(mid);
      seg.lookAt(b);
      seg.scale.set(thickness, thickness, len);
      const core = new THREE.Mesh(lightningUnitGeo, coreMat);
      core.position.copy(mid);
      core.lookAt(b);
      core.scale.set(thickness * 0.45, thickness * 0.45, len);
      grp.add(seg, core);
    }
    addActiveFx(engine, {
      mesh: grp, age: 0, life: 0.22,
      mats: useSharedYellow ? [] : [mat], geos: [],
      update(dt, u) {
        const s = Math.max(0.02, 1.0 - u * u);
        grp.scale.set(1, s, 1);
      },
    });
  }

  // ---- 統一更新所有粒子池與 activeFx、dyingRigs ----
  function updateVfx(engine, dt) {
    engine.pFlash.update(dt);
    engine.pFire.update(dt);
    engine.pSmoke.update(dt);
    engine.pPuff.update(dt);
    engine.pSpark.update(dt);
    engine.pChip.update(dt);
    engine.pStar.update(dt);
    engine.pRing.update(dt);
    if (engine.pShard) engine.pShard.update(dt);
    if (engine.pEmber) engine.pEmber.update(dt);
    if (engine.pCrystal) engine.pCrystal.update(dt);
    if (engine.pDrop) engine.pDrop.update(dt);
    if (engine.pRibbon) engine.pRibbon.update(dt);
    if (engine.pNote) engine.pNote.update(dt);
    if (engine.pRuneBit) engine.pRuneBit.update(dt);

    for (let i = engine.activeFx.length - 1; i >= 0; i--) {
      const fx = engine.activeFx[i];
      fx.age += dt;
      if (fx.age >= fx.life) {
        disposeFxItem(engine, fx);
        engine.activeFx.splice(i, 1);
      } else {
        fx.update(dt, fx.age / fx.life);
      }
    }

    for (let i = engine.dyingRigs.length - 1; i >= 0; i--) {
      const d = engine.dyingRigs[i];
      d.age += dt;
      const u = Math.min(1, d.age / d.life);
      if (d.rig) {
        const s = Math.max(0.01, 1.0 - u * u);
        d.rig.scale.set(s * (1 + u * 0.25), s * 0.65, s * (1 + u * 0.25));
        d.rig.rotation.y += dt * (d.spin || 7.0);
        d.rig.rotation.z = u * 1.15;
        d.rig.position.y = Math.max(0, d.rig.position.y - dt * 1.8 * u);
      }
      if (d.age >= d.life) {
        if (d.rig) {
          engine.dynamicGroup.remove(d.rig);
          Art.disposeRig(d.rig);
        }
        engine.dyingRigs.splice(i, 1);
      }
    }
  }

  // ---- 統一模組化特效註冊表與宣告式 Preset 播放器（新增招式／平行變體單點註冊標準）----
  const VfxRegistry = {
    skills: Object.create(null),
    reactions: Object.create(null),
    elements: Object.create(null),
    transforms: Object.create(null),
  };

  function playVfxPreset(engine, spec, ctx) {
    const { wx, wy, wz, r = 4.0, yaw = 0 } = ctx;
    if (spec.slash) {
      for (const s of spec.slash) {
        if (Art.spawnSlashArc3D) {
          Art.spawnSlashArc3D(
            engine, wx, wy + (s.yOff ?? 1.05), wz,
            yaw + (s.yawOff ?? 0), r * (s.rMul ?? 1.0),
            s.color ?? 0xFFFFFF, !!s.heavy, s.tilt ?? 0
          );
        }
      }
    }
    if (spec.thrust && Art.spawnThrustCone3D) {
      for (const t of spec.thrust) {
        Art.spawnThrustCone3D(engine, wx, wy + (t.yOff ?? 1.0), wz, yaw + (t.yawOff ?? 0), (ctx.dist || r) * (t.lenMul ?? 1.0), t.color ?? 0xFFFFFF);
      }
    }
    if (spec.lineBurst && Art.emitSlashLineBurst) {
      for (const l of spec.lineBurst) {
        Art.emitSlashLineBurst(engine, wx, wy + (l.yOff ?? 1.1), wz, yaw + (l.yawOff ?? 0), r * (l.rMul ?? 1.0), l.color ?? 0xFFFFFF, l.core ?? 0xFFFFFF, l.count ?? 18);
      }
    }
    if (spec.column) {
      for (const c of spec.column) {
        emitVoxelColumn(engine, wx, wy + (c.yOff ?? 0.1), wz, c.radius ?? (r * (c.rMul ?? 0.4)), c.height ?? 14, c.color ?? 0xFACC15, c.core ?? 0xFDE047, c);
      }
    }
    if (spec.helix) {
      for (const h of spec.helix) {
        emitVoxelHelix(engine, wx, wy + (h.yOff ?? 0.1), wz, h.radius ?? (r * (h.rMul ?? 0.72)), h.height ?? 4.5, h.color1 ?? 0xFACC15, h.color2 ?? 0xFFFFFF, h);
      }
    }
    if (spec.rings) {
      for (const rg of spec.rings) {
        emitVoxelRing(engine, wx, wy + (rg.yOff ?? 0.35), wz, rg.radius ?? (r * (rg.rMul ?? 1.0)), rg.color ?? 0xFFFFFF, rg);
      }
    }
    if (spec.sparks) {
      for (const sk of spec.sparks) {
        emitSparks(engine, wx, wy + (sk.yOff ?? 1.0), wz, sk.count ?? 12, sk.color ?? 0xFACC15, sk.speed ?? 12);
      }
    }
    if (spec.puffs) {
      for (const pf of spec.puffs) {
        emitPuffs(engine, wx, wy + (pf.yOff ?? 0.4), wz, pf.count ?? 10, pf.color ?? 0xE2E8F0, r * (pf.spreadMul ?? 0.55), pf.size ?? 1.0, pf.rise ?? 2.0);
      }
    }
    if (spec.chips) {
      for (const ch of spec.chips) {
        emitChips(engine, wx, wy + (ch.yOff ?? 0.4), wz, ch.count ?? 14, ch.color ?? 0x94A3B8, ch.speed ?? 10);
      }
    }
    if (spec.lightning) {
      for (const lt of spec.lightning) {
        const cnt = lt.count ?? 4;
        for (let i = 0; i < cnt; i++) {
          const a = (i / cnt) * Math.PI * 2 + (lt.phase ?? 0);
          const rr = r * (lt.rMul ?? 0.8);
          const x1 = lt.sky ? (lt.fromCenter ? wx : wx + Math.cos(a) * rr) : wx;
          const z1 = lt.sky ? (lt.fromCenter ? wz : wz + Math.sin(a) * rr) : wz;
          const y1 = lt.sky ? (lt.height ?? 18) : (wy + (lt.yOff ?? 0.8));
          spawnLightning3D(engine, x1, y1, z1, wx + Math.cos(a) * rr, wy + 0.18, wz + Math.sin(a) * rr, (i % 2 === 0 ? lt.color : (lt.altColor ?? lt.color)) ?? 0xFACC15, lt.thickness ?? 0.18, lt.segs ?? 7);
        }
      }
    }
    if (spec.star) {
      engine.pStar.emit({
        x: wx, y: wy + (spec.star.yOff ?? 1.1), z: wz,
        life: spec.star.life ?? 0.26, pop: 0.025,
        s0: spec.star.s0 ?? 1.35, s1: spec.star.s1 ?? 1.8,
        color: spec.star.color ?? 0xFACC15,
      });
    }
    if (spec.elementBurst && Art.burstByElement) {
      Art.burstByElement(engine, spec.elementBurst.element, wx, wy, wz, r * (spec.elementBurst.rMul ?? 1.0), spec.elementBurst.intensity ?? 1.0);
    }
    if (spec.shake) engine.onShake(spec.shake);
  }

  function runRegisteredVfx(table, id, engine, ctx) {
    if (!id) return false;
    const entry = table[id];
    if (!entry) return false;
    if (typeof entry === "function") {
      entry(engine, ctx);
    } else {
      playVfxPreset(engine, entry, ctx);
    }
    return true;
  }

  function registerSkillVfx(id, handlerOrPreset) { VfxRegistry.skills[id] = handlerOrPreset; }
  function registerReactionVfx(id, handlerOrPreset) { VfxRegistry.reactions[id] = handlerOrPreset; }
  function registerElementVfx(id, handler) { VfxRegistry.elements[id] = handler; }
  function registerTransformVfx(subtype, handlerOrPreset) { VfxRegistry.transforms[subtype] = handlerOrPreset; }

  Object.assign(Art, {
    buildBlobGeo, buildStarGeo, buildPixelRingGeo,
    buildSparkBarGeo, buildChipGeo, buildSolidCrescentGeo,
    buildShardGeo, buildEmberGeo, buildCrystalGeo,
    buildDropGeo, buildRibbonGeo, buildNoteGeo, buildRuneBitGeo,
    VoxelParticleLayer, resolveLayer,
    addActiveFx, disposeFxItem, clearActiveFx,
    emitSparks, emitPuffs, emitChips,
    emitVoxelRing, emitVoxelHelix, emitVoxelColumn,
    spawnLightning3D,
    updateVfx,
    VfxRegistry, playVfxPreset, runRegisteredVfx,
    registerSkillVfx, registerReactionVfx, registerElementVfx, registerTransformVfx,
  });
})(window);

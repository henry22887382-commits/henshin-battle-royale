// ============================================================================
// web/art/vfx/projectiles_env.js — 預警體素陣／爆炸／衝刺／拋物線／命中爆星類別
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    elementColors,
    addActiveFx,
    emitSparks, emitPuffs, emitChips, emitVoxelRing, spawnLightning3D,
    burstFire,
  } = Art;

  // 純體素方塊虛線預警陣（取代光滑 CircleGeometry / RingGeometry，支援高台／屋頂高度 wy）
  function spawnWarningRune3D(engine, wx, wz, radius, colorHex, life = 0.65, wy = 0) {
    const grp = new THREE.Group();
    grp.position.set(wx, wy + 0.16, wz);
    const segCount = Math.max(12, Math.min(24, Math.round(radius * 3.0)));
    const dashGeo = new THREE.BoxGeometry(0.45, 0.12, 0.24);
    const dashMat = new THREE.MeshBasicMaterial({ color: colorHex });
    const innerGeo = new THREE.BoxGeometry(0.32, 0.14, 0.32);
    const innerMat = new THREE.MeshBasicMaterial({ color: 0xFFFFFF });

    const outerGrp = new THREE.Group();
    for (let i = 0; i < segCount; i++) {
      const a = (i / segCount) * Math.PI * 2;
      const d = new THREE.Mesh(dashGeo, dashMat);
      d.position.set(Math.cos(a) * radius, 0, Math.sin(a) * radius);
      d.rotation.y = -a + Math.PI / 2;
      outerGrp.add(d);
    }
    const innerGrp = new THREE.Group();
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const c = new THREE.Mesh(innerGeo, innerMat);
      c.position.set(Math.cos(a) * radius * 0.55, 0.04, Math.sin(a) * radius * 0.55);
      c.rotation.y = a;
      innerGrp.add(c);
    }
    grp.add(outerGrp, innerGrp);

    addActiveFx(engine, {
      mesh: grp, age: 0, life,
      mats: [dashMat, innerMat], geos: [dashGeo, innerGeo],
      update(dt, u) {
        outerGrp.rotation.y += dt * 1.4;
        innerGrp.rotation.y -= dt * 3.6;
        const shrink = Math.max(0.18, 1.0 - u * 0.82);
        innerGrp.scale.setScalar(shrink);
        const pulse = 0.75 + 0.3 * Math.sin(u * Math.PI * 10);
        outerGrp.scale.set(1, pulse, 1);
      },
    });
  }

  function handleWarningRing(engine, v, wx, wy, wz, colHex) {
    const r = Math.max(1.5, v.r || 4.0);
    const life = Math.max(0.35, (v.max_ttl || 10) * 0.055);
    spawnWarningRune3D(engine, wx, wz, r, colHex, life, wy);
    if (v.finisher_id === "divine_judgment") {
      // 聖裁鎖定：高空凝聚下墜金色預告星粒
      emitVoxelRing(engine, wx, wy + 9.0, wz, r * 0.55, 0xFACC15, { altColor: 0xFFFFFF, implode: true, layer: "star", count: 14, rise: -2.0, life });
    }
  }

  function handleHitSpark(engine, v, wx, wy, wz) {
    const ec = elementColors(v.element);
    const isBig = (v.dmg || 0) >= 22 || v.tag === "CRIT" || v.tag === "WAKE";
    engine.pStar.emit({
      x: wx, y: wy + 1.1, z: wz, life: isBig ? 0.26 : 0.18, pop: 0.02,
      s0: isBig ? 1.55 : 1.0, s1: isBig ? 2.0 : 1.3,
      color: v.blocked ? 0x38BDF8 : (isBig ? 0xFACC15 : ec.main),
    });
    emitSparks(engine, wx, wy + 1.1, wz, isBig ? 12 : 6, v.blocked ? 0x38BDF8 : ec.main, isBig ? 12 : 8);

    if (v.dmg && v.dmg > 0) {
      const dmgVal = Math.round(v.dmg);
      const nowMs = performance.now();
      let stackIdx = 0;
      for (let j = engine.floatingTexts.length - 1; j >= 0; j--) {
        const ft = engine.floatingTexts[j];
        if (ft.isDmg && (nowMs - ft.born) < 380 && Math.abs(ft.wx - wx) < 1.8 && Math.abs(ft.wz - wz) < 1.8) {
          stackIdx++;
        }
      }
      const sideSign = (stackIdx % 2 === 0 ? 1 : -1) * (stackIdx === 0 ? (Math.random() < 0.5 ? -1 : 1) : 1);
      const tier = isBig ? 3 : (dmgVal >= 14 ? 2 : (v.blocked ? 0 : 1));
      const txtCol = v.blocked ? "#7dd3fc"
        : (v.tag === "CRIT" || v.tag === "WAKE" ? "#fde047"
        : (v.element && v.element !== "NONE" ? ec.css
        : (dmgVal >= 22 ? "#fde047" : "#ffffff")));
      engine.floatingTexts.push({
        text: `${dmgVal}`,
        wx: wx + sideSign * (0.20 + Math.min(3, stackIdx) * 0.22),
        wy: wy + 2.05 + Math.min(4, stackIdx) * 0.34,
        wz: wz + (Math.random() - 0.5) * 0.25,
        vx: sideSign * (0.45 + Math.random() * 0.45),
        vy: isBig ? 2.15 : 1.75,
        color: txtCol,
        isDmg: true,
        isBig,
        tier,
        isBlocked: !!v.blocked,
        born: nowMs,
        life: isBig ? 0.85 : 0.65,
      });
    }
  }

  function handleDashTrail(engine, v, wx, wy, wz, colHex) {
    const tx = v.tx !== undefined ? v.tx : wx, tz = v.ty !== undefined ? v.ty : wz;
    const twy = v.telev != null ? v.telev : wy;
    const dx = tx - wx, dz = tz - wz, dy = twy - wy;
    const dist = Math.hypot(dx, dz);
    const steps = Math.max(5, Math.min(14, Math.round(dist * 1.5)));
    const nx = dist > 0.01 ? dx / dist : 0;
    const nz = dist > 0.01 ? dz / dist : 1;
    // 切風薄片殘影（pRibbon）沿衝刺路徑高速拉絲，不再使用爆米花球
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      engine.pRibbon.emit({
        x: wx + dx * t, y: wy + dy * t + 0.78 + (Math.random() - 0.5) * 0.25, z: wz + dz * t,
        vx: -nx * 3.5, vy: 0.4, vz: -nz * 3.5, drag: 3.0, rise: 0.5,
        life: 0.26 + t * 0.1, pop: 0.025, s0: 0.95 - t * 0.25, s1: 0.2,
        color: colHex || 0x38BDF8,
      });
    }
  }

  function handleExplosion(engine, v, wx, wy, wz) {
    const r = v.r || 5.0;
    burstFire(engine, wx, wy, wz, r, 1.25);
    emitPuffs(engine, wx, wy + 1.2, wz, 10, 0x334155, r * 0.50, 1.25, 3.0);
    emitChips(engine, wx, wy + 0.5, wz, 16, 0x78716C, 12);
    engine.onShake(0.60);
  }

  function handleLobBomb(engine, v, wx, wy, wz) {
    const tx = v.tx !== undefined ? v.tx : wx;
    const tz = v.ty !== undefined ? v.ty : wz;
    const life = Math.max(0.35, (v.max_ttl || 10) * 0.05);
    // 純方塊體素毒瓶（無光滑圓環）
    const bodyGeo = new THREE.BoxGeometry(0.46, 0.52, 0.46);
    const bodyMat = new THREE.MeshBasicMaterial({ color: 0xA855F7 });
    const capGeo = new THREE.BoxGeometry(0.24, 0.22, 0.24);
    capGeo.translate(0, 0.34, 0);
    const capMat = new THREE.MeshBasicMaterial({ color: 0x4ADE80 });
    const bombGrp = new THREE.Group();
    bombGrp.add(new THREE.Mesh(bodyGeo, bodyMat), new THREE.Mesh(capGeo, capMat));
    bombGrp.position.set(wx, wy + 1.0, wz);

    addActiveFx(engine, {
      mesh: bombGrp, age: 0, life, mats: [bodyMat, capMat], geos: [bodyGeo, capGeo],
      update(dt, u) {
        const px = wx + (tx - wx) * u;
        const pz = wz + (tz - wz) * u;
        const py = wy + 1.0 * (1 - u) + Math.sin(u * Math.PI) * 5.8;
        bombGrp.position.set(px, py, pz);
        bombGrp.rotation.x += dt * 11;
        bombGrp.rotation.y += dt * 8;
        if (Math.random() < 0.65) {
          engine.pDrop.emit({
            x: px, y: py, z: pz, vx: (Math.random() - 0.5) * 0.8, vy: 0.4, vz: (Math.random() - 0.5) * 0.8,
            drag: 2.5, rise: 0.8, life: 0.30, pop: 0.02, s0: 0.62, s1: 0.22,
            color: Math.random() < 0.5 ? 0xA855F7 : 0x4ADE80, sy: 4,
          });
        }
      },
    });
    spawnWarningRune3D(engine, tx, tz, v.r || 6.5, 0xA855F7, life, v.telev != null ? v.telev : wy);
  }

  function handleLightningArc(engine, v, wx, wy, wz, colHex) {
    const tx = v.tx !== undefined ? v.tx : wx;
    const tz = v.ty !== undefined ? v.ty : wz;
    const twy = v.telev != null ? v.telev : wy;
    spawnLightning3D(engine, wx, wy + 1.0, wz, tx, twy + 1.0, tz, colHex, 0.22, 8);
    emitSparks(engine, tx, twy + 1.0, tz, 10, 0xFDE047, 11);
  }

  Object.assign(Art, {
    spawnWarningRune3D,
    handleWarningRing,
    handleHitSpark,
    handleDashTrail,
    handleExplosion,
    handleLobBomb,
    handleLightningArc,
  });
})(window);

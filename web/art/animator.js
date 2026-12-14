// ============================================================================
// web/art/animator.js — 角色、怪物與場景物件的 60fps 平滑插值與骨骼動作驅動
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;

  const GLIDE_POSE_HANDLERS = Object.assign(Object.create(null), {
    SURF(engine, f, ud, anim, dt) {
      const t = engine.animClock;
      ud.bodyTilt.position.y = 0.16 + Math.sin(t * 14.0) * 0.06;
      ud.bodyTilt.rotation.y = 0.58;
      ud.bodyTilt.rotation.x = 0.14 + anim.knockTiltX;
      ud.bodyTilt.rotation.z += Math.sin(t * 10.0) * 0.10;
      ud.leftLegPivot.rotation.x = 0.44;
      ud.rightLegPivot.rotation.x = -0.38;
      if (f.attack_anim_ticks <= 0) {
        ud.leftArmPivot.rotation.set(-0.22, 0, 1.15);
        ud.rightArmPivot.rotation.set(-0.22, 0, -1.15);
      }
      if (Math.random() < Math.min(0.95, dt * 36)) {
        const wy = anim.visualElev + 0.14;
        engine.pDrop.emit({
          x: anim.visualX + (Math.random() - 0.5) * 0.9, y: wy, z: anim.visualY + (Math.random() - 0.5) * 0.9,
          vx: -(f.vx || 0) * 5.0 + (Math.random() - 0.5) * 2.2, vy: 2.2 + Math.random() * 1.6, vz: -(f.vy || 0) * 5.0 + (Math.random() - 0.5) * 2.2,
          grav: 9.5, life: 0.28, s0: 0.9, s1: 0.2, color: 0x38BDF8, pop: 0.03,
        });
        engine.pRibbon.emit({
          x: anim.visualX, y: wy + 0.05, z: anim.visualY,
          vx: -(f.vx || 0) * 3.0, vy: 0.3, vz: -(f.vy || 0) * 3.0,
          drag: 3.5, life: 0.22, s0: 1.05, s1: 0.2, color: 0xBAE6FD, pop: 0.025,
        });
      }
    },
    SPIN(engine, f, ud, anim, dt) {
      const t = engine.animClock;
      ud.bodyTilt.position.y = 0.10;
      ud.bodyTilt.rotation.y = (t * 18.0) % (Math.PI * 2);
      ud.bodyTilt.rotation.x = 0.12 + anim.knockTiltX;
      ud.leftLegPivot.rotation.x = 0.25;
      ud.rightLegPivot.rotation.x = -0.25;
      ud.leftArmPivot.rotation.set(-0.2, 0, 1.38);
      ud.rightArmPivot.rotation.set(-0.2, 0, -1.38);
      if (Math.random() < Math.min(0.95, dt * 40)) {
        const ang = Math.random() * Math.PI * 2;
        const r = 0.8 + Math.random() * 1.1;
        engine.pCrystal.emit({
          x: anim.visualX + Math.cos(ang) * r, y: anim.visualElev + 0.35 + Math.random() * 0.7, z: anim.visualY + Math.sin(ang) * r,
          vx: -Math.sin(ang) * 4.5, vy: 1.0, vz: Math.cos(ang) * 4.5,
          drag: 2.8, life: 0.30, s0: 0.95, s1: 0.18, color: 0x67E8F9, pop: 0.03,
        });
      }
    },
    CHARGE(engine, f, ud, anim, dt) {
      const t = engine.animClock;
      const runCycle = Math.sin(t * 22.0);
      ud.bodyTilt.position.y = Math.abs(runCycle) * 0.10;
      ud.bodyTilt.rotation.x = 0.62 + anim.knockTiltX;
      ud.leftLegPivot.rotation.x = runCycle * 0.95;
      ud.rightLegPivot.rotation.x = -runCycle * 0.95;
      if (f.attack_anim_ticks <= 0) {
        ud.leftArmPivot.rotation.set(-1.35, 0, -0.35);
        ud.rightArmPivot.rotation.set(-1.35, 0, 0.35);
      }
      if (Math.random() < Math.min(0.95, dt * 36)) {
        const wy = anim.visualElev + 0.22;
        engine.pEmber.emit({
          x: anim.visualX + (Math.random() - 0.5) * 0.7, y: wy, z: anim.visualY + (Math.random() - 0.5) * 0.7,
          vx: -(f.vx || 0) * 6.0 + (Math.random() - 0.5) * 2.0, vy: 1.6 + Math.random() * 1.8, vz: -(f.vy || 0) * 6.0 + (Math.random() - 0.5) * 2.0,
          grav: 6.5, life: 0.26, s0: 0.9, s1: 0.2, color: 0xF97316, pop: 0.03,
        });
        engine.pSmoke.emit({
          x: anim.visualX, y: wy, z: anim.visualY,
          vx: -(f.vx || 0) * 2.0, vy: 0.9, vz: -(f.vy || 0) * 2.0,
          drag: 2.4, rise: 1.0, life: 0.36, s0: 0.85, s1: 1.35, pop: 0.05,
        });
      }
    },
    BURROW(engine, f, ud, anim, dt) {
      const t = engine.animClock;
      const dig = Math.sin(t * 24.0);
      ud.bodyTilt.position.y = -0.36 + Math.abs(dig) * 0.05;
      ud.bodyTilt.rotation.x = 0.74 + anim.knockTiltX;
      ud.leftLegPivot.rotation.x = 0.65;
      ud.rightLegPivot.rotation.x = -0.55;
      ud.leftArmPivot.rotation.set(-1.1 + dig * 0.45, 0, 0.25);
      ud.rightArmPivot.rotation.set(-1.1 - dig * 0.45, 0, -0.25);
      if (Math.random() < Math.min(0.95, dt * 34)) {
        const wy = anim.visualElev + 0.12;
        engine.pShard.emit({
          x: anim.visualX + (Math.random() - 0.5) * 0.85, y: wy, z: anim.visualY + (Math.random() - 0.5) * 0.85,
          vx: (Math.random() - 0.5) * 3.2, vy: 2.0 + Math.random() * 1.8, vz: (Math.random() - 0.5) * 3.2,
          grav: 11.0, life: 0.28, s0: 0.85, s1: 0.22, color: 0xB45309, pop: 0.03,
        });
        engine.pSmoke.emit({
          x: anim.visualX, y: wy, z: anim.visualY,
          vx: 0, vy: 0.6, vz: 0, drag: 2.8, rise: 0.6, life: 0.30, s0: 0.75, s1: 1.2, pop: 0.05,
        });
      }
    },
  });

  function registerGlidePose(name, fn) {
    if (name && typeof fn === "function") GLIDE_POSE_HANDLERS[name] = fn;
  }

  function _animSlam(ud, anim, p) {
    if (p < 0.34) {
      const w = p / 0.34;
      ud.bodyTilt.rotation.x = -0.28 * w + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-2.9 * w, 0, -0.2);
      ud.leftArmPivot.rotation.set(-2.7 * w, 0, 0.2);
    } else if (p < 0.62) {
      const a = (p - 0.34) / 0.28;
      ud.bodyTilt.rotation.x = -0.28 + 0.68 * a + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-2.9 + 3.25 * a, 0, -0.15);
      ud.leftArmPivot.rotation.set(-2.7 + 3.0 * a, 0, 0.15);
    } else {
      const r = (p - 0.62) / 0.38;
      ud.bodyTilt.rotation.x = 0.40 * (1 - r) + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(0.35 * (1 - r), 0, -0.1 * (1 - r));
      ud.leftArmPivot.rotation.set(0.30 * (1 - r), 0, 0.1 * (1 - r));
    }
  }

  function _animPunch(ud, anim, p, comboFlip) {
    const punchArm = comboFlip > 0 ? ud.rightArmPivot : ud.leftArmPivot;
    const offArm = comboFlip > 0 ? ud.leftArmPivot : ud.rightArmPivot;
    if (p < 0.28) {
      const w = p / 0.28;
      ud.bodyTilt.rotation.y = 0.42 * w * comboFlip;
      punchArm.rotation.set(-0.4 * w, 0, -0.3 * comboFlip * w);
      offArm.rotation.set(-0.9, 0, 0.2 * comboFlip);
    } else if (p < 0.56) {
      const a = (p - 0.28) / 0.28;
      ud.bodyTilt.rotation.y = (0.42 - 0.95 * a) * comboFlip;
      ud.bodyTilt.rotation.x = 0.25 * a + anim.knockTiltX;
      punchArm.rotation.set(-1.65, 0, 0);
      offArm.rotation.set(0.35 * a, 0, 0.2 * comboFlip);
    } else {
      const r = (p - 0.56) / 0.44;
      ud.bodyTilt.rotation.y = -0.53 * (1 - r) * comboFlip;
      punchArm.rotation.set(-1.65 * (1 - r), 0, 0);
      offArm.rotation.set(0.35 * (1 - r), 0, 0);
    }
  }

  function _animBash(ud, anim, p) {
    const bash = Math.sin(p * Math.PI);
    ud.bodyTilt.rotation.x = 0.28 * bash + anim.knockTiltX;
    ud.leftArmPivot.rotation.set(-1.35 * bash, 0, -0.45);
    ud.rightArmPivot.rotation.set(-0.4, 0, 0.2);
  }

  function _animThrust(ud, anim, p) {
    if (p < 0.30) {
      const w = p / 0.30;
      ud.bodyTilt.rotation.y = 0.48 * w;
      ud.bodyTilt.rotation.x = -0.12 * w + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-0.35 - 0.5 * w, 0, -0.35 * w);
      ud.leftArmPivot.rotation.set(-0.8 * w, 0, 0.2);
    } else if (p < 0.58) {
      const a = (p - 0.30) / 0.28;
      ud.bodyTilt.rotation.y = 0.48 - 0.98 * a;
      ud.bodyTilt.rotation.x = -0.12 + 0.40 * a + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-1.65, 0, 0);
      ud.leftArmPivot.rotation.set(0.55 * a, 0, 0.25);
    } else {
      const r = (p - 0.58) / 0.42;
      ud.bodyTilt.rotation.y = -0.50 * (1 - r);
      ud.bodyTilt.rotation.x = 0.28 * (1 - r) + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-1.65 * (1 - r), 0, 0);
      ud.leftArmPivot.rotation.set(0.55 * (1 - r), 0, 0.25 * (1 - r));
    }
  }

  function _animSlash(ud, anim, p, comboFlip, style) {
    const wide = style === "HEAVY_SLASH" ? 1.35 : 1.0;
    const offWindup = style === "HEAVY_SLASH" ? -1.4 : -0.6;
    if (p < 0.30) {
      const w = p / 0.30;
      ud.bodyTilt.rotation.y = 0.55 * w * comboFlip * wide;
      ud.bodyTilt.rotation.x = -0.15 * w + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-1.7 * w, 0, -1.25 * w * comboFlip);
      ud.leftArmPivot.rotation.set(offWindup * w, 0, 0.3);
    } else if (p < 0.58) {
      const a = (p - 0.30) / 0.28;
      ud.bodyTilt.rotation.y = (0.55 - 1.25 * a) * comboFlip * wide;
      ud.bodyTilt.rotation.x = -0.15 + 0.42 * a + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-1.25, 0, (-1.25 + 2.65 * a) * comboFlip);
      ud.leftArmPivot.rotation.set(0.45 * a, 0, 0.25);
    } else {
      const r = (p - 0.58) / 0.42;
      ud.bodyTilt.rotation.y = -0.70 * (1 - r) * comboFlip * wide;
      ud.bodyTilt.rotation.x = 0.27 * (1 - r) + anim.knockTiltX;
      ud.rightArmPivot.rotation.set(-1.25 * (1 - r), 0, 1.40 * (1 - r) * comboFlip);
      ud.leftArmPivot.rotation.set(0.45 * (1 - r), 0, 0.2 * (1 - r));
    }
  }

  function _animCastRoar(ud, anim, p) {
    const roar = Math.sin(p * Math.PI);
    ud.bodyTilt.rotation.x = -0.34 * roar + anim.knockTiltX;
    ud.headPivot.rotation.x = -0.35 * roar;
    ud.leftArmPivot.rotation.set(-2.1 * roar, 0, 0.65 * roar);
    ud.rightArmPivot.rotation.set(-2.1 * roar, 0, -0.65 * roar);
  }

  function _animCastChannel(ud, _anim, p) {
    const ch = Math.sin(p * Math.PI);
    ud.leftArmPivot.rotation.set(-1.35 * ch, 0, -0.45 * ch);
    ud.rightArmPivot.rotation.set(-1.35 * ch, 0, 0.45 * ch);
  }

  function _animArrow(ud, _anim, p) {
    ud.bodyTilt.rotation.y = 0.45;
    ud.leftArmPivot.rotation.set(-1.55, 0, 0.15);
    ud.rightArmPivot.rotation.set(-1.55, 0, p < 0.45 ? -0.45 : 0.1);
  }

  function _animRangedRecoil(ud, anim, p, _comboFlip, style) {
    const rec = p < 0.25 ? 0 : (p < 0.55 ? Math.sin(((p - 0.25) / 0.30) * Math.PI) : 0);
    const kick = style === "CANNON" ? 0.52 : 0.32;
    ud.bodyTilt.rotation.x = 0.10 - kick * rec + anim.knockTiltX;
    ud.rightArmPivot.rotation.set(-1.55 - kick * 1.2 * rec, 0, 0);
    ud.leftArmPivot.rotation.set(-1.35 - kick * 0.7 * rec, 0, -0.2);
  }

  const ANIM_STYLE_HANDLERS = {
    SLAM: _animSlam,
    PUNCH: _animPunch,
    BASH: _animBash,
    THRUST: _animThrust,
    STAB: _animThrust,
    WHIP: _animSlash,
    SLASH: _animSlash,
    HEAVY_SLASH: _animSlash,
    CAST_ROAR: _animCastRoar,
    CAST_CHANNEL: _animCastChannel,
    ARROW: _animArrow,
    CANNON: _animRangedRecoil,
    SHOOT: _animRangedRecoil,
    SPREAD: _animRangedRecoil,
    FLAME: _animRangedRecoil,
    WAVE: _animRangedRecoil,
    KI_BLAST: _animRangedRecoil,
  };

  const PENDING_POSE_HANDLERS = {
    RAISE_ONE(ud) {
      ud.rightArmPivot.rotation.set(-2.65, 0, -0.2);
      ud.leftArmPivot.rotation.set(-0.5, 0, 0.25);
    },
    DROP_JUMP(ud) {
      ud.leftArmPivot.rotation.set(-2.4, 0, 0.4);
      ud.rightArmPivot.rotation.set(-2.4, 0, -0.4);
    },
  };

  function registerAnimStyle(style, handler) {
    if (style && typeof handler === "function") ANIM_STYLE_HANDLERS[style] = handler;
  }

  function registerPendingPose(pose, handler) {
    if (pose && typeof handler === "function") PENDING_POSE_HANDLERS[pose] = handler;
  }

    function updateAnimations(engine, dt) {
      engine.animClock += dt;
      const dtScale = Math.min(3.0, dt * 20.0);
      const posLerp = 1.0 - Math.exp(-22.0 * dt);
      const yawLerp = 1.0 - Math.exp(-18.0 * dt);

      // 1. 怪物 60fps 平滑位移、轉向、重生、睡眠/控場與攻擊分型動畫
      for (const [, rig] of engine.monsterMeshes) {
        const ud = rig.userData;
        const m = ud.lastSnap;
        if (!m) continue;
        ud.animTime = (ud.animTime || 0) + dt;
        ud.visualX += (ud.targetX - ud.visualX) * posLerp;
        ud.visualY += (ud.targetY - ud.visualY) * posLerp;
        let dYaw = ud.targetYaw - ud.visualYaw;
        dYaw = Math.atan2(Math.sin(dYaw), Math.cos(dYaw));
        ud.visualYaw += dYaw * yawLerp;

        ud.hitFlash = Math.max(0, ud.hitFlash - 2.8 * dt);
        ud.matteMat.userData.uFlash.value = ud.hitFlash;

        const mMoved = Math.hypot(ud.targetX - ud.visualX, ud.targetY - ud.visualY) + Math.hypot(m.x - (ud.prevX ?? m.x), m.y - (ud.prevY ?? m.y));
        const isMoving = mMoved > 0.03;
        ud.moveBlend = (ud.moveBlend || 0) + ((isMoving ? 1.0 : 0.0) - (ud.moveBlend || 0)) * (1.0 - Math.exp(-14.0 * dt));
        if (ud.moveBlend > 0.02) ud.stepPhase = (ud.stepPhase || 0) + (6.5 + ud.moveBlend * 5.0) * dt;
        const mSwing = Math.sin(ud.stepPhase || 0) * 0.68 * ud.moveBlend;
        const stomp = Math.abs(Math.sin(ud.stepPhase || 0)) * (m.is_boss ? 0.24 : 0.14) * ud.moveBlend + Math.sin(engine.animClock * 2.8) * 0.035 * (1 - ud.moveBlend);

        const spawnT = m.spawn_anim_ticks || 0;
        const spawnMax = Math.max(1, m.spawn_anim_max || (m.is_boss ? 24 : 20));
        if (spawnT > 0) {
          const sp = 1.0 - Math.min(1.0, spawnT / spawnMax);
          const sc = 0.15 + 0.85 * sp;
          rig.scale.set(sc, sc, sc);
          rig.position.set(ud.visualX, -1.2 * (1.0 - sp), ud.visualY);
          rig.rotation.y = sp * Math.PI * 2.5;
        } else {
          rig.scale.set(1, 1, 1);
          rig.position.set(ud.visualX, 0, ud.visualY);
          rig.rotation.y = ud.visualYaw;
        }

        const mSts = m.statuses || [];
        const hasFreeze = mSts.includes("FREEZE");
        const hasSleep = mSts.includes("SLEEP");
        const hasStun = mSts.includes("STUN");
        const hasBurn = mSts.includes("BURN");
        const hasParalyze = mSts.includes("PARALYZE");
        const hasPoison = mSts.includes("POISON");
        const hasWet = mSts.includes("WET");

        if (hasFreeze) { ud.matteMat.emissive.setHex(0x22D3EE); ud.matteMat.emissiveIntensity = 0.45; }
        else if (hasSleep) { ud.matteMat.emissive.setHex(0xA855F7); ud.matteMat.emissiveIntensity = 0.35; }
        else if (hasStun) { ud.matteMat.emissive.setHex(0xFBBF24); ud.matteMat.emissiveIntensity = 0.35; }
        else if (hasBurn) { ud.matteMat.emissive.setHex(0xF97316); ud.matteMat.emissiveIntensity = 0.38; }
        else if (hasParalyze) { ud.matteMat.emissive.setHex(0xFACC15); ud.matteMat.emissiveIntensity = 0.40; }
        else if (hasPoison) { ud.matteMat.emissive.setHex(0x7E22CE); ud.matteMat.emissiveIntensity = 0.32; }
        else { ud.matteMat.emissive.setHex(0x000000); ud.matteMat.emissiveIntensity = 0.0; }

        if (ud.iceCage) ud.iceCage.visible = hasFreeze;
        if (ud.stunRing) { ud.stunRing.visible = hasStun; if (hasStun) ud.stunRing.rotation.y += 5.0 * dt; }
        if (ud.sleepZ) { ud.sleepZ.visible = hasSleep; if (hasSleep) ud.sleepZ.rotation.y = Math.sin(engine.animClock * 2.5) * 0.4; }
        if (ud.wetRing) ud.wetRing.visible = hasWet;
        if (ud.poisonRing) ud.poisonRing.visible = hasPoison;

        if (hasFreeze) {
          ud.bodyTilt.rotation.set(0, 0, 0);
          continue;
        }
        ud.bodyTilt.position.y = stomp;
        ud.bodyTilt.position.x = hasParalyze ? (Math.random() - 0.5) * 0.14 : 0;
        ud.leftLegPivot.rotation.x = mSwing;
        ud.rightLegPivot.rotation.x = -mSwing;

        if (m.attack_anim_ticks > 0) {
          const maxT = Math.max(8, m.attack_anim_max || 14);
          const subT = Math.max(0, m.attack_anim_ticks - Math.min(1.0, ud.animTime * 20.0));
          const p = Math.min(1.0, Math.max(0.0, 1.0 - (subT / maxT)));
          if (m.kind === "RANGED") {
            // 遠程怪：舉臂瞄準蓄力 → 射擊後座力
            const rec = p < 0.4 ? (p / 0.4) * 0.15 : Math.sin(((p - 0.4) / 0.6) * Math.PI) * -0.3;
            ud.bodyTilt.rotation.x = rec;
            ud.rightArmPivot.rotation.set(-1.55 + rec * 1.4, 0, -0.15);
            ud.leftArmPivot.rotation.set(-0.9, 0, 0.2);
          } else if (m.kind === "CHARGER") {
            // 衝鋒怪：壓低身軀前衝撞擊
            ud.bodyTilt.rotation.x = Math.sin(p * Math.PI) * 0.58;
            ud.leftArmPivot.rotation.set(-1.2 * Math.sin(p * Math.PI), 0, 0.35);
            ud.rightArmPivot.rotation.set(-1.2 * Math.sin(p * Math.PI), 0, -0.35);
          } else if (p < 0.35) {
            const w = p / 0.35;
            ud.bodyTilt.rotation.x = -0.32 * w;
            ud.headPivot.rotation.x = -0.25 * w;
            ud.leftArmPivot.rotation.set(-2.7 * w, 0, 0.35 * w);
            ud.rightArmPivot.rotation.set(-2.7 * w, 0, -0.35 * w);
          } else if (p < 0.65) {
            const a = (p - 0.35) / 0.30;
            ud.bodyTilt.rotation.x = -0.32 + 0.72 * a;
            ud.headPivot.rotation.x = -0.25 + 0.45 * a;
            ud.leftArmPivot.rotation.set(-2.7 + 3.1 * a, 0, 0.35 * (1 - a));
            ud.rightArmPivot.rotation.set(-2.7 + 3.1 * a, 0, -0.35 * (1 - a));
          } else {
            const r = (p - 0.65) / 0.35;
            ud.bodyTilt.rotation.x = 0.40 * (1 - r);
            ud.headPivot.rotation.x = 0.20 * (1 - r);
            ud.leftArmPivot.rotation.set(0.40 * (1 - r), 0, 0);
            ud.rightArmPivot.rotation.set(0.40 * (1 - r), 0, 0);
          }
        } else {
          ud.bodyTilt.rotation.x = 0.14 * ud.moveBlend + (hasSleep ? 0.32 : 0);
          ud.headPivot.rotation.x = hasSleep ? 0.45 : 0;
          ud.leftArmPivot.rotation.set(hasSleep ? -0.35 : (-mSwing * 0.85), 0, 0.12);
          ud.rightArmPivot.rotation.set(hasSleep ? -0.35 : (mSwing * 0.85), 0, -0.12);
        }
      }

      // 2. 參戰者 60fps 平滑位移、轉向、起落、振翅、武器分型連擊、異常與變身過渡
      for (const [, rig] of engine.fighterMeshes) {
        const ud = rig.userData;
        const f = ud.lastSnap;
        const anim = ud.anim;
        if (!f || !anim || !rig.visible) continue;
        ud.tickAge = (ud.tickAge || 0) + dt;
        const idx = ud.idx || 0;

        // 位置與朝向 60fps 平滑插值（衝刺期間更高速滑行）
        const dashBoost = (f.dash_anim_ticks || 0) > 0 ? (1.0 - Math.exp(-32.0 * dt)) : posLerp;
        anim.visualX += (f.x - anim.visualX) * dashBoost;
        anim.visualY += (f.y - anim.visualY) * dashBoost;
        const targetYaw = Math.atan2(f.facing_x || 0, f.facing_y || 1) + Math.PI;
        let dYaw = targetYaw - anim.visualYaw;
        dYaw = Math.atan2(Math.sin(dYaw), Math.cos(dYaw));
        anim.visualYaw += dYaw * yawLerp;

        const groundElev = f.standing_elev || 0.0;
        const targetElev = (f.elev !== undefined) ? f.elev : (f.z_layer === 1 ? 4.5 : groundElev);
        const elevRate = targetElev > anim.visualElev ? 16.0 : 14.0;
        anim.visualElev += (targetElev - anim.visualElev) * (1.0 - Math.exp(-elevRate * dt));
        if (Math.abs(targetElev - anim.visualElev) < 0.02) anim.visualElev = targetElev;

        const airH = Math.max(0, anim.visualElev - groundElev);
        const isAirborne = airH > 0.22 || (f.z_layer === 1 && (f.z_air_timer || 0) > 0);
        const isJumpMob = isAirborne && (f.z_mobility_kind === "JUMP" || f.z_mobility_kind === "FALL");
        if (anim.wasAirborne && airH <= 0.12 && (f.z_air_timer <= 0 || f.z_layer === 0)) {
          anim.jumpSquash = -0.26;
          engine.pRing.emit({ x: anim.visualX, y: groundElev + 0.12, z: anim.visualY, life: 0.30, s0: 0.3, s1: 1.25, color: 0xCBD5E1, pop: 0.02 });
          engine.emitPuffs(anim.visualX, anim.visualY, groundElev + 0.15, 5, 0xE4D4B0, 0.6, 2.8, 0.7);
        }
        anim.wasAirborne = isAirborne;
        anim.jumpSquash *= Math.pow(0.76, dtScale);

        if (anim.transformPop > 0) anim.transformPop = Math.max(0, anim.transformPop - 2.8 * dt);
        if (anim.blinkPop > 0) anim.blinkPop = Math.max(0, anim.blinkPop - 4.5 * dt);
        const tPopScale = anim.transformPop > 0 ? (1.0 + Math.sin(anim.transformPop * Math.PI) * 0.22) : 1.0;

        rig.position.set(anim.visualX, groundElev, anim.visualY);
        rig.rotation.y = anim.visualYaw + (anim.transformPop > 0 ? anim.transformPop * Math.PI * 2 : 0);

        const hoverBob = (isAirborne && !isJumpMob) ? Math.sin(engine.animClock * 5.0 + idx) * 0.12 : 0;
        if (ud.bodyRoot) {
          ud.bodyRoot.position.y = airH + hoverBob;
          const bScaleXZ = anim.blinkPop > 0 ? (1.0 - 0.65 * anim.blinkPop) : 1.0;
          const bScaleY = anim.blinkPop > 0 ? (1.0 + 0.70 * anim.blinkPop) : 1.0;
          const sy = (1.0 + anim.jumpSquash) * tPopScale * bScaleY;
          const sxz = (1.0 - anim.jumpSquash * 0.45) * tPopScale * bScaleXZ;
          ud.bodyRoot.scale.set(sxz, sy, sxz);
        }
        if (ud.shadowDisc) {
          ud.shadowDisc.scale.setScalar(Math.max(0.32, 1.0 / (1.0 + airH * 0.18)));
        }

        // 振翅過渡（wingAirBlend 平滑起降）
        anim.wingAirBlend += ((isAirborne ? 1.0 : 0.0) - anim.wingAirBlend) * (1.0 - Math.exp(-10.0 * dt));
        if (ud.leftWingPivot && ud.rightWingPivot) {
          const flapSpeed = 3.0 + anim.wingAirBlend * 11.0;
          const flapAmp = 0.12 + anim.wingAirBlend * 0.52;
          const flap = Math.sin(engine.animClock * flapSpeed + idx) * flapAmp;
          const lift = Math.cos(engine.animClock * flapSpeed + idx) * (0.05 + anim.wingAirBlend * 0.18);
          ud.leftWingPivot.rotation.set(0, 0.28 + flap, 0.12 + lift);
          ud.rightWingPivot.rotation.set(0, -(0.28 + flap), -(0.12 + lift));
        }

        anim.hitFlash = Math.max(0, anim.hitFlash - 3.2 * dt);
        anim.knockTiltX *= Math.pow(0.76, dtScale);
        anim.knockTiltZ *= Math.pow(0.76, dtScale);

        const statuses = f.statuses || [];
        const hasFreeze = statuses.includes("FREEZE") || statuses.includes("FROZEN");
        const hasStun = statuses.includes("STUN");
        const hasSleep = statuses.includes("SLEEP");
        const hasWet = statuses.includes("WET");
        const hasBurn = statuses.includes("BURN");
        const hasParalyze = statuses.includes("PARALYZE") || statuses.includes("PARALYZED");
        const hasPoison = statuses.includes("POISON");
        const isStunned = hasStun || hasParalyze;

        // 隱身／不可選中平順淡入淡出 + 千里眼 / 無敵光環
        const isStealthed = Boolean(f.stealthed);
        const isUntargetable = Boolean(f.untargetable);
        const targetAlpha = isUntargetable ? 0.34 : (isStealthed ? 0.28 : 1.0);
        anim.visualAlpha += (targetAlpha - anim.visualAlpha) * (1.0 - Math.exp(-10.0 * dt));
        const lowPeriod = (f.energy < 15) ? 0.12 : 0.22;
        const lowFlash = f.low_energy_fx && Math.floor(engine.animClock / lowPeriod) % 2 === 0;
        ud.matteMat.userData.uTint.value.setHex(
          lowFlash ? 0xFF3B3B : (isUntargetable ? 0xC4B5FD : (f.defending ? 0x7DD3FC : (isStealthed ? 0x818CF8 : 0xFFFFFF)))
        );
        ud.matteMat.userData.uFlash.value = anim.hitFlash;
        const needTrans = anim.visualAlpha < 0.98;
        if (ud.matteMat.transparent !== needTrans) {
          ud.matteMat.transparent = needTrans;
          ud.matteMat.depthWrite = !needTrans;
          ud.matteMat.needsUpdate = true;
        }
        ud.matteMat.opacity = anim.visualAlpha;
        if (ud.ringMat) ud.ringMat.opacity = 0.22 + (anim.visualAlpha - 0.28) * 0.92;
        if (ud.xrayRing) {
          const showXray = (f.xray_radius || 0) > 10.0 && f.is_human;
          ud.xrayRing.visible = showXray;
          if (showXray) {
            const xp = 1.4 + ((engine.animClock * 1.6) % 1.0) * 2.2;
            ud.xrayRing.scale.setScalar(xp);
            ud.xrayMat.opacity = Math.max(0.05, 0.55 * (1.0 - (xp - 1.4) / 2.2));
          }
        }
        if (ud.invulnRing) {
          ud.invulnRing.visible = Boolean(f.invuln || isUntargetable);
          if (f.invuln || isUntargetable) ud.invulnRing.rotation.y += 4.5 * dt;
        }
        if (ud.iceCage) {
          ud.iceCage.visible = hasFreeze;
          if (hasFreeze) ud.iceCage.scale.setScalar(0.95 + Math.sin(engine.animClock * 6.0) * 0.03);
        }
        if (ud.stunRing) {
          ud.stunRing.visible = hasStun;
          if (hasStun) {
            ud.stunRing.rotation.y += 5.5 * dt;
            ud.stunRing.position.y = 2.45 + Math.sin(engine.animClock * 7.0) * 0.08;
          }
        }
        if (ud.sleepZ) {
          ud.sleepZ.visible = hasSleep;
          if (hasSleep) {
            const bobZ = Math.sin(engine.animClock * 3.2);
            ud.sleepZ.position.set(0.45 + bobZ * 0.08, 2.35 + bobZ * 0.16, 0);
            ud.sleepZ.rotation.y = Math.sin(engine.animClock * 2.0) * 0.4;
          }
        }
        if (ud.wetRing) { ud.wetRing.visible = hasWet; if (hasWet) ud.wetRing.scale.setScalar(1.0 + Math.sin(engine.animClock * 4.8) * 0.06); }
        if (ud.poisonRing) { ud.poisonRing.visible = hasPoison; if (hasPoison) ud.poisonRing.scale.setScalar(1.0 + Math.sin(engine.animClock * 6.0) * 0.08); }
        // 武器附魔持續視覺（enchant_charges > 0 時武器環繞體素塊旋轉發光 + 依元素噴出對應類別顆粒）
        const hasEnchant = (f.enchant_charges || 0) > 0;
        if (ud.enchantAura) {
          ud.enchantAura.visible = hasEnchant;
          if (hasEnchant) {
            const eElem = f.enchant_element || "NONE";
            const eCol = eElem === "FIRE" ? 0xF97316
              : (eElem === "WATER" ? 0x38BDF8
              : (eElem === "ELECTRIC" ? 0xFACC15
              : (eElem === "ICE" ? 0x67E8F9
              : (eElem === "WIND" ? 0x4ADE80 : 0xFDE047))));
            ud.enchantMat.color.setHex(eCol);
            ud.enchantAura.rotation.y += 6.5 * dt;
            const ep = 0.92 + Math.sin(engine.animClock * 9.0) * 0.16;
            ud.enchantAura.scale.setScalar(ep);
            if (Math.random() < 0.28) {
              const eLayer = eElem === "FIRE" ? engine.pEmber
                : (eElem === "ICE" ? engine.pCrystal
                : (eElem === "WATER" ? engine.pDrop
                : (eElem === "ELECTRIC" ? engine.pSpark
                : (eElem === "WIND" ? engine.pRibbon : engine.pRuneBit))));
              if (eLayer) {
                const ang = Math.random() * Math.PI * 2;
                eLayer.emit({
                  x: anim.visualX + Math.cos(ang) * 0.65,
                  y: anim.visualElev + 1.05 + Math.random() * 0.55,
                  z: anim.visualY + Math.sin(ang) * 0.65,
                  vx: Math.cos(ang) * 0.8, vy: 1.4 + Math.random() * 0.9, vz: Math.sin(ang) * 0.8,
                  drag: 2.0, rise: 1.2, life: 0.42, pop: 0.03,
                  s0: 0.62, s1: 0.2, color: eCol, sx: 4, sy: 5,
                });
              }
            }
          }
        }
        const pulse = 1.0 + Math.sin(engine.animClock * 4.4 + idx) * (f.special_form ? 0.08 : 0.035);
        ud.footRing.scale.setScalar(pulse);

        // 凍結狀態定格全身動作
        if (hasFreeze) {
          ud.bodyTilt.position.set(0, 0, 0);
          continue;
        }

        // 移動混合與單調遞增 walkPhase（不再因歸零倒帶！）
        const spd = Math.hypot(f.vx || 0, f.vy || 0);
        const isMoving = spd > 0.02 || Math.hypot(f.x - anim.visualX, f.y - anim.visualY) > 0.08;
        const targetBlend = (isMoving && !isAirborne) ? 1.0 : 0.0;
        anim.moveBlend += (targetBlend - anim.moveBlend) * (1.0 - Math.exp(-14.0 * dt));
        const strideRate = (f.overdrive ? 16.0 : 11.5) + Math.min(6.0, spd * 6.0);
        if (anim.moveBlend > 0.02) anim.walkPhase += strideRate * dt;

        const idleBreath = Math.sin(engine.animClock * 2.8 + idx) * 0.03 * (1 - anim.moveBlend);
        const swing = Math.sin(anim.walkPhase) * 0.78 * anim.moveBlend;
        const bob = Math.abs(Math.sin(anim.walkPhase)) * 0.14 * anim.moveBlend + idleBreath;

        ud.bodyTilt.position.y = bob - (f.defending ? 0.08 : 0) - ((f.casting || f.switching) ? 0.06 : 0);
        ud.bodyTilt.position.x = hasParalyze ? (Math.random() - 0.5) * 0.14 : 0;
        ud.bodyTilt.position.z = hasParalyze ? (Math.random() - 0.5) * 0.14 : 0;
        ud.bodyTilt.rotation.y = 0;

        // 空中轉向傾斜 (banking roll)
        anim.bankRoll += ((isAirborne ? Math.max(-0.32, Math.min(0.32, dYaw * 1.4)) : 0) - anim.bankRoll) * (1.0 - Math.exp(-10.0 * dt));
        ud.bodyTilt.rotation.z = (isStunned ? Math.sin(engine.animClock * 12.0) * 0.22 : anim.bankRoll) + anim.knockTiltZ;
        ud.headPivot.rotation.x = hasSleep ? 0.45 : ((f.casting || f.switching) ? 0.28 : idleBreath * 1.2);
        ud.headPivot.rotation.z = isStunned ? Math.cos(engine.animClock * 10.0) * 0.18 : 0;

        const targetPitch = (f.dash_anim_ticks > 0 ? 0.52 : (f.overdrive ? 0.34 : 0.22 * anim.moveBlend));
        anim.leanPitch += (targetPitch - anim.leanPitch) * (1.0 - Math.exp(-14.0 * dt));

        if (isJumpMob) {
          const airMax = Math.max(1, f.z_air_max || 18);
          const subAir = Math.max(0, (f.z_air_timer || 0) - Math.min(1.0, ud.tickAge * 20.0));
          const jp = Math.min(1.0, Math.max(0.0, 1.0 - (subAir / airMax)));
          const isDropPrep = f.pending_finisher_pose === "DROP_JUMP";
          ud.bodyTilt.rotation.x = (isDropPrep ? -0.15 : (jp < 0.5 ? 0.28 : 0.10)) + anim.knockTiltX;
          ud.leftLegPivot.rotation.x = isDropPrep ? 0.9 : (jp < 0.65 ? 0.78 : -0.32);
          ud.rightLegPivot.rotation.x = isDropPrep ? 0.9 : (jp < 0.65 ? -0.62 : 0.32);
        } else if (isAirborne) {
          ud.bodyTilt.rotation.x = 0.38 + anim.knockTiltX;
          ud.leftLegPivot.rotation.x = 0.52;
          ud.rightLegPivot.rotation.x = 0.44;
        } else if (f.defending) {
          ud.bodyTilt.rotation.x = -0.06 + anim.knockTiltX;
          ud.leftLegPivot.rotation.x = -0.22;
          ud.rightLegPivot.rotation.x = 0.22;
        } else {
          ud.bodyTilt.rotation.x = anim.leanPitch + (hasSleep ? 0.3 : 0) + anim.knockTiltX;
          ud.leftLegPivot.rotation.x = swing;
          ud.rightLegPivot.rotation.x = -swing;
        }

        // 武器分型 60fps 連擊 / 射擊 / 技能施法 / 二段必殺蓄力姿勢（表驅動）
        if (f.attack_anim_ticks > 0) {
          const aStyle = f.attack_anim_style || "SLASH";
          const comboFlip = (f.attack_combo_step || 0) === 1 ? -1 : 1;
          const maxT = Math.max(8, f.attack_anim_max || 12);
          const subAtk = Math.max(0, f.attack_anim_ticks - Math.min(1.0, ud.tickAge * 20.0));
          const p = Math.min(1.0, Math.max(0.0, 1.0 - (subAtk / maxT)));
          const styleFn = ANIM_STYLE_HANDLERS[aStyle] || _animRangedRecoil;
          styleFn(ud, anim, p, comboFlip, aStyle);
        } else if (f.pending_finisher_pose && PENDING_POSE_HANDLERS[f.pending_finisher_pose]) {
          PENDING_POSE_HANDLERS[f.pending_finisher_pose](ud, anim);
        } else if (f.defending) {
          ud.leftArmPivot.rotation.set(-1.15, 0, -0.65);
          ud.rightArmPivot.rotation.set(-0.65, 0, 0.35);
        } else if (f.casting || f.switching) {
          const w = Math.sin(engine.animClock * 11.0) * 0.18;
          ud.leftArmPivot.rotation.set(-0.95 + w, 0, -0.25);
          ud.rightArmPivot.rotation.set(-0.95 - w, 0, 0.25);
        } else if (isAirborne) {
          ud.leftArmPivot.rotation.set(-0.35, 0, 0.55);
          ud.rightArmPivot.rotation.set(-0.45, 0, -0.45);
        } else {
          const bArm = idleBreath * 1.1;
          ud.leftArmPivot.rotation.set(-swing * 0.85 + bArm, 0, 0.05 + Math.abs(bArm));
          ud.rightArmPivot.rotation.set(swing * 0.85 - bArm, 0, -0.05 - Math.abs(bArm));
        }

        // 持續型滑行／衝浪／冰旋／衝鋒／潛行 3D 姿態與尾跡粒子（表驅動）
        if (f.glide_style && GLIDE_POSE_HANDLERS[f.glide_style]) {
          GLIDE_POSE_HANDLERS[f.glide_style](engine, f, ud, anim, dt);
        }
      }

      // 3. 投射物 60fps 外插與彈出旋轉（整體子彈與必殺氣功彈顯著放大，遠距清晰可辨）
      for (const [, m] of engine.projMeshes) {
        const ud = m.userData;
        ud.spawnAge = (ud.spawnAge || 0) + dt;
        const baseScale = ud.style === "KI_BLAST" ? 2.25 : (ud.style === "CANNON" || ud.style === "FLAME" || ud.style === "WAVE" ? 2.0 : 1.75);
        const popS = Math.min(1.0, 0.35 + (ud.spawnAge / 0.08) * 0.65) * baseScale;
        const pulse = ud.style === "KI_BLAST" ? (1.0 + Math.sin(engine.animClock * 18.0) * 0.14) : 1.0;
        m.scale.setScalar(popS * pulse);
        if (!engine.timeFreezeActive && ud.vx !== undefined) {
          m.position.x += ud.vx * 20.0 * dt;
          m.position.y = Math.max(0.15, m.position.y + (ud.vz || 0) * 20.0 * dt);
          m.position.z += ud.vy * 20.0 * dt;
          if (ud.targetX !== undefined) {
            const pull = 1.0 - Math.exp(-18.0 * dt);
            m.position.x += (ud.targetX - m.position.x) * pull * 0.35;
            m.position.y += (ud.targetZ - m.position.y) * pull * 0.45;
            m.position.z += (ud.targetY - m.position.z) * pull * 0.35;
          }
        }
        if (ud.style === "FLAME" || ud.style === "CANNON" || ud.style === "ARROW" || ud.style === "WAVE") {
          m.rotation.z += 9.0 * dt;
        }
      }
    }


  Object.assign(Art, { updateAnimations, ANIM_STYLE_HANDLERS, PENDING_POSE_HANDLERS, GLIDE_POSE_HANDLERS, registerAnimStyle, registerPendingPose, registerGlidePose });
})(window);

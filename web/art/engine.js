// ============================================================================
// web/art/engine.js — ArtEngine 主類別（整合場景、實體同步與模組委派）
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    parseHex, elementColors, sharedMatteMat, sharedEmissiveMat, sharedOutlineMat,
    buildObstacleModel, registerObstacleModel, registerDeviceModel,
    buildBuildingModel, buildTreeModel, buildCrateOrRockModel, buildDeviceModel,
    buildVendingMachineModel, buildAirdropModel, buildLootDropModel,
    disposeRig, buildFighterRig, buildMonsterRig, getProjectileMesh,
    createSkyDome, getZoneTexture, registerZoneStyle, getTerrainGroundTex, getTerrainPropTemplate,
    buildTerrainPatchModel, disposeTerrainPatch, TerrainInstancedPool, getContactShadowMat, buildStaticArena,
    buildBlobGeo, buildStarGeo, buildPixelRingGeo, buildSparkBarGeo, buildChipGeo, buildSolidCrescentGeo,
    buildShardGeo, buildEmberGeo, buildCrystalGeo, buildDropGeo, buildRibbonGeo, buildNoteGeo, buildRuneBitGeo,
    VoxelParticleLayer, clearActiveFx,
    emitSparks, emitPuffs, emitChips,
    spawnSlashArc3D, spawnThrustCone3D, spawnLightning3D, spawn3DBeam, spawnWarningRune3D,
    spawnElemReaction, resetVfxCursor, processNewVfx, updateVfx,
    VfxRegistry, registerSkillVfx, registerReactionVfx, registerElementVfx, registerTransformVfx,
    registerPowerStyle, registerWeaponModel, registerMonsterModel, registerFighterPalette, registerBackModel, registerCrestModel,
    updateAnimations, registerAnimStyle, registerPendingPose,
  } = Art;

  class ArtEngine {
    constructor(container) {
      this.container = container;
      this.scene = new THREE.Scene();
      this.scene.background = new THREE.Color(0xcde7fc);
      this.scene.fog = new THREE.Fog(0xcde7fc, 110, 320);

      this.camera = new THREE.PerspectiveCamera(42, 1, 0.5, 950);
      this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      if ("SRGBColorSpace" in THREE) this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      else if ("sRGBEncoding" in THREE) this.renderer.outputEncoding = THREE.sRGBEncoding;
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 0.92;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      container.appendChild(this.renderer.domElement);

      // 輕量柔和環境反射（PMREM IBL，提供裝甲/玻璃/水面細緻高光，絕不洗白建築與地形對比！）
      if (THREE.PMREMGenerator) {
        try {
          const pmrem = new THREE.PMREMGenerator(this.renderer);
          const envScene = new THREE.Scene();
          envScene.background = new THREE.Color(0x7aa8d6);
          const envHemi = new THREE.HemisphereLight(0x9ec5eb, 0x3b354a, 0.42);
          const envSun = new THREE.DirectionalLight(0xffe8c8, 0.50);
          envSun.position.set(1, 2, 1);
          envScene.add(envHemi, envSun);
          this.scene.environment = pmrem.fromScene(envScene, 0.04).texture;
          pmrem.dispose();
        } catch (_e) {}
      }

      // 天空穹頂
      this.sky = createSkyDome();
      this.scene.add(this.sky);

      // 高對比三點光舞台（立面受光清晰、背光陰影有層次，絕不過曝白茫茫）
      const hemi = new THREE.HemisphereLight(0xcbe8ff, 0x4b4363, 0.48);
      this.scene.add(hemi);

      this.sun = new THREE.DirectionalLight(0xfff1d6, 1.48);
      this.sun.castShadow = true;
      this.sun.shadow.mapSize.set(2048, 2048);
      this.sun.shadow.bias = -0.0004;
      this.sun.shadow.normalBias = 0.035;
      const sc = this.sun.shadow.camera;
      sc.left = -64; sc.right = 64; sc.top = 64; sc.bottom = -64;
      sc.near = 10; sc.far = 230;
      this.scene.add(this.sun, this.sun.target);

      const rim = new THREE.DirectionalLight(0x7cc4ff, 0.34);
      rim.position.set(-60, 42, -55);
      this.scene.add(rim);

      // 場景群組
      this.staticGroup = new THREE.Group();
      this.dynamicGroup = new THREE.Group();
      this.scene.add(this.staticGroup, this.dynamicGroup);

      this.gridTiles = [];
      this.fighterMeshes = new Map();
      this.monsterMeshes = new Map();
      this.dropMeshes = new Map();
      this.airdropMeshes = new Map();
      this.projMeshes = new Map();
      this.obstacleMeshes = new Map();
      this.deviceMeshes = new Map();
      this.terrainMeshes = new Map();
      this.staticBuilt = false;
      this._tileDum = new THREE.Object3D();
      this._lastObsVer = -1;

      // 全場共用 InstancedMesh 動態地形池 + 地面接觸陰影池（大幅壓低 Draw Calls！）
      this.terrainPool = new TerrainInstancedPool(this.dynamicGroup);
      const csGeo = new THREE.PlaneGeometry(1, 1);
      csGeo.rotateX(-Math.PI / 2);
      this.contactShadowInst = new THREE.InstancedMesh(csGeo, getContactShadowMat(), 256);
      this.contactShadowInst.count = 0;
      this.contactShadowInst.frustumCulled = false;
      this.dynamicGroup.add(this.contactShadowInst);

      // 8 層實心體素粒子池（完全零 GC，全部實心體素不透明！）
      const solidEmMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
      const solidMatteMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.85, metalness: 0.02 });
      const vcEmMat = new THREE.MeshBasicMaterial({ vertexColors: true });
      const vcMatteMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.86, metalness: 0.02 });

      this.pFlash = new VoxelParticleLayer(this.scene, buildBlobGeo(2, ["!#FFFBE0", "!#FFF0A0"], 57, 1.0, 0.28, true), vcEmMat, 60);
      this.pFire  = new VoxelParticleLayer(this.scene, buildBlobGeo(2, ["!#FFE9A0", "!#FFB030", "!#FF7A1E", "!#E8401C"], 45, 1.0, 0.22, true), vcEmMat, 320);
      this.pSmoke = new VoxelParticleLayer(this.scene, buildBlobGeo(2, [0x6B6674, 0x847E8E, 0x9C96A6], 21, 0.9, 0.24, false), vcMatteMat, 260);
      this.pPuff  = new VoxelParticleLayer(this.scene, buildBlobGeo(2, [0xFFFFFF, 0xF1F5F9, 0xE2E8F0], 33, 0.8, 0.20, false), solidMatteMat, 360);
      this.pSpark = new VoxelParticleLayer(this.scene, buildSparkBarGeo(), solidEmMat, 480, { alignVel: true });
      this.pChip  = new VoxelParticleLayer(this.scene, buildChipGeo(), solidMatteMat, 320, { castShadow: false });
      this.pStar  = new VoxelParticleLayer(this.scene, buildStarGeo(0.11), vcEmMat, 120);
      this.pRing  = new VoxelParticleLayer(this.scene, buildPixelRingGeo(0.24), solidEmMat, 60, { flat: true });
      // 7 層類別專屬體素粒子（晶刃 / 餘燼 / 冰晶雪花 / 毒泡水滴 / 切風飄帶 / 音符 / 符文方框）
      this.pShard   = new VoxelParticleLayer(this.scene, buildShardGeo(), solidEmMat, 280);
      this.pEmber   = new VoxelParticleLayer(this.scene, buildEmberGeo(), solidEmMat, 320);
      this.pCrystal = new VoxelParticleLayer(this.scene, buildCrystalGeo(), solidEmMat, 240);
      this.pDrop    = new VoxelParticleLayer(this.scene, buildDropGeo(), solidEmMat, 280);
      this.pRibbon  = new VoxelParticleLayer(this.scene, buildRibbonGeo(), solidEmMat, 280, { alignVel: true });
      this.pNote    = new VoxelParticleLayer(this.scene, buildNoteGeo(), solidEmMat, 140);
      this.pRuneBit = new VoxelParticleLayer(this.scene, buildRuneBitGeo(), solidEmMat, 280);

      // 實心幾何近戰刀光 / 突刺 / 閃電 / 光柱 / 法陣特效列表
      this.activeFx = [];
      this.slashGeo = buildSolidCrescentGeo(0.46, 1.0, Math.PI * 1.15, 0.14, 16);
      this.whipGeo = buildSolidCrescentGeo(0.75, 1.0, Math.PI * 1.45, 0.12, 20);
      this.coneGeo = new THREE.ConeGeometry(1, 1, 6, 1, false);
      this.coneGeo.rotateX(Math.PI / 2);
      this.beamGeo = new THREE.CylinderGeometry(1, 1, 32, 8, 1, true);
      this.runeGeo = buildPixelRingGeo(0.25);
      this.lobBombGeo = new THREE.BoxGeometry(0.45, 0.45, 0.45);
      this.fighterAnimState = new Map();
      this.dyingRigs = [];
      this.timeFreezeActive = false;
      this.animClock = 0;
      this.lastSnapTick = -1;
      this._seenObs = new Set();
      this._seenDev = new Set();
      this._seenTer = new Set();
      this._seenDrop = new Set();
      this._seenAir = new Set();
      this._seenMon = new Set();
      this._seenF = new Set();
      this._seenProj = new Set();

      this.floatingTexts = [];
      this.lastProcessedVfxId = 0;
      this.seenVfxIds = new Set();
      this.onShake = () => {}; // callback(amount, wx, wy)

      // 預熱 6 種元素地形貼圖與立體體素叢模板，戰鬥中零卡頓
      for (const tk of ["GRASS", "WATER", "FIRE", "ICE", "STEAM", "POISON_CLOUD"]) {
        getTerrainGroundTex(tk);
        getTerrainPropTemplate(tk);
      }
    }

    resize(w, h) {
      this.camera.aspect = w / Math.max(1, h);
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(w, h);
    }

    // 讓太陽陰影視錐跟著相機目標走並做 Texel Snapping（消除 500m 大地圖陰影糊與閃爍！）
    updateSunFollow(cx, cz) {
      const mapW = this.sun.shadow.mapSize.width || 2048.0;
      const texel = 128.0 / mapW;
      const sx = Math.round(cx / texel) * texel;
      const sz = Math.round(cz / texel) * texel;
      this.sun.target.position.set(sx, 0, sz);
      this.sun.position.set(sx + 56, 92, sz + 44);
      this.sky.position.set(cx, 0, cz);
      // 暫停或自由拖動鏡頭時即時更新視野剔除，確保遠方建築／高台／裝置立即顯示
      if (this._lastVisCx === undefined || Math.abs(cx - this._lastVisCx) > 12 || Math.abs(cz - this._lastVisCz) > 12) {
        this._lastVisCx = cx;
        this._lastVisCz = cz;
        const cullDist = 175;
        let csCount = 0;
        const csDum = this._tileDum;
        for (const m of this.obstacleMeshes.values()) {
          const vis = Math.abs(m.position.x - cx) <= cullDist && Math.abs(m.position.z - cz) <= cullDist;
          m.visible = vis;
          const ud = m.userData;
          if (vis && csCount < 256 && ud && ud.obsKind !== "BRIDGE" && ud.obsW) {
            csDum.position.set(m.position.x, 0.03, m.position.z);
            csDum.rotation.set(0, 0, 0);
            csDum.scale.set(ud.obsW * 1.24, 1, ud.obsD * 1.24);
            csDum.updateMatrix();
            this.contactShadowInst.setMatrixAt(csCount++, csDum.matrix);
          }
        }
        if (this.obstacleMeshes.size > 0) {
          this.contactShadowInst.count = csCount;
          this.contactShadowInst.instanceMatrix.needsUpdate = true;
        }
        for (const d of this.deviceMeshes.values()) {
          d.visible = Math.abs(d.position.x - cx) <= cullDist && Math.abs(d.position.z - cz) <= cullDist;
        }
      }
    }

    resetVisualEffects() {
      this.lastProcessedVfxId = 0;
      this.floatingTexts.length = 0;
      if (this.seenVfxIds) this.seenVfxIds.clear();
      this.pFlash.reset(); this.pFire.reset(); this.pSmoke.reset(); this.pPuff.reset();
      this.pSpark.reset(); this.pChip.reset(); this.pStar.reset(); this.pRing.reset();
      this.pShard.reset(); this.pEmber.reset(); this.pCrystal.reset(); this.pDrop.reset();
      this.pRibbon.reset(); this.pNote.reset(); this.pRuneBit.reset();
      clearActiveFx(this);
    }
    // 完整重置整局場景（供「重開(選海克斯)」安全呼叫，不卡死、無殘留！）
    resetMatch() {
      this.resetVisualEffects();
      this.staticBuilt = false;
      this._lastObsVer = -1;
      const protectedMats = new Set([sharedMatteMat, sharedEmissiveMat, sharedOutlineMat]);
      this.staticGroup.traverse(obj => {
        if (obj.userData && obj.userData._sharedTemplate) return;
        let p = obj.parent;
        while (p && p !== this.staticGroup) {
          if (p.userData && p.userData._sharedTemplate) return;
          p = p.parent;
        }
        if (obj.geometry) obj.geometry.dispose();
        if (obj.material) {
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          for (const m of mats) {
            if (m && !protectedMats.has(m) && !(m.userData && m.userData._sharedMat) && typeof m.dispose === "function") m.dispose();
          }
        }
      });
      this.staticGroup.clear();
      this.gridTiles.length = 0;
      if (this.terrainPool) this.terrainPool.clear();
      if (this.contactShadowInst) { this.contactShadowInst.count = 0; this.contactShadowInst.instanceMatrix.needsUpdate = true; }
      this.fighterMeshes.forEach(m => { this.dynamicGroup.remove(m); disposeRig(m); });
      this.fighterMeshes.clear();
      this.fighterAnimState.clear();
      for (const dr of this.dyingRigs) { this.dynamicGroup.remove(dr.rig); disposeRig(dr.rig); }
      this.dyingRigs.length = 0;
      this.monsterMeshes.forEach(m => { this.dynamicGroup.remove(m); disposeRig(m); });
      this.monsterMeshes.clear();
      this.terrainMeshes.forEach(m => { this.dynamicGroup.remove(m); disposeTerrainPatch(m); });
      this.terrainMeshes.clear();
      [this.obstacleMeshes, this.deviceMeshes, this.dropMeshes, this.projMeshes].forEach(map => {
        map.forEach(m => this.dynamicGroup.remove(m));
        map.clear();
      });
    }


    // ---- 委派至模組化 VFX / 地圖 / 動畫系統（維持 100% 公開 API 相容）----
    emitSparks(wx, wy, wz, count, hexColor, speed = 10) { return emitSparks(this, wx, wy, wz, count, hexColor, speed); }
    emitPuffs(wx, wy, wz, count, hexColor, spread = 1.2, size = 1.0, rise = 2.0) { return emitPuffs(this, wx, wy, wz, count, hexColor, spread, size, rise); }
    emitChips(wx, wy, wz, count, hexColor, speed = 7) { return emitChips(this, wx, wy, wz, count, hexColor, speed); }
    spawnSlashArc3D(wx, wy, wz, yaw, radius, colorHex, isHeavy = false, tilt = 0) { return spawnSlashArc3D(this, wx, wy, wz, yaw, radius, colorHex, isHeavy, tilt); }
    spawnThrustCone3D(wx, wy, wz, yaw, length, colorHex) { return spawnThrustCone3D(this, wx, wy, wz, yaw, length, colorHex); }
    spawnLightning3D(x1, y1, z1, x2, y2, z2, colorHex = 0xFACC15, thickness = 0.18, segs = 7) { return spawnLightning3D(this, x1, y1, z1, x2, y2, z2, colorHex, thickness, segs); }
    spawn3DBeam(wx, wz, radius, height, colorHex, life = 0.42) { return spawn3DBeam(this, wx, wz, radius, height, colorHex, life); }
    spawnWarningRune3D(wx, wz, radius, colorHex, life = 0.65) { return spawnWarningRune3D(this, wx, wz, radius, colorHex, life); }
    resetVfxCursor(st) { return resetVfxCursor(this, st); }
    processNewVfx(vfxList, suppressVfx = false) { return processNewVfx(this, vfxList, suppressVfx); }
    spawnElemReaction(v, wx, wy, wz, r) { return spawnElemReaction(this, v, wx, wy, wz, r); }
    updateVfx(dt) { return updateVfx(this, dt); }
    buildStaticArena(st) { return buildStaticArena(this, st); }

    // ---- 同步引擎狀態到 3D 場景 ----
    syncState(st, suppressVfx = false, dtScale = 1.0) {
      if (!this.staticBuilt) this.buildStaticArena(st);

      // 1. 縮圈格子狀態更新
      for (let r = 0; r < 5; r++) {
        for (let c = 0; c < 5; c++) {
          const status = st.grid_status[r][c];
          const tileObj = this.gridTiles[r][c];
          if (status === "DROPPED") {
            tileObj.mesh.visible = false;
            if (!tileObj.dropped && tileObj.baseInst) {
              tileObj.dropped = true;
              this._tileDum.position.set(tileObj.tx, -50, tileObj.tz);
              this._tileDum.scale.set(0, 0, 0);
              this._tileDum.updateMatrix();
              tileObj.baseInst.setMatrixAt(tileObj.baseIdx, this._tileDum.matrix);
              tileObj.baseInst.instanceMatrix.needsUpdate = true;
            }
          } else {
            tileObj.mesh.visible = true;
            if (tileObj.dropped && tileObj.baseInst) {
              tileObj.dropped = false;
              this._tileDum.position.set(tileObj.tx, -3.02, tileObj.tz);
              this._tileDum.scale.set(1, 1, 1);
              this._tileDum.updateMatrix();
              tileObj.baseInst.setMatrixAt(tileObj.baseIdx, this._tileDum.matrix);
              tileObj.baseInst.instanceMatrix.needsUpdate = true;
            }
            if (status === "WARNING") {
              const pulse = Math.sin(st.tick * 0.4) > 0;
              tileObj.topMat.emissive.setHex(pulse ? 0xDC2626 : 0x7F1D1D);
              tileObj.topMat.emissiveIntensity = pulse ? 0.55 : 0.25;
            } else {
              tileObj.topMat.emissive.setHex(0x000000);
              tileObj.topMat.emissiveIntensity = 0;
            }
          }
        }
      }

      this.timeFreezeActive = (st.time_freeze_ticks || 0) > 0;
      this.lastSnapTick = st.tick ?? 0;

      // 2. 建築物、立體高台、斜坡、天橋與障礙物（完全走 buildObstacleModel 註冊表 + 視野外剔除 + 單一接觸陰影池）
      const camCx = this.sun.target.position.x || (st.map_size || 500) * 0.5;
      const camCz = this.sun.target.position.z || (st.map_size || 500) * 0.5;
      const cullDist = 175;
      const seenObs = this._seenObs; seenObs.clear();
      let csCount = 0;
      const csDum = this._tileDum;
      if (st.obstacles) {
        const zones = st.grid_zones || st.zone_layout;
        const cellSz = st.cell_size || 100;
        let obsIdx = 0;
        for (const obs of st.obstacles) {
          seenObs.add(obs.id);
          let m = this.obstacleMeshes.get(obs.id);
          if (!m) {
            const zr = Math.max(0, Math.min(4, Math.floor(obs.y / cellSz)));
            const zc = Math.max(0, Math.min(4, Math.floor(obs.x / cellSz)));
            const obsZone = zones ? zones[zr][zc] : "SCRAPYARD";
            m = buildObstacleModel(obs, obsIdx, obsZone);
            m.position.set(obs.x, 0, obs.y);
            m.userData.obsKind = obs.kind;
            m.userData.obsW = obs.w;
            m.userData.obsD = obs.d;
            this.dynamicGroup.add(m);
            this.obstacleMeshes.set(obs.id, m);
          }
          const vis = Math.abs(obs.x - camCx) <= cullDist && Math.abs(obs.y - camCz) <= cullDist;
          m.visible = vis;
          if (vis && csCount < 256 && obs.kind !== "BRIDGE") {
            csDum.position.set(obs.x, 0.03, obs.y);
            csDum.rotation.set(0, 0, 0);
            csDum.scale.set(obs.w * 1.32, 1, obs.d * 1.32);
            csDum.updateMatrix();
            this.contactShadowInst.setMatrixAt(csCount++, csDum.matrix);
          }
          obsIdx++;
        }
      }
      this.contactShadowInst.count = csCount;
      this.contactShadowInst.instanceMatrix.needsUpdate = true;
      for (const [id, mesh] of this.obstacleMeshes) {
        if (!seenObs.has(id)) { this.dynamicGroup.remove(mesh); this.obstacleMeshes.delete(id); }
      }

      // 3. 場景互動裝置（完全走 buildDeviceModel 註冊表 + 視野距離剔除 + 冷卻狀態切換）
      const seenDev = this._seenDev; seenDev.clear();
      if (st.devices) {
        for (const dev of st.devices) {
          seenDev.add(dev.id);
          const cooling = (dev.cd || 0) > 0;
          let cur = this.deviceMeshes.get(dev.id);
          if (!cur || cur.userData.triggered !== dev.triggered || cur.userData.cooling !== cooling) {
            if (cur) this.dynamicGroup.remove(cur);
            cur = buildDeviceModel(dev.kind, dev.triggered, cooling);
            cur.position.set(dev.x, dev.elev_h || 0, dev.y);
            cur.userData.triggered = dev.triggered;
            cur.userData.cooling = cooling;
            this.dynamicGroup.add(cur);
            this.deviceMeshes.set(dev.id, cur);
          }
          const dVis = Math.abs(dev.x - camCx) <= cullDist && Math.abs(dev.y - camCz) <= cullDist;
          cur.visible = dVis;
          if (!dVis) continue;
          if (dev.kind === "CAR" && dev.triggered && Math.random() < 0.55) {
            this.pFire.emit({
              x: dev.x + (Math.random() - 0.5) * 1.2, y: 1.1, z: dev.y + (Math.random() - 0.5) * 1.2,
              vx: (Math.random() - 0.5) * 1.5, vy: 2.8, vz: (Math.random() - 0.5) * 1.5,
              drag: 2.0, rise: 1.2, life: 0.32, s0: 0.8, s1: 0.2, pop: 0.03,
            });
            this.pSmoke.emit({
              x: dev.x, y: 1.3, z: dev.y,
              vx: (Math.random() - 0.5) * 0.8, vy: 1.8, vz: (Math.random() - 0.5) * 0.8,
              drag: 1.5, rise: 1.4, life: 0.65, s0: 0.7, s1: 1.2, pop: 0.08,
            });
          } else if (dev.kind === "HEAL_BEACON" && !cooling && Math.random() < 0.14) {
            this.pSpark.emit({
              x: dev.x + (Math.random() - 0.5) * 0.9, y: 0.9, z: dev.y + (Math.random() - 0.5) * 0.9,
              vx: 0, vy: 1.8, vz: 0, g: 0, drag: 1.2, life: 0.45, s0: 0.45, s1: 0.1, color: 0x4ADE80, pop: 0.02,
            });
          } else if (dev.kind === "JUMP_PAD" && !cooling && Math.random() < 0.12) {
            this.pRing.emit({
              x: dev.x, y: 0.45, z: dev.y, life: 0.55, s0: 0.35, s1: 1.1, color: 0x22D3EE, pop: 0.03,
            });
          } else if (dev.kind === "STEAM_VENT" && !cooling && Math.random() < 0.16) {
            this.pPuff.emit({
              x: dev.x + (Math.random() - 0.5) * 0.6, y: 0.45, z: dev.y + (Math.random() - 0.5) * 0.6,
              vx: 0, vy: 1.6, vz: 0, drag: 1.4, rise: 1.0, life: 0.65, s0: 0.5, s1: 0.95, color: 0xE2E8F0, pop: 0.05,
            });
          }
        }
      }
      for (const [id, mesh] of this.deviceMeshes) {
        if (!seenDev.has(id)) { this.dynamicGroup.remove(mesh); this.deviceMeshes.delete(id); }
      }

      // 4. 動態地形（全場 InstancedMesh 批次池：345+ Draw Calls → 最多 12 Draw Calls！）
      this.terrainPool.sync(st.terrains, camCx, camCz, cullDist, st.tick || 0);
      if (st.terrains) {
        for (const t of st.terrains) {
          if (Math.abs(t.x - camCx) > cullDist || Math.abs(t.y - camCz) > cullDist) continue;
          const areaFactor = Math.min(4, Math.max(1, Math.round((t.r || 4) / 4.2)));
          if (t.kind === "FIRE") {
            for (let k = 0; k < areaFactor; k++) {
              if (Math.random() < 0.55) {
                const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.85;
                this.pFire.emit({
                  x: t.x + Math.cos(a) * rr, y: 0.45 + Math.random() * 0.6, z: t.y + Math.sin(a) * rr,
                  vx: (Math.random() - 0.5) * 1.4, vy: 2.8 + Math.random() * 2.2, vz: (Math.random() - 0.5) * 1.4,
                  drag: 1.8, rise: 1.2, life: 0.48 + Math.random() * 0.2, s0: 0.95 + Math.random() * 0.45, s1: 0.25, pop: 0.04,
                });
              }
            }
            if (Math.random() < 0.24 * areaFactor) {
              const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.75;
              this.pSmoke.emit({
                x: t.x + Math.cos(a) * rr, y: 1.4, z: t.y + Math.sin(a) * rr,
                vx: (Math.random() - 0.5) * 0.7, vy: 1.8, vz: (Math.random() - 0.5) * 0.7,
                drag: 1.4, rise: 1.3, life: 0.9, s0: 0.65, s1: 1.25, pop: 0.1,
              });
            }
          } else if (t.kind === "WATER" && Math.random() < 0.10 * areaFactor) {
            const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.72;
            this.pRing.emit({
              x: t.x + Math.cos(a) * rr, y: 0.14, z: t.y + Math.sin(a) * rr,
              life: 0.7, s0: 0.15, s1: 0.9, color: 0xE0F2FE, pop: 0.04,
            });
          } else if (t.kind === "ICE" && Math.random() < 0.16 * areaFactor) {
            const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.78;
            this.pSpark.emit({
              x: t.x + Math.cos(a) * rr, y: 0.45, z: t.y + Math.sin(a) * rr,
              vx: 0, vy: 1.6, vz: 0, g: 0, drag: 1.5, life: 0.35, s0: 0.65, s1: 0.12, color: 0xFFFFFF, pop: 0.03,
            });
          } else if (t.kind === "STEAM" && Math.random() < 0.40 * areaFactor) {
            const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.82;
            this.pPuff.emit({
              x: t.x + Math.cos(a) * rr, y: 0.8 + Math.random() * 1.2, z: t.y + Math.sin(a) * rr,
              vx: (Math.random() - 0.5) * 1.0, vy: 1.3, vz: (Math.random() - 0.5) * 1.0,
              drag: 1.5, rise: 1.2, life: 1.0, s0: 1.25, s1: 2.1, color: 0xF8FAFC, pop: 0.12,
            });
          } else if (t.kind === "POISON_CLOUD" && Math.random() < 0.34 * areaFactor) {
            const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.78;
            this.pDrop.emit({
              x: t.x + Math.cos(a) * rr, y: 0.4, z: t.y + Math.sin(a) * rr,
              vx: (Math.random() - 0.5) * 0.7, vy: 1.4, vz: (Math.random() - 0.5) * 0.7,
              drag: 1.4, rise: 1.0, life: 0.85, s0: 0.75, s1: 1.15,
              color: Math.random() < 0.55 ? 0x4ADE80 : 0xA855F7, pop: 0.06, sy: 3.0,
            });
          }
        }
      }

      // 5. 掉落物與空投
      const seenDrop = this._seenDrop; seenDrop.clear();
      for (const d of st.drops) {
        seenDrop.add(d.id);
        if (!this.dropMeshes.has(d.id)) {
          const m = buildLootDropModel(d.kind);
          this.dynamicGroup.add(m);
          this.dropMeshes.set(d.id, m);
        }
        const m = this.dropMeshes.get(d.id);
        m.position.set(d.x, 0.25 + Math.sin(st.tick * 0.18 + d.x) * 0.16, d.y);
        m.rotation.y = st.tick * 0.08;
      }
      for (const [id, mesh] of this.dropMeshes) {
        if (!seenDrop.has(id)) { this.dynamicGroup.remove(mesh); this.dropMeshes.delete(id); }
      }

      const seenAir = this._seenAir; seenAir.clear();
      for (const a of st.airdrops) {
        seenAir.add(a.id);
        const cur = this.airdropMeshes.get(a.id);
        if (!cur || cur.userData.landed !== a.landed) {
          if (cur) this.dynamicGroup.remove(cur);
          const m = buildAirdropModel(a.landed);
          m.userData.landed = a.landed;
          this.dynamicGroup.add(m);
          this.airdropMeshes.set(a.id, m);
        }
        const m = this.airdropMeshes.get(a.id);
        const yPos = a.landed ? 0 : Math.max(0, a.eta * 0.18);
        m.position.set(a.x, yPos, a.y);
      }
      for (const [id, mesh] of this.airdropMeshes) {
        if (!seenAir.has(id)) { this.dynamicGroup.remove(mesh); this.airdropMeshes.delete(id); }
      }

      // 6. 怪物（資料同步 + 狀態紀錄；實際位移/旋轉/骨骼動作由 60fps updateAnimations(dt) 驅動）
      const seenMon = this._seenMon; seenMon.clear();
      for (const m of st.monsters) {
        seenMon.add(m.id);
        if (!this.monsterMeshes.has(m.id)) {
          const rig = buildMonsterRig(m);
          this.dynamicGroup.add(rig);
          this.monsterMeshes.set(m.id, rig);
        }
        const rig = this.monsterMeshes.get(m.id);
        const ud = rig.userData;
        if (m.hp < ud.prevHp) ud.hitFlash = 1.0;
        ud.prevHp = m.hp;
        ud.prevX = ud.targetX; ud.prevY = ud.targetY;
        ud.targetX = m.x; ud.targetY = m.y;
        if (Math.hypot(m.x - ud.visualX, m.y - ud.visualY) > 12.0) {
          ud.visualX = m.x; ud.visualY = m.y;
        }
        if (m.facing_x !== undefined && m.facing_y !== undefined) {
          ud.targetYaw = Math.atan2(m.facing_x, m.facing_y) + Math.PI;
        }
        ud.lastSnap = m;
        ud.animTime = 0;

        const mSts = m.statuses || [];
        if (mSts.includes("SLEEP") && Math.random() < 0.14) {
          this.pNote.emit({
            x: ud.visualX + (Math.random() - 0.5) * 0.4, y: 2.2, z: ud.visualY + (Math.random() - 0.5) * 0.4,
            vx: 0, vy: 0.85, vz: 0, drag: 1.0, rise: 0.9, life: 0.75, s0: 0.75, s1: 0.45, color: 0xDDD6FE, pop: 0.05, sy: 2.2,
          });
        }
      }
      for (const [id, mesh] of this.monsterMeshes) {
        if (!seenMon.has(id)) {
          this.emitChips(mesh.position.x, mesh.position.z, 0.8, 10, [0x94A3B8, 0xF97316, 0x475569], 6.5);
          this.dyingRigs.push({ rig: mesh, age: 0, life: 0.45, baseY: mesh.position.y });
          this.monsterMeshes.delete(id);
        }
      }

      // 7. 參戰者（保留跨重建動畫狀態 + 隱藏不可見/潛行目標不堆疊於原點 + 60fps 目標同步）
      const seenF = this._seenF; seenF.clear();
      st.fighters.forEach((f, idx) => {
        if (f.form === "ELIMINATED") {
          const oldRig = this.fighterMeshes.get(f.id);
          if (oldRig) {
            this.emitChips(oldRig.position.x, oldRig.position.z, oldRig.position.y + 0.9, 14, [0xEF4444, 0xFACC15, 0xCBD5E1], 8.0);
            this.dyingRigs.push({ rig: oldRig, age: 0, life: 0.55, baseY: oldRig.position.y });
            this.fighterMeshes.delete(f.id);
          }
          this.fighterAnimState.delete(f.id);
          return;
        }
        if (f.visible === false) {
          const oldRig = this.fighterMeshes.get(f.id);
          if (oldRig) { oldRig.visible = false; }
          return;
        }
        seenF.add(f.id);
        const armorList = f.armor_ids || f.armors || [];
        const sig = `${f.form}|${f.special_form ? 1 : 0}|${f.power_id || ""}|${armorList.join(",")}`;
        let animSt = this.fighterAnimState.get(f.id);
        if (!animSt) {
          animSt = {
            visualX: f.x, visualY: f.y,
            visualYaw: Math.atan2(f.facing_x || 0, f.facing_y || 1) + Math.PI,
            visualElev: f.elev ?? (f.standing_elev || 0),
            visualAlpha: f.stealthed ? 0.28 : 1.0,
            moveBlend: 0, leanPitch: 0, bankRoll: 0, walkPhase: 0, wingAirBlend: 0,
            jumpSquash: 0, wasAirborne: false, prevZ: f.z_layer || 0, prevEnergy: f.energy,
            hitFlash: 0, knockTiltX: 0, knockTiltZ: 0, transformPop: 0, blinkPop: 0,
            prevForm: f.form, prevSpecial: Boolean(f.special_form), prevDashKind: "DASH",
          };
          this.fighterAnimState.set(f.id, animSt);
        }
        let rig = this.fighterMeshes.get(f.id);
        if (!rig || rig.userData.sig !== sig) {
          if (rig) { this.dynamicGroup.remove(rig); disposeRig(rig); }
          rig = buildFighterRig(f, idx);
          this.dynamicGroup.add(rig);
          this.fighterMeshes.set(f.id, rig);
          if (animSt.prevForm !== f.form || animSt.prevSpecial !== Boolean(f.special_form)) {
            animSt.transformPop = 1.0;
            animSt.prevForm = f.form;
            animSt.prevSpecial = Boolean(f.special_form);
          }
        }
        rig.visible = true;
        const ud = rig.userData;
        ud.anim = animSt;
        ud.idx = idx;
        ud.lastSnap = f;
        ud.tickAge = 0;

        // 瞬移(BLINK) vs 衝刺(DASH)分離：瞬移為空間折躍消失→閃現彈出，衝刺為高速前傾滑行
        const isBlinkNow = (f.dash_anim_ticks || 0) > 0 && f.dash_kind === "BLINK";
        const distJump = Math.hypot(f.x - animSt.visualX, f.y - animSt.visualY);
        if (isBlinkNow && distJump > 0.8) {
          this.pRing.emit({ x: animSt.visualX, y: (f.standing_elev || 0) + 0.25, z: animSt.visualY, life: 0.28, s0: 0.9, s1: 0.2, color: 0x67E8F9, pop: 0.02 });
          this.emitSparks(animSt.visualX, animSt.visualY, (f.standing_elev || 0) + 0.9, 6, 0x818CF8, 9);
          animSt.visualX = f.x;
          animSt.visualY = f.y;
          animSt.blinkPop = 1.0;
          this.pRing.emit({ x: f.x, y: (f.standing_elev || 0) + 0.25, z: f.y, life: 0.30, s0: 0.2, s1: 1.3, color: 0x67E8F9, pop: 0.02 });
          this.emitSparks(f.x, f.y, (f.standing_elev || 0) + 0.9, 8, 0x67E8F9, 10);
        } else if (distJump > 18.0 && !(f.dash_anim_ticks > 0)) {
          animSt.visualX = f.x;
          animSt.visualY = f.y;
        }
        const groundElev = f.standing_elev || 0.0;
        const prevZ = animSt.prevZ ?? 0;
        if (prevZ === 0 && f.z_layer === 1) {
          animSt.jumpSquash = 0.28;
          this.pRing.emit({ x: f.x, y: groundElev + 0.14, z: f.y, life: 0.36, s0: 0.35, s1: 1.5, color: 0xE0F2FE, pop: 0.02 });
          this.emitPuffs(f.x, f.y, groundElev + 0.2, 6, 0xE2E8F0, 0.7, 3.2, 0.75);
        }
        animSt.prevZ = f.z_layer || 0;

        // 受擊檢測（使用後端 hit_react_ticks + 實際受擊方向向量，移除不存在的 f.hp）
        if ((f.hit_react_ticks || 0) >= 5 || f.energy < animSt.prevEnergy - 2.0) {
          animSt.hitFlash = 1.0;
          const yaw = animSt.visualYaw;
          const hx = f.hit_dir_x ?? -f.facing_x;
          const hy = f.hit_dir_y ?? -f.facing_y;
          const forwardDot = -(hx * Math.sin(yaw) + hy * Math.cos(yaw));
          const sideDot = (hx * Math.cos(yaw) - hy * Math.sin(yaw));
          animSt.knockTiltX = -0.28 * (0.5 + 0.5 * Math.abs(forwardDot));
          animSt.knockTiltZ = 0.22 * sideDot;
        }
        animSt.prevEnergy = f.energy;
      });
      for (const [id, rig] of this.fighterMeshes) {
        if (!seenF.has(id)) {
          const fObj = st.fighters.find(x => x.id === id);
          if (!fObj || fObj.form === "ELIMINATED") {
            this.dynamicGroup.remove(rig); disposeRig(rig); this.fighterMeshes.delete(id);
          }
        }
      }

      // 8. 0.05m 精細體素投射物（目標同步，由 updateAnimations 做 60fps 外插）
      const seenProj = this._seenProj; seenProj.clear();
      for (const p of st.projectiles) {
        seenProj.add(p.id);
        const wz = (p.elev != null && p.elev > 0.05) ? p.elev : ((p.z === 1 ? 4.8 : 0) + 1.15);
        if (!this.projMeshes.has(p.id)) {
          const m = getProjectileMesh(p.style || "SHOOT", p.element);
          m.userData.style = p.style || "SHOOT";
          m.userData.element = p.element;
          m.userData.lastX = p.x; m.userData.lastY = p.y; m.userData.lastZ = wz;
          m.userData.spawnAge = 0;
          m.position.set(p.x, wz, p.y);
          m.scale.setScalar(0.3);
          this.dynamicGroup.add(m);
          this.projMeshes.set(p.id, m);
        }
        const m = this.projMeshes.get(p.id);
        const vx = p.vx ?? (p.x - m.userData.lastX);
        const vy = p.vy ?? (p.y - m.userData.lastY);
        const vz = p.vz ?? (wz - m.userData.lastZ);
        const horiz = Math.hypot(vx, vy);
        m.userData.vx = vx;
        m.userData.vy = vy;
        m.userData.vz = vz;
        m.userData.targetX = p.x;
        m.userData.targetY = p.y;
        m.userData.targetZ = wz;
        if (horiz > 0.001) {
          m.rotation.y = Math.atan2(vx, vy);
          m.rotation.x = -Math.atan2(vz, horiz);
        }
        m.userData.lastX = p.x; m.userData.lastY = p.y; m.userData.lastZ = wz;

        const pal = elementColors(p.element);
        if (p.style === "FLAME" || p.style === "CANNON") {
          this.pFire.emit({
            x: p.x + (Math.random() - 0.5) * 0.45, y: wz + (Math.random() - 0.5) * 0.35, z: p.y + (Math.random() - 0.5) * 0.45,
            vx: -vx * 0.15, vy: 0.9, vz: -vy * 0.15, drag: 3.0, rise: 0.9, life: 0.32, s0: 1.35, s1: 0.35, pop: 0.03,
          });
          if (Math.random() < 0.7) {
            this.pSmoke.emit({
              x: p.x, y: wz, z: p.y, vx: 0, vy: 0.7, vz: 0, drag: 2.0, rise: 1.1, life: 0.62, s0: 0.85, s1: 1.35, pop: 0.06,
            });
          }
        } else if (Math.random() < 0.85) {
          const trailLayer = p.element === "FIRE" || p.style === "CANNON" ? this.pEmber
            : (p.element === "ICE" ? this.pCrystal
            : (p.element === "WATER" ? this.pDrop
            : (p.element === "WIND" || p.style === "WAVE" ? this.pRibbon : this.pShard)));
          trailLayer.emit({
            x: p.x + (Math.random() - 0.5) * 0.22, y: wz, z: p.y + (Math.random() - 0.5) * 0.22,
            vx: -vx * 0.10, vy: 0.35, vz: -vy * 0.10, drag: 2.8, life: 0.24, s0: p.style === "KI_BLAST" ? 1.15 : 0.72, s1: 0.22, color: pal.main, pop: 0.025,
            sx: 4, sy: 5,
          });
        }
      }
      for (const [id, m] of this.projMeshes) {
        if (!seenProj.has(id)) {
          if (!suppressVfx && m.userData.lastX !== undefined) {
            const pal = elementColors(m.userData.element);
            const heavy = m.userData.style === "CANNON" || m.userData.style === "FLAME" || m.userData.style === "KI_BLAST";
            this.pStar.emit({ x: m.userData.lastX, y: m.userData.lastZ, z: m.userData.lastY, life: 0.18, s0: heavy ? 2.1 : 1.2, s1: heavy ? 3.5 : 2.1, pop: 0.02 });
            this.emitSparks(m.userData.lastX, m.userData.lastY, m.userData.lastZ, heavy ? 12 : 6, pal.main, heavy ? 12 : 8);
            if (heavy) this.emitPuffs(m.userData.lastX, m.userData.lastY, m.userData.lastZ, 6, 0x77717C, 1.0, 3.6, 1.2);
          }
          this.dynamicGroup.remove(m);
          this.projMeshes.delete(id);
        }
      }

      this.processNewVfx(st.vfx, suppressVfx);
    }

    getInterpolatedEntityPos(kind, id) {
      if (kind === "fighter") {
        const st = this.fighterAnimState.get(id);
        if (st) return { x: st.visualX, y: st.visualY, elev: st.visualElev, yaw: st.visualYaw };
      } else if (kind === "monster") {
        const rig = this.monsterMeshes.get(id);
        if (rig) return { x: rig.userData.visualX, y: rig.userData.visualY, elev: 0, yaw: rig.userData.visualYaw };
      }
      return null;
    }


    updateAnimations(dt) { return updateAnimations(this, dt); }

    render() {
      this.renderer.render(this.scene, this.camera);
    }
  }

  // 匯出全部微體素建構器供 showcase.html 與除錯工具直接呼叫
  ArtEngine.builders = {
    buildBuildingModel,
    buildTreeModel,
    buildCrateOrRockModel,
    buildDeviceModel,
    buildTerrainPatchModel,
    buildVendingMachineModel,
    buildAirdropModel,
    buildLootDropModel,
    buildFighterRig,
    buildMonsterRig,
    getProjectileMesh,
    getZoneTexture,
  };

  // 匯出統一模組擴充標準（新增角色形態／武器／怪物／招式／元素反應皆可單點註冊）
  ArtEngine.registry = VfxRegistry;
  ArtEngine.registerSkillVfx = registerSkillVfx;
  ArtEngine.registerReactionVfx = registerReactionVfx;
  ArtEngine.registerElementVfx = registerElementVfx;
  ArtEngine.registerTransformVfx = registerTransformVfx;
  ArtEngine.registerPowerStyle = registerPowerStyle;
  ArtEngine.registerWeaponModel = registerWeaponModel;
  ArtEngine.registerMonsterModel = registerMonsterModel;
  ArtEngine.registerFighterPalette = registerFighterPalette;
  ArtEngine.registerBackModel = registerBackModel;
  ArtEngine.registerCrestModel = registerCrestModel;
  ArtEngine.registerAnimStyle = registerAnimStyle;
  ArtEngine.registerPendingPose = registerPendingPose;
  ArtEngine.registerObstacleModel = registerObstacleModel;
  ArtEngine.registerDeviceModel = registerDeviceModel;
  ArtEngine.registerZoneStyle = registerZoneStyle;

  global.ArtEngine = ArtEngine;
  global.elementCssV2 = (e) => elementColors(e).css;
})(window);

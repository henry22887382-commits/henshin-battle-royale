// ============================================================================
// web/art/map_builder.js — 天空穹頂、區域地面貼圖、動態元素地形與靜態 5x5 地圖建構
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    voxHash, VoxelMeshBuilder, elementColors,
    buildVendingMachineModel,
  } = Art;

  // ============================================================================
  // 2. 舞台天空穹頂 + 明亮通透區域地面貼圖（對齊 battle_looks.py 配色美學）
  // ============================================================================
  function createSkyDome() {
    const mat = new THREE.ShaderMaterial({
      uniforms: {
        uHorizon: { value: new THREE.Color(0xcde7fc) },
        uMid:     { value: new THREE.Color(0x88c7f7) },
        uTop:     { value: new THREE.Color(0x4b93df) },
        uSunDir:  { value: new THREE.Vector3(0.52, 0.68, 0.51).normalize() },
        uSunCol:  { value: new THREE.Color(0xfff5d6) },
      },
      vertexShader: `
        varying vec3 vDir;
        void main() {
          vDir = normalize(position);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform vec3 uHorizon, uMid, uTop, uSunDir, uSunCol;
        varying vec3 vDir;
        void main() {
          float h = clamp(vDir.y, 0.0, 1.0);
          vec3 c = mix(uHorizon, uMid, smoothstep(0.0, 0.24, h));
          c = mix(c, uTop, smoothstep(0.18, 0.72, h));
          float sun = pow(max(0.0, dot(normalize(vDir), uSunDir)), 24.0);
          c = mix(c, uSunCol, sun * 0.65);
          gl_FragColor = vec4(c, 1.0);
        }
      `,
      side: THREE.BackSide,
      depthWrite: false,
      fog: false,
    });
    const sky = new THREE.Mesh(new THREE.SphereGeometry(520, 32, 20), mat);
    sky.renderOrder = -10;
    return sky;
  }

  const zoneTexCache = new Map();
  function getZoneTexture(zone) {
    if (zoneTexCache.has(zone)) return zoneTexCache.get(zone);
    const cv = document.createElement("canvas");
    cv.width = 256; cv.height = 256;
    const g = cv.getContext("2d");

    if (zone === "CITY") {
      // 明亮微縮城市地磚 + 乾淨柏油十字路 + 斑馬線 + 黃虛線
      g.fillStyle = "#DDD2BC"; // 暖淺石材人行道
      g.fillRect(0, 0, 256, 256);
      // 人行道拼磚細節
      g.fillStyle = "#D2C4AA";
      for (let i = 0; i < 256; i += 16) {
        g.fillRect(i, 0, 1, 256);
        g.fillRect(0, i, 256, 1);
      }
      g.fillStyle = "#48515E"; // 乾淨中灰柏油路
      g.fillRect(0, 92, 256, 72);
      g.fillRect(92, 0, 72, 256);
      // 路緣石亮線
      g.fillStyle = "#EAE2D2";
      g.fillRect(0, 88, 92, 4); g.fillRect(164, 88, 92, 4);
      g.fillRect(0, 164, 92, 4); g.fillRect(164, 164, 92, 4);
      g.fillRect(88, 0, 4, 92); g.fillRect(88, 164, 4, 92);
      g.fillRect(164, 0, 4, 92); g.fillRect(164, 164, 4, 92);
      // 黃色車道虛線
      g.fillStyle = "#FACC15";
      for (let i = 6; i < 250; i += 20) {
        if (i < 82 || i > 166) {
          g.fillRect(i, 126, 11, 4);
          g.fillRect(126, i, 4, 11);
        }
      }
      // 白斑馬線
      g.fillStyle = "#F5F2EB";
      for (let i = 98; i < 158; i += 12) {
        g.fillRect(76, i, 12, 7);
        g.fillRect(168, i, 12, 7);
        g.fillRect(i, 76, 7, 12);
        g.fillRect(i, 168, 7, 12);
      }
    } else if (zone === "CONTEST") {
      // 交戰區：深灰戰術角鬥石板 + 鮮明橘紅戰區圓環與四角警示標線
      g.fillStyle = "#525866";
      g.fillRect(0, 0, 256, 256);
      g.fillStyle = "#444A57";
      for (let x = 0; x < 256; x += 32) {
        for (let y = 0; y < 256; y += 32) {
          if (((x + y) / 32) % 2 === 0) g.fillRect(x, y, 32, 32);
        }
      }
      g.strokeStyle = "#F97316";
      g.lineWidth = 6;
      g.beginPath(); g.arc(128, 128, 72, 0, Math.PI * 2); g.stroke();
      g.strokeStyle = "#FB923C";
      g.lineWidth = 4;
      g.strokeRect(20, 20, 216, 216);
    } else if (zone === "FOREST") {
      // 山間草甸鮮明三色草地 + 暖土小徑
      g.fillStyle = "#7AB04F";
      g.fillRect(0, 0, 256, 256);
      const greens = ["#6EA548", "#88BC5A", "#9DCA6C"];
      for (let i = 0; i < 220; i++) {
        g.fillStyle = greens[i % 3];
        g.fillRect((i * 37) % 248, (i * 53) % 248, 8, 8);
      }
      // 十字暖色泥土小徑
      g.fillStyle = "#D4AE78";
      g.fillRect(112, 0, 32, 256);
      g.fillRect(0, 112, 256, 32);
      g.fillStyle = "#C49A62";
      g.fillRect(112, 0, 4, 256); g.fillRect(140, 0, 4, 256);
      g.fillRect(0, 112, 256, 4); g.fillRect(0, 140, 256, 4);
      // 隨機小花點綴
      const flowers = ["#FFFFFF", "#FFE27A", "#FF9C8A"];
      for (let i = 0; i < 36; i++) {
        const fx = (i * 71 + 19) % 244, fy = (i * 43 + 11) % 244;
        if (Math.abs(fx - 128) < 22 || Math.abs(fy - 128) < 22) continue;
        g.fillStyle = flowers[i % 3];
        g.fillRect(fx, fy, 4, 4);
      }
    } else if (zone === "WETLAND") {
      // 明亮沙岸 + 淺灘青綠 + 碧藍水面 + 暖木棧橋
      g.fillStyle = "#DEC288";
      g.fillRect(0, 0, 256, 256);
      g.fillStyle = "#7CD8D4"; // 淺灘
      g.fillRect(28, 28, 200, 200);
      g.fillStyle = "#48AEE0"; // 湖水
      g.fillRect(46, 46, 164, 164);
      g.fillStyle = "#76C8EC"; // 像素水波亮條
      for (let i = 0; i < 28; i++) {
        g.fillRect(54 + (i * 47) % 132, 54 + (i * 31) % 140, 18, 4);
      }
      // 十字暖木棧道
      g.fillStyle = "#B88450";
      g.fillRect(114, 0, 28, 256);
      g.fillRect(0, 114, 256, 28);
      g.fillStyle = "#966638";
      for (let i = 0; i < 256; i += 10) {
        g.fillRect(114, i, 28, 2);
        g.fillRect(i, 114, 2, 28);
      }
    } else if (zone === "SCRAPYARD") {
      // 紅岩工業場地 + 警示斜紋線
      g.fillStyle = "#D49A6E";
      g.fillRect(0, 0, 256, 256);
      const sands = ["#C88A5E", "#E0AA7C", "#B87A54"];
      for (let i = 0; i < 160; i++) {
        g.fillStyle = sands[i % 3];
        g.fillRect((i * 41) % 246, (i * 29) % 246, 10, 10);
      }
      g.strokeStyle = "#8C624A";
      g.lineWidth = 4;
      g.strokeRect(10, 10, 236, 236);
      // 角落黃黑工業斑馬框
      g.fillStyle = "#FACC15";
      g.fillRect(16, 16, 28, 8); g.fillRect(212, 232, 28, 8);
    } else if (zone === "HIGHGROUND") {
      // 淺灰藍石造台地 + 幾何拼紋
      g.fillStyle = "#B8C4D4";
      g.fillRect(0, 0, 256, 256);
      g.fillStyle = "#CFD9E6";
      g.fillRect(22, 22, 212, 212);
      g.fillStyle = "#DCE4F0";
      g.fillRect(42, 42, 172, 172);
      g.strokeStyle = "#8C9BB0";
      g.lineWidth = 3;
      for (let i = 42; i <= 214; i += 28) {
        g.beginPath(); g.moveTo(i, 42); g.lineTo(i, 214); g.stroke();
        g.beginPath(); g.moveTo(42, i); g.lineTo(214, i); g.stroke();
      }
    } else {
      // BOSS_PLAZA：古垣大理石神殿廣場 + 紫金法陣
      g.fillStyle = "#E4DAC2";
      g.fillRect(0, 0, 256, 256);
      g.fillStyle = "#D6C8AC";
      for (let x = 0; x < 256; x += 32) {
        for (let y = 0; y < 256; y += 32) {
          if (((x + y) / 32) % 2 === 0) g.fillRect(x, y, 32, 32);
        }
      }
      g.strokeStyle = "#8B5CF6";
      g.lineWidth = 6;
      g.strokeRect(14, 14, 228, 228);
      g.beginPath(); g.arc(128, 128, 76, 0, Math.PI * 2); g.stroke();
      g.strokeStyle = "#F59E0B";
      g.lineWidth = 4;
      g.beginPath(); g.arc(128, 128, 52, 0, Math.PI * 2); g.stroke();
    }

    const tex = new THREE.CanvasTexture(cv);
    if ("SRGBColorSpace" in THREE) tex.colorSpace = THREE.SRGBColorSpace;
    else if ("sRGBEncoding" in THREE) tex.encoding = THREE.sRGBEncoding;
    tex.anisotropy = 8;
    tex.magFilter = THREE.NearestFilter; // 保留俐落像素感
    zoneTexCache.set(zone, tex);
    return tex;
  }


  // 6 種元素動態地形：有機不規則鋸齒像素輪廓平面（告別硬切正圓與花格子！）+ 1:1 真實比例立體體素叢
  const terrainDiscGeo = new THREE.PlaneGeometry(2.0, 2.0);
  terrainDiscGeo.rotateX(-Math.PI / 2);
  const terrainTexCache = new Map();
  function getTerrainGroundTex(kind) {
    if (terrainTexCache.has(kind)) return terrainTexCache.get(kind);
    const cv = document.createElement("canvas");
    cv.width = 96; cv.height = 96;
    const g = cv.getContext("2d");
    g.clearRect(0, 0, 96, 96);

    const cx = 48, cy = 48, cell = 3;
    for (let py = 0; py < 96; py += cell) {
      for (let px = 0; px < 96; px += cell) {
        const dx = (px + cell * 0.5 - cx) / 44;
        const dy = (py + cell * 0.5 - cy) / 44;
        const ang = Math.atan2(dy, dx);
        // 有機不規則像素邊緣（自然起伏，不再是死板正圓！）
        const edgeJitter = 0.84 + Math.sin(ang * 3 + 0.7) * 0.08 + Math.cos(ang * 5 - 1.2) * 0.06;
        const dist = Math.hypot(dx, dy);
        if (dist > edgeJitter) continue;
        const n = voxHash(px, 0, py, 71);
        const isRim = dist > edgeJitter - 0.13;

        if (kind === "WATER") {
          // 清澈乾淨的淺岸→深水藍（告別雜亂方格噪點！）
          if (isRim) g.fillStyle = "rgba(186, 230, 253, 0.75)";
          else if (dist > edgeJitter - 0.28) g.fillStyle = "rgba(56, 189, 248, 0.82)";
          else g.fillStyle = (n > 0.86 ? "rgba(125, 211, 252, 0.88)" : "rgba(14, 165, 233, 0.86)");
          g.fillRect(px, py, cell, cell);
        } else if (kind === "GRASS") {
          if (isRim) g.fillStyle = n > 0.45 ? "#4D9A4E" : "#65C157";
          else g.fillStyle = n > 0.7 ? "#4D9A4E" : (n > 0.25 ? "#3F8F44" : "#357A39");
          g.fillRect(px, py, cell, cell);
        } else if (kind === "FIRE") {
          if (isRim) g.fillStyle = "rgba(41, 37, 36, 0.88)";
          else if (dist < 0.45 || n > 0.78) g.fillStyle = n > 0.88 ? "#F97316" : "#9A3412";
          else g.fillStyle = "#292524";
          g.fillRect(px, py, cell, cell);
        } else if (kind === "ICE") {
          if (isRim) g.fillStyle = "rgba(224, 242, 254, 0.85)";
          else g.fillStyle = n > 0.75 ? "#BAE6FD" : "#67E8F9";
          g.fillRect(px, py, cell, cell);
        } else if (kind === "POISON_CLOUD") {
          if (isRim) g.fillStyle = "rgba(88, 28, 135, 0.75)";
          else g.fillStyle = n > 0.82 ? "#84CC16" : (n > 0.35 ? "#581C87" : "#3B0764");
          g.fillRect(px, py, cell, cell);
        }
      }
    }
    if (kind === "WATER") {
      // 柔和白色像素水波細線
      g.fillStyle = "rgba(240, 249, 255, 0.72)";
      for (const [wx, wy, ww] of [[24, 30, 12], [54, 42, 15], [33, 60, 12], [45, 24, 9], [27, 48, 9]]) {
        g.fillRect(wx, wy, ww, 3);
      }
    } else if (kind === "ICE") {
      g.strokeStyle = "rgba(255,255,255,0.85)"; g.lineWidth = 2;
      g.beginPath(); g.moveTo(22, 26); g.lineTo(48, 46); g.lineTo(72, 34); g.moveTo(30, 68); g.lineTo(56, 48); g.stroke();
    }
    const tex = new THREE.CanvasTexture(cv);
    tex.magFilter = THREE.NearestFilter;
    tex.minFilter = THREE.NearestFilter;
    if (THREE.SRGBColorSpace) tex.colorSpace = THREE.SRGBColorSpace;
    terrainTexCache.set(kind, tex);
    return tex;
  }

  // 真實 1:1 世界比例立體體素元素叢（全部共享單一幾何，渲染極快且永不變形！）
  const terrainPropCache = new Map();
  function getTerrainPropTemplate(kind) {
    if (terrainPropCache.has(kind)) return terrainPropCache.get(kind);
    const vb = new VoxelMeshBuilder(0.11, 0.015);
    let mesh = null;
    if (kind === "FIRE") {
      // 1.7m 高三層發光立體體素火焰柱（赤紅外焰 → 亮橘中焰 → 白黃焰心）
      vb.fillBox(-3, 0, -3, 3, 2, 3, "!#DC2626", true);
      vb.fillBox(-2, 2, -2, 2, 7, 2, "!#F97316", true);
      vb.fillBox(-1, 5, -1, 1, 12, 1, "!#FACC15", true);
      vb.fillBox(0, 10, 0, 0, 15, 0, "!#FEF08A", true);
      // 兩側躍動小火舌
      vb.fillBox(-4, 1, 0, -3, 5, 1, "!#FF7A1E", true);
      vb.put(-3, 6, 0, "!#FEF08A", true);
      vb.fillBox(3, 1, -1, 4, 6, 0, "!#FF7A1E", true);
      vb.put(3, 7, -1, "!#FEF08A", true);
      vb.fillBox(0, 1, 3, 1, 5, 4, "!#EA580C", true);
      mesh = vb.buildMesh({ castShadow: false, receiveShadow: false, outline: false });
    } else if (kind === "GRASS") {
      // 0.85m 高立體交叉草叢簇
      vb.fillBox(-2, 0, -2, 2, 1, 2, 0x3F8F44);
      vb.fillBox(-2, 1, 0, -2, 5, 0, 0x4D9A4E); vb.put(-3, 6, 0, 0x86EFAC);
      vb.fillBox(2, 1, 0, 2, 6, 0, 0x65C157);  vb.put(3, 7, 0, 0xBBF7D0);
      vb.fillBox(0, 1, -2, 0, 5, -2, 0x4D9A4E); vb.put(0, 6, -3, 0x86EFAC);
      vb.fillBox(0, 1, 2, 0, 7, 2, 0x65C157);  vb.put(0, 8, 2, 0xBBF7D0);
      mesh = vb.buildMesh({ castShadow: false, receiveShadow: true, outline: false });
    } else if (kind === "ICE") {
      // 貼地薄層半透明冰板碎晶（乾淨滑冰面，絕不插滿直立醜刺）
      vb.fillBox(-3, 0, -2, 3, 0, 2, 0x7DD3FC);
      vb.fillBox(-2, 1, -1, 2, 1, 1, 0xBAE6FD);
      vb.put(-1, 1, 0, "!#FFFFFF", true);
      vb.put(2, 0, -2, 0x38BDF8);
      const mat = new THREE.MeshStandardMaterial({ vertexColors: true, transparent: true, opacity: 0.78, roughness: 0.10, metalness: 0.18 });
      mesh = vb.buildMesh({ castShadow: false, receiveShadow: true, outline: false, matteMat: mat });
    } else if (kind === "STEAM") {
      // 寬 1.8m 立體純白蒸汽雲團
      const vbS = new VoxelMeshBuilder(0.18, 0.015);
      vbS.fillSphere(0, 4, 0, 3.2, (x, y, z, f) => (y > 4 ? 0xFFFFFF : (f < 0.65 ? 0xF1F5F9 : 0xCBD5E1)), false, 0.78, 0.3, 53);
      const mat = new THREE.MeshStandardMaterial({ vertexColors: true, transparent: true, opacity: 0.64, roughness: 0.92 });
      mesh = vbS.buildMesh({ castShadow: false, receiveShadow: false, outline: false, matteMat: mat });
    } else if (kind === "POISON_CLOUD") {
      // 0.85m 毒綠／深紫冒泡球
      vb.fillBox(-2, 0, -2, 2, 2, 2, 0x6B21A8);
      vb.fillBox(-1, 2, -1, 1, 5, 1, "!#84CC16", true);
      vb.put(0, 6, 0, "!#D9F99D", true);
      mesh = vb.buildMesh({ castShadow: false, receiveShadow: false, outline: false });
    }
    terrainPropCache.set(kind, mesh);
    return mesh;
  }

  function buildTerrainPatchModel(kind, radius = 4.0) {
    const grp = new THREE.Group();
    const r = Math.max(1.5, radius || 4.0);
    const baseTex = getTerrainGroundTex(kind);

    // 1. 底層有機不規則像素邊緣平面（透明外圈，告別硬切正圓！STEAM 全由立體白雲構成）
    if (kind !== "STEAM") {
      const mat = new THREE.MeshStandardMaterial({
        map: baseTex,
        transparent: true,
        alphaTest: kind === "GRASS" ? 0.45 : 0.05,
        depthWrite: kind === "GRASS",
        roughness: kind === "ICE" ? 0.14 : (kind === "WATER" ? 0.18 : 0.90),
        emissive: kind === "FIRE" ? 0x7C2D12 : 0x000000,
        emissiveIntensity: kind === "FIRE" ? 0.32 : 0,
      });
      const disc = new THREE.Mesh(terrainDiscGeo, mat);
      disc.scale.set(r * 1.12, 1.0, r * 1.12);
      disc.position.y = kind === "WATER" ? 0.06 : 0.05;
      disc.receiveShadow = true;
      grp.add(disc);
      grp.userData.discMat = mat;
    }

    // 2. 依真實半徑 r 撒佈 1:1 真實比例立體體素叢（火海滿佈熊熊火焰柱、草地滿佈草叢、冰面滿佈冰晶！）
    const propTpl = getTerrainPropTemplate(kind);
    const props = [];
    if (propTpl) {
      const count = kind === "FIRE"
        ? Math.min(28, Math.max(8, Math.round(r * 1.9)))
        : (kind === "STEAM"
          ? Math.min(18, Math.max(6, Math.round(r * 1.4)))
          : Math.min(22, Math.max(6, Math.round(r * 1.3))));
      for (let i = 0; i < count; i++) {
        const pm = propTpl.clone();
        // 黃金角螺旋均勻分佈（避免擠在一起或外圈空蕩）
        const frac = (i + 0.5) / count;
        const rr = kind === "ICE" ? r * (0.45 + 0.48 * Math.sqrt(frac)) : r * 0.86 * Math.sqrt(frac);
        const ang = i * 2.39996 + voxHash(i, 1, 2, 97) * 0.35;
        const px = Math.cos(ang) * rr;
        const pz = Math.sin(ang) * rr;
        const s = kind === "FIRE"
          ? (0.85 + voxHash(i, 3, 4, 97) * 0.65)
          : (kind === "STEAM" ? (0.9 + voxHash(i, 3, 4, 97) * 0.6) : (0.75 + voxHash(i, 3, 4, 97) * 0.55));
        pm.position.set(px, kind === "STEAM" ? (0.3 + (i % 3) * 0.65) : 0.04, pz);
        pm.rotation.y = voxHash(i, 5, 6, 97) * Math.PI * 2;
        pm.scale.setScalar(s);
        pm.userData.baseScale = s;
        pm.userData.baseY = pm.position.y;
        pm.userData.ph = i * 1.37;
        grp.add(pm);
        props.push(pm);
      }
    }
    grp.userData.props = props;
    grp.userData.radius = r;
    return grp;
  }

  function disposeTerrainPatch(mesh) {
    if (!mesh) return;
    if (mesh.userData && mesh.userData.discMat) mesh.userData.discMat.dispose();
    if (mesh.userData && mesh.userData.discTex) mesh.userData.discTex.dispose();
  }


    function buildStaticArena(engine, st) {
      engine.staticGroup.clear();
      engine.gridTiles.length = 0;
      const cell = st.cell_size || 100;
      const mapSize = cell * 5;
      const zones = st.grid_zones || st.zone_layout;

      for (let r = 0; r < 5; r++) {
        engine.gridTiles[r] = [];
        for (let c = 0; c < 5; c++) {
          const zone = zones[r][c];
          const tex = getZoneTexture(zone);
          // 完整 100m 地塊無縫密合，加厚懸崖岩塊基座（6m 深，宮格塌陷時露出厚實地層！）
          const geo = new THREE.BoxGeometry(cell, 6.0, cell);
          const sideMat = new THREE.MeshStandardMaterial({ color: 0x7A7294, roughness: 0.92 });
          const topMat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.88, metalness: 0.02 });
          const tile = new THREE.Mesh(geo, [sideMat, sideMat, topMat, sideMat, sideMat, sideMat]);
          tile.position.set(c * cell + cell / 2, -3.0, r * cell + cell / 2);
          tile.receiveShadow = true;
          engine.staticGroup.add(tile);
          engine.gridTiles[r][c] = { mesh: tile, topMat };
        }
      }

      // 區域交界自然錯落過渡小物（InstancedMesh 批次渲染，大幅降低 Draw Calls）
      const matStone = new THREE.MeshStandardMaterial({ color: 0x94A3B8, roughness: 0.90 });
      const matGrass = new THREE.MeshStandardMaterial({ color: 0x5E9B3B, roughness: 0.92 });
      const matWood = new THREE.MeshStandardMaterial({ color: 0x9A6B3F, roughness: 0.86 });
      const unitBoxGeo = new THREE.BoxGeometry(1, 1, 1);
      const seamBatches = { stone: [], grass: [], wood: [] };
      const scatterSeam = (bx, bz, horizontal, zA, zB, seedBase) => {
        const isWet = zA === "WETLAND" || zB === "WETLAND";
        const isForest = zA === "FOREST" || zB === "FOREST";
        const bucket = isWet ? seamBatches.wood : (isForest ? seamBatches.grass : seamBatches.stone);
        for (let i = 0; i < 12; i++) {
          const t = -44 + i * 8 + (((seedBase + i * 17) % 5) - 2);
          const off = (((seedBase + i * 29) % 7) - 3) * 0.65;
          const sx = 1.2 + ((seedBase + i) % 3) * 0.55;
          const sz = 1.0 + ((seedBase + i * 3) % 3) * 0.5;
          const sy = 0.22 + ((seedBase + i * 7) % 3) * 0.12;
          bucket.push([horizontal ? bx + t : bx + off, sy * 0.5, horizontal ? bz + off : bz + t, sx, sy, sz, 0]);
        }
      };
      for (let r = 0; r < 5; r++) {
        for (let c = 0; c < 5; c++) {
          const z = zones[r][c];
          if (c < 4 && zones[r][c + 1] !== z) {
            scatterSeam((c + 1) * cell, r * cell + cell / 2, false, z, zones[r][c + 1], r * 13 + c * 7);
          }
          if (r < 4 && zones[r + 1][c] !== z) {
            scatterSeam(c * cell + cell / 2, (r + 1) * cell, true, z, zones[r + 1][c], r * 19 + c * 11);
          }
        }
      }
      const addInstanced = (geo, mat, items, castShadow = false, receiveShadow = false) => {
        if (!items.length) return;
        const im = new THREE.InstancedMesh(geo, mat, items.length);
        im.castShadow = castShadow;
        im.receiveShadow = receiveShadow;
        const dum = new THREE.Object3D();
        for (let i = 0; i < items.length; i++) {
          const [x, y, z, sx = 1, sy = 1, sz = 1, ry = 0, rz = 0] = items[i];
          dum.position.set(x, y, z);
          dum.scale.set(sx, sy, sz);
          dum.rotation.set(0, ry, rz);
          dum.updateMatrix();
          im.setMatrixAt(i, dum.matrix);
        }
        im.instanceMatrix.needsUpdate = true;
        engine.staticGroup.add(im);
      };
      addInstanced(unitBoxGeo, matStone, seamBatches.stone, false, true);
      addInstanced(unitBoxGeo, matGrass, seamBatches.grass, false, true);
      addInstanced(unitBoxGeo, matWood, seamBatches.wood, false, true);

      // 1. 浮島下方遠景碧藍海面（y = -18m，與地平線霧氣自然融接）
      const seaGeo = new THREE.PlaneGeometry(1800, 1800);
      seaGeo.rotateX(-Math.PI / 2);
      const seaMat = new THREE.MeshStandardMaterial({ color: 0x45A8DC, roughness: 0.35, metalness: 0.08 });
      const sea = new THREE.Mesh(seaGeo, seaMat);
      sea.position.set(mapSize * 0.5, -18, mapSize * 0.5);
      engine.staticGroup.add(sea);

      // 2. 島嶼外圍淺灘石階護堤裙邊（緩衝 500m 邊界與海面的視覺落差）
      const rimMat = new THREE.MeshStandardMaterial({ color: 0x948BA8, roughness: 0.9 });
      const foamMat = new THREE.MeshBasicMaterial({ color: 0xCFFAFE, transparent: true, opacity: 0.65 });
      const rimDepth = 12;
      const rimBars = [
        [mapSize * 0.5, -11, -6, mapSize + 18, rimDepth, 12],
        [mapSize * 0.5, -11, mapSize + 6, mapSize + 18, rimDepth, 12],
        [-6, -11, mapSize * 0.5, 12, rimDepth, mapSize + 6],
        [mapSize + 6, -11, mapSize * 0.5, 12, rimDepth, mapSize + 6],
      ];
      for (const [rx, ry, rz, rw, rh, rd] of rimBars) {
        const rm = new THREE.Mesh(new THREE.BoxGeometry(rw, rh, rd), rimMat);
        rm.position.set(rx, ry, rz);
        engine.staticGroup.add(rm);
      }
      const foamRing = new THREE.Mesh(new THREE.RingGeometry(360, 390, 4), foamMat);
      foamRing.rotation.x = -Math.PI / 2;
      foamRing.rotation.z = Math.PI / 4;
      foamRing.position.set(mapSize * 0.5, -17.6, mapSize * 0.5);
      engine.staticGroup.add(foamRing);

      // 3. 競技場四邊警示邊界護欄柱（InstancedMesh 批次渲染）
      const postGeo = new THREE.BoxGeometry(0.9, 2.2, 0.9);
      const capGeo = new THREE.BoxGeometry(1.1, 0.5, 1.1);
      const postMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.8 });
      const capMat = new THREE.MeshBasicMaterial({ color: 0xFACC15 });
      const postItems = [], capItems = [];
      for (let i = 0; i <= mapSize; i += 25) {
        for (const [px, pz] of [[i, 1.2], [i, mapSize - 1.2], [1.2, i], [mapSize - 1.2, i]]) {
          postItems.push([px, 1.1, pz]);
          capItems.push([px, 2.35, pz]);
        }
      }
      addInstanced(postGeo, postMat, postItems);
      addInstanced(capGeo, capMat, capItems);

      // 4. 島外遠景環繞體素白雲團與海上礁石柱（InstancedMesh 批次渲染）
      const cloudMat = new THREE.MeshStandardMaterial({ color: 0xF8FAFC, roughness: 0.95 });
      const rockMat = new THREE.MeshStandardMaterial({ color: 0x7E7896, roughness: 0.92 });
      const cloudItems = [], rockItems = [];
      for (let i = 0; i < 20; i++) {
        const ang = (i / 20) * Math.PI * 2;
        const dist = 395 + (i % 3) * 45;
        const cx = mapSize * 0.5 + Math.cos(ang) * dist;
        const cz = mapSize * 0.5 + Math.sin(ang) * dist;
        cloudItems.push([cx, -5 - (i % 3) * 3, cz, 24 + (i % 4) * 8, 5, 14 + (i % 3) * 5]);
        if (i % 2 === 0) {
          rockItems.push([cx * 0.92 + mapSize * 0.04, -12, cz * 0.92 + mapSize * 0.04, 12, 14 + (i % 5) * 4, 12]);
        }
      }
      addInstanced(unitBoxGeo, cloudMat, cloudItems);
      addInstanced(unitBoxGeo, rockMat, rockItems);

      // 5. 街道與生態微體素裝飾物（InstancedMesh 批次渲染 + 修正 CONTEST/HIGHGROUND 錯置）
      const lampPostGeo = new THREE.BoxGeometry(0.28, 4.6, 0.28);
      const lampArmGeo = new THREE.BoxGeometry(1.1, 0.22, 0.25);
      const lampBulbGeo = new THREE.BoxGeometry(0.45, 0.3, 0.45);
      const lampPostMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.8 });
      const lampBulbMat = new THREE.MeshBasicMaterial({ color: 0xFEF08A });
      const benchSeatGeo = new THREE.BoxGeometry(2.2, 0.25, 0.75);
      const benchMat = new THREE.MeshStandardMaterial({ color: 0xB47B48, roughness: 0.88 });
      const bushGeo = new THREE.BoxGeometry(1.5, 0.9, 1.5);
      const bushMat = new THREE.MeshStandardMaterial({ color: 0x4D9A4E, roughness: 0.9 });
      const flowerGeo = new THREE.BoxGeometry(0.35, 0.35, 0.35);
      const flowerMatY = new THREE.MeshBasicMaterial({ color: 0xFDE047 });
      const flowerMatP = new THREE.MeshBasicMaterial({ color: 0xF472B6 });
      const coneGeoDeco = new THREE.ConeGeometry(0.38, 0.95, 4);
      const coneMatDeco = new THREE.MeshStandardMaterial({ color: 0xF97316, roughness: 0.7 });
      const reedGeo = new THREE.BoxGeometry(0.18, 1.5, 0.18);
      const reedMat = new THREE.MeshStandardMaterial({ color: 0x65A30D, roughness: 0.9 });
      const padGeo = new THREE.CylinderGeometry(1.4, 1.4, 0.08, 8);
      const padMat = new THREE.MeshStandardMaterial({ color: 0x22C55E, roughness: 0.85 });
      const lampPosts = [], lampArms = [], lampBulbs = [], benches = [], bushes = [], flowersY = [], flowersP = [], cones = [], reeds = [], pads = [];
      for (let r = 0; r < 5; r++) {
        for (let c = 0; c < 5; c++) {
          const zName = zones[r][c];
          const cx = c * cell + cell * 0.5, cz = r * cell + cell * 0.5;
          if (zName === "CITY") {
            for (const [lx, lz] of [[-16, -16], [16, 16], [-16, 16], [16, -16]]) {
              lampPosts.push([cx + lx, 2.3, cz + lz]);
              lampArms.push([cx + lx + (lx < 0 ? 0.45 : -0.45), 4.5, cz + lz]);
              lampBulbs.push([cx + lx + (lx < 0 ? 0.85 : -0.85), 4.3, cz + lz]);
            }
            for (const [bx, bz, ry] of [[-24, -14, 0], [24, 14, 0], [-14, 24, Math.PI / 2], [14, -24, Math.PI / 2]]) {
              benches.push([cx + bx, 0.45, cz + bz, 1, 1, 1, ry]);
            }
          } else if (zName === "FOREST") {
            for (let k = 0; k < 10; k++) {
              const a = (k / 10) * Math.PI * 2 + r * 0.5;
              const dd = 16 + (k % 3) * 11;
              const bx = cx + Math.cos(a) * dd, bz = cz + Math.sin(a) * dd;
              bushes.push([bx, 0.45, bz, 0.8 + (k % 3) * 0.35, 0.7 + (k % 2) * 0.4, 0.8 + ((k + 1) % 3) * 0.35]);
              (k % 2 === 0 ? flowersY : flowersP).push([bx + 0.4, 0.95, bz - 0.3]);
            }
          } else if (zName === "WETLAND") {
            for (const [px, pz] of [[-12, -10], [10, 12], [-14, 11], [13, -12], [0, 16], [-22, 20]]) {
              pads.push([cx + px, 0.12, cz + pz]);
            }
            for (let k = 0; k < 12; k++) {
              const a = (k / 12) * Math.PI * 2;
              reeds.push([cx + Math.cos(a) * 24, 0.75, cz + Math.sin(a) * 24, 1, 1, 1, 0, (k % 2 === 0 ? 1 : -1) * 0.14]);
            }
          } else if (zName === "SCRAPYARD") {
            for (const [sx, sz] of [[-20, -18], [20, 18], [-18, 22], [22, -16], [0, -24], [0, 24]]) {
              cones.push([cx + sx, 0.48, cz + sz]);
            }
          }
        }
      }
      addInstanced(lampPostGeo, lampPostMat, lampPosts);
      addInstanced(lampArmGeo, lampPostMat, lampArms);
      addInstanced(lampBulbGeo, lampBulbMat, lampBulbs);
      addInstanced(benchSeatGeo, benchMat, benches);
      addInstanced(bushGeo, bushMat, bushes);
      addInstanced(flowerGeo, flowerMatY, flowersY);
      addInstanced(flowerGeo, flowerMatP, flowersP);
      addInstanced(coneGeoDeco, coneMatDeco, cones);
      addInstanced(reedGeo, reedMat, reeds);
      addInstanced(padGeo, padMat, pads);

      // 交換所販賣機（0.05m 精細建模 + 地面亮金標示）
      const vmRingGeo = new THREE.RingGeometry(2.6, 3.0, 24);
      vmRingGeo.rotateX(-Math.PI / 2);
      const vmRingMat = new THREE.MeshBasicMaterial({ color: 0xFACC15, side: THREE.DoubleSide });
      for (const vm of st.vending_machines) {
        const mesh = buildVendingMachineModel();
        mesh.position.set(vm.x, 0, vm.y);
        engine.staticGroup.add(mesh);
        const ring = new THREE.Mesh(vmRingGeo, vmRingMat);
        ring.position.set(vm.x, 0.05, vm.y);
        engine.staticGroup.add(ring);
      }
      engine.staticBuilt = true;
    }


  Object.assign(Art, {
    createSkyDome,
    zoneTexCache,
    getZoneTexture,
    getTerrainGroundTex,
    getTerrainPropTemplate,
    buildTerrainPatchModel,
    disposeTerrainPatch,
    buildStaticArena,
  });
})(window);

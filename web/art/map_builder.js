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
  const ZONE_STYLE_REGISTRY = Object.create(null);
  function registerZoneStyle(zoneName, painterFn) {
    ZONE_STYLE_REGISTRY[zoneName] = painterFn;
    zoneTexCache.delete(zoneName);
  }

  function getZoneTexture(zone) {
    if (zoneTexCache.has(zone)) return zoneTexCache.get(zone);
    // 1024×1024 假像素（MC 皮膚原理）高精細地面貼圖：10.24 px/m（0.098m/px），顆粒細度與建築 100% 對齊！
    const S = 1024;
    const cv = document.createElement("canvas");
    cv.width = S; cv.height = S;
    const g = cv.getContext("2d");
    g.imageSmoothingEnabled = false;

    if (ZONE_STYLE_REGISTRY[zone]) {
      g.save();
      g.scale(4, 4);
      ZONE_STYLE_REGISTRY[zone](g, 256);
      g.restore();
    } else if (zone === "CITY") {
      // 1. 街廓石材人行道（8×8px ≈ 0.8m 精緻像素地磚 + 1px 磚縫與亮邊）
      g.fillStyle = "#CBBFA6";
      g.fillRect(0, 0, S, S);
      for (let y = 0; y < S; y += 8) {
        for (let x = 0; x < S; x += 8) {
          const hVal = voxHash(x, y, 3, 19);
          g.fillStyle = hVal > 0.65 ? "#D5C9B2" : (hVal > 0.30 ? "#CFC3AA" : "#C4B79C");
          g.fillRect(x + 1, y + 1, 7, 7);
          g.fillStyle = "rgba(255,252,245,0.22)";
          g.fillRect(x + 1, y + 1, 7, 1);
        }
      }
      // 2. 四角建築街廓微暗石基鋪面（與三層大樓坐標對齊）
      g.fillStyle = "rgba(30,41,59,0.12)";
      g.fillRect(32, 32, 344, 344);
      g.fillRect(648, 32, 344, 344);
      g.fillRect(32, 648, 344, 344);
      g.fillRect(648, 648, 344, 344);

      // 3. 16m 真實寬度雙向柏油路（432..592）+ 細膩 2px 瀝青顆粒與輪胎壓痕
      g.fillStyle = "#3E4754";
      g.fillRect(0, 432, S, 160);
      g.fillRect(432, 0, 160, S);
      g.fillStyle = "rgba(15,23,42,0.16)";
      g.fillRect(0, 456, S, 24); g.fillRect(0, 544, S, 24);
      g.fillRect(456, 0, 24, S); g.fillRect(544, 0, 24, S);
      for (let i = 0; i < 2400; i++) {
        const px = (i * 197 + 31) % S;
        const py = (i * 313 + 71) % S;
        const onRoad = (px >= 432 && px < 592) || (py >= 432 && py < 592);
        if (!onRoad) continue;
        g.fillStyle = (i % 3 === 0) ? "rgba(255,255,255,0.06)" : "rgba(15,23,42,0.14)";
        g.fillRect(px, py, 2, 2);
      }

      // 4. 3D 塊狀路緣石（帶每 12px 接縫與排水格柵）
      const drawCurbH = (x0, x1, y0) => {
        g.fillStyle = "#E6DFCE";
        g.fillRect(x0, y0, x1 - x0, 10);
        g.fillStyle = "#9E9480";
        for (let x = x0; x < x1; x += 12) g.fillRect(x, y0, 1, 10);
        g.fillStyle = "rgba(15,23,42,0.28)";
        g.fillRect(x0, y0 + 9, x1 - x0, 2);
      };
      const drawCurbV = (x0, y0, y1) => {
        g.fillStyle = "#E6DFCE";
        g.fillRect(x0, y0, 10, y1 - y0);
        g.fillStyle = "#9E9480";
        for (let y = y0; y < y1; y += 12) g.fillRect(x0, y, 10, 1);
        g.fillStyle = "rgba(15,23,42,0.28)";
        g.fillRect(x0 + 9, y0, 2, y1 - y0);
      };
      drawCurbH(0, 422, 422); drawCurbH(602, S, 422);
      drawCurbH(0, 422, 592); drawCurbH(602, S, 592);
      drawCurbV(422, 0, 422); drawCurbV(422, 602, S);
      drawCurbV(592, 0, 422); drawCurbV(592, 602, S);

      for (const [gx, gy] of [[370, 434], [640, 434], [370, 582], [640, 582]]) {
        g.fillStyle = "#1E293B"; g.fillRect(gx, gy, 14, 8);
        g.fillStyle = "#64748B";
        for (let k = 2; k < 12; k += 3) g.fillRect(gx + k, gy + 1, 1, 6);
      }
      g.fillStyle = "#26303E"; g.fillRect(504, 504, 16, 16);
      g.fillStyle = "#475569"; g.fillRect(506, 506, 12, 12);
      g.fillStyle = "#1E293B"; g.fillRect(508, 511, 8, 2); g.fillRect(511, 508, 2, 8);

      // 5. 雙黃虛線分隔與路口白斑馬線
      g.fillStyle = "#FACC15";
      for (let i = 16; i < S - 16; i += 64) {
        if (i < 368 || i > 624) {
          g.fillRect(i, 508, 36, 3); g.fillRect(i, 514, 36, 3);
          g.fillRect(508, i, 3, 36); g.fillRect(514, i, 3, 36);
        }
      }
      g.fillStyle = "#F1EFE9";
      for (let i = 446; i < 578; i += 24) {
        g.fillRect(386, i, 34, 14); g.fillRect(604, i, 34, 14);
        g.fillRect(i, 386, 14, 34); g.fillRect(i, 604, 14, 34);
      }
    } else if (zone === "CONTEST") {
      // 交戰區：16×16px 鉚釘戰術鋼石板 + 橘紅競技環與四角警示條
      g.fillStyle = "#3E4452";
      g.fillRect(0, 0, S, S);
      for (let y = 0; y < S; y += 16) {
        for (let x = 0; x < S; x += 16) {
          const chk = ((x + y) / 16) % 2 === 0;
          g.fillStyle = chk ? "#4C5364" : "#444B5B";
          g.fillRect(x + 1, y + 1, 14, 14);
          g.fillStyle = "rgba(255,255,255,0.06)";
          g.fillRect(x + 1, y + 1, 14, 1);
          g.fillStyle = "#2A303C";
          g.fillRect(x + 2, y + 2, 2, 2); g.fillRect(x + 12, y + 12, 2, 2);
        }
      }
      g.strokeStyle = "#F97316"; g.lineWidth = 20;
      g.beginPath(); g.arc(512, 512, 288, 0, Math.PI * 2); g.stroke();
      g.strokeStyle = "#FDBA74"; g.lineWidth = 4;
      g.beginPath(); g.arc(512, 512, 268, 0, Math.PI * 2); g.stroke();
      g.strokeStyle = "#EA580C"; g.lineWidth = 12;
      g.strokeRect(76, 76, 872, 872);
    } else if (zone === "FOREST") {
      // 山間草甸：細膩 4×4px 多層草叢像素 + 暖土碎石十字小徑 + 像素野花
      g.fillStyle = "#6FA446";
      g.fillRect(0, 0, S, S);
      const greens = ["#62973D", "#78AE4E", "#88BC5A", "#5B8E38"];
      for (let y = 0; y < S; y += 8) {
        for (let x = 0; x < S; x += 8) {
          const hVal = voxHash(x, y, 5, 29);
          g.fillStyle = greens[Math.floor(hVal * 4) % 4];
          g.fillRect(x, y, 8, 8);
          if (hVal > 0.72) {
            g.fillStyle = "#9CD06B";
            g.fillRect(x + 2, y + 2, 2, 4);
            g.fillRect(x + 5, y + 3, 2, 3);
          }
        }
      }
      g.fillStyle = "#B98E58";
      g.fillRect(444, 0, 136, S); g.fillRect(0, 444, S, 136);
      g.fillStyle = "#CCA36B";
      g.fillRect(456, 0, 112, S); g.fillRect(0, 456, S, 112);
      for (let i = 0; i < 1200; i++) {
        const px = (i * 173 + 23) % S, py = (i * 271 + 47) % S;
        if (!((px >= 450 && px < 574) || (py >= 450 && py < 574))) continue;
        g.fillStyle = i % 2 === 0 ? "#A67C49" : "#DFBA84";
        g.fillRect(px, py, 3, 3);
      }
      const flowers = ["#FFFFFF", "#FDE047", "#FB7185", "#93C5FD"];
      for (let i = 0; i < 160; i++) {
        const fx = (i * 211 + 37) % (S - 12), fy = (i * 149 + 19) % (S - 12);
        if (Math.abs(fx - 512) < 76 || Math.abs(fy - 512) < 76) continue;
        g.fillStyle = flowers[i % 4];
        g.fillRect(fx, fy, 4, 4);
        g.fillStyle = "#FACC15";
        g.fillRect(fx + 1, fy + 1, 2, 2);
      }
    } else if (zone === "WETLAND") {
      // 沙岸細礫 + 分層淺灘 + 碧藍像素水波 + 精細木板紋理棧道
      g.fillStyle = "#D4B67B";
      g.fillRect(0, 0, S, S);
      for (let i = 0; i < 1600; i++) {
        const px = (i * 193 + 17) % S, py = (i * 283 + 53) % S;
        g.fillStyle = i % 2 === 0 ? "#C2A368" : "#E5CA94";
        g.fillRect(px, py, 4, 4);
      }
      g.fillStyle = "#69C9C5"; g.fillRect(108, 108, 808, 808);
      g.fillStyle = "#3E9ED2"; g.fillRect(180, 180, 664, 664);
      g.fillStyle = "rgba(224,242,254,0.55)";
      for (let i = 112; i < 904; i += 24) {
        g.fillRect(i, 112, 14, 4); g.fillRect(i, 908, 14, 4);
        g.fillRect(112, i, 4, 14); g.fillRect(908, i, 4, 14);
      }
      for (let i = 0; i < 180; i++) {
        const wx = 196 + (i * 167) % 600, wy = 196 + (i * 229) % 620;
        g.fillStyle = i % 3 === 0 ? "rgba(224,242,254,0.45)" : "#62BBE6";
        g.fillRect(wx, wy, 16 + (i % 3) * 8, 3);
      }
      g.fillStyle = "#6B4423";
      g.fillRect(452, 0, 120, S); g.fillRect(0, 452, S, 120);
      for (let y = 0; y < S; y += 12) {
        g.fillStyle = (y / 12) % 2 === 0 ? "#AC7644" : "#9E6A3A";
        g.fillRect(456, y + 1, 112, 10);
        g.fillStyle = "#3E2712";
        g.fillRect(462, y + 5, 3, 3); g.fillRect(559, y + 5, 3, 3);
      }
      for (let x = 0; x < S; x += 12) {
        g.fillStyle = (x / 12) % 2 === 0 ? "#AC7644" : "#9E6A3A";
        g.fillRect(x + 1, 456, 10, 112);
        g.fillStyle = "#3E2712";
        g.fillRect(x + 5, 462, 3, 3); g.fillRect(x + 5, 559, 3, 3);
      }
    } else if (zone === "SCRAPYARD") {
      // 紅岩工業場地：4×4px 紅土碎礫 + 油漬 + 銳利黃黑工業斜紋
      g.fillStyle = "#C98D60";
      g.fillRect(0, 0, S, S);
      const sands = ["#BC7F54", "#D59B6E", "#B2754B", "#C5895C"];
      for (let y = 0; y < S; y += 8) {
        for (let x = 0; x < S; x += 8) {
          g.fillStyle = sands[Math.floor(voxHash(x, y, 11, 31) * 4) % 4];
          g.fillRect(x, y, 8, 8);
        }
      }
      for (let i = 0; i < 42; i++) {
        g.fillStyle = "rgba(30,41,59,0.22)";
        g.fillRect((i * 227 + 60) % 920, (i * 163 + 80) % 920, 16 + (i % 4) * 8, 12 + (i % 3) * 6);
      }
      g.strokeStyle = "#7C5238"; g.lineWidth = 12;
      g.strokeRect(36, 36, 952, 952);
      for (const [hx, hy] of [[56, 56], [848, 56], [56, 940], [848, 940]]) {
        g.fillStyle = "#1E293B"; g.fillRect(hx, hy, 120, 24);
        g.fillStyle = "#FACC15";
        for (let s = 0; s < 120; s += 24) g.fillRect(hx + s, hy, 12, 24);
      }
    } else if (zone === "HIGHGROUND") {
      // 山岩高地：16×16px 精雕石板磚縫 + 凸起亮邊 + 苔蘚與裂縫像素（與高台石磚 100% 統一！）
      g.fillStyle = "#4B5A6E";
      g.fillRect(0, 0, S, S);
      for (let y = 0; y < S; y += 16) {
        const shift = ((y / 16) % 2) * 8;
        for (let x = -8; x < S; x += 16) {
          const hVal = voxHash(x + 128, y, 7, 43);
          const inCore = x > 140 && x < 884 && y > 140 && y < 884;
          const col = inCore
            ? (hVal > 0.5 ? "#7C8FA4" : "#708398")
            : (hVal > 0.5 ? "#697B90" : "#5D6F84");
          g.fillStyle = col;
          g.fillRect(x + shift + 1, y + 1, 14, 14);
          g.fillStyle = "rgba(226,232,240,0.18)";
          g.fillRect(x + shift + 1, y + 1, 14, 1);
          if (hVal > 0.86) {
            g.fillStyle = "#4D7C52";
            g.fillRect(x + shift + 3, y + 3, 5, 3);
          }
        }
      }
      g.strokeStyle = "#334155"; g.lineWidth = 6;
      g.strokeRect(48, 48, 928, 928);
      g.strokeStyle = "rgba(148,163,184,0.45)"; g.lineWidth = 4;
      g.strokeRect(112, 112, 800, 800);
    } else {
      // BOSS_PLAZA：16×16px 古垣砂岩大理石方磚 + 紫金符文雙環法陣（銳利像素顆粒！）
      g.fillStyle = "#8A7A5E";
      g.fillRect(0, 0, S, S);
      for (let y = 0; y < S; y += 16) {
        for (let x = 0; x < S; x += 16) {
          const chk = ((x + y) / 16) % 2 === 0;
          const hVal = voxHash(x, y, 9, 57);
          g.fillStyle = chk
            ? (hVal > 0.5 ? "#C4B494" : "#BCA988")
            : (hVal > 0.5 ? "#B3A180" : "#AA9776");
          g.fillRect(x + 1, y + 1, 14, 14);
          g.fillStyle = "rgba(255,250,235,0.20)";
          g.fillRect(x + 1, y + 1, 14, 1);
          if (hVal > 0.90) {
            g.fillStyle = "#9C8B6D";
            g.fillRect(x + 4, y + 5, 6, 2);
          }
        }
      }
      g.strokeStyle = "#7C3AED"; g.lineWidth = 18;
      g.strokeRect(52, 52, 920, 920);
      g.beginPath(); g.arc(512, 512, 304, 0, Math.PI * 2); g.stroke();
      g.strokeStyle = "#D97706"; g.lineWidth = 14;
      g.beginPath(); g.arc(512, 512, 208, 0, Math.PI * 2); g.stroke();
      g.strokeStyle = "rgba(250,204,21,0.65)"; g.lineWidth = 6;
      g.beginPath(); g.arc(512, 512, 420, 0, Math.PI * 2); g.stroke();
      g.beginPath(); g.arc(512, 512, 356, 0, Math.PI * 2); g.stroke();
      for (let k = 0; k < 32; k++) {
        const a = (k / 32) * Math.PI * 2;
        g.beginPath();
        g.moveTo(512 + Math.cos(a) * 356, 512 + Math.sin(a) * 356);
        g.lineTo(512 + Math.cos(a) * 420, 512 + Math.sin(a) * 420);
        g.stroke();
      }
    }

    const tex = new THREE.CanvasTexture(cv);
    if ("SRGBColorSpace" in THREE) tex.colorSpace = THREE.SRGBColorSpace;
    else if ("sRGBEncoding" in THREE) tex.encoding = THREE.sRGBEncoding;
    tex.anisotropy = 8;
    tex.magFilter = THREE.NearestFilter;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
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

  // 全場共用 InstancedMesh 動態地形池（把原本 345+ Draw Calls 壓縮成最多 12 Draw Calls，零 clone / 零 GC！）
  class TerrainInstancedPool {
    constructor(parent) {
      this.parent = parent;
      this.kinds = ["GRASS", "WATER", "FIRE", "ICE", "STEAM", "POISON_CLOUD"];
      this.pools = Object.create(null);
      this._dummy = new THREE.Object3D();
      this.MAX_DISCS = 64;
      this.MAX_PROPS = 768;

      for (const k of this.kinds) {
        const entry = { disc: null, props: [] };
        if (k !== "STEAM") {
          const discMat = new THREE.MeshStandardMaterial({
            map: getTerrainGroundTex(k),
            transparent: true,
            alphaTest: k === "GRASS" ? 0.45 : 0.05,
            depthWrite: k === "GRASS",
            roughness: k === "ICE" ? 0.12 : (k === "WATER" ? 0.16 : 0.90),
            metalness: k === "ICE" ? 0.18 : (k === "WATER" ? 0.12 : 0.0),
            emissive: k === "FIRE" ? 0x7C2D12 : 0x000000,
            emissiveIntensity: k === "FIRE" ? 0.36 : 0,
          });
          const im = new THREE.InstancedMesh(terrainDiscGeo, discMat, this.MAX_DISCS);
          im.count = 0;
          im.receiveShadow = true;
          im.frustumCulled = false;
          parent.add(im);
          entry.disc = im;
        }
        const tpl = getTerrainPropTemplate(k);
        if (tpl) {
          tpl.traverse(child => {
            if (child.isMesh && child.geometry) {
              const im = new THREE.InstancedMesh(child.geometry, child.material, this.MAX_PROPS);
              im.count = 0;
              im.castShadow = false;
              im.receiveShadow = (k === "GRASS" || k === "ICE");
              im.frustumCulled = false;
              parent.add(im);
              entry.props.push(im);
            }
          });
        }
        this.pools[k] = entry;
      }
    }

    sync(terrains, camCx, camCz, cullDist, tick) {
      const dum = this._dummy;
      const countsDisc = Object.create(null);
      const countsProp = Object.create(null);
      for (const k of this.kinds) { countsDisc[k] = 0; countsProp[k] = 0; }

      if (terrains) {
        for (let ti = 0; ti < terrains.length; ti++) {
          const t = terrains[ti];
          const k = t.kind;
          const entry = this.pools[k];
          if (!entry) continue;
          const r = Math.max(1.5, t.r || 4.0);
          if (Math.abs(t.x - camCx) > cullDist + r || Math.abs(t.y - camCz) > cullDist + r) continue;

          if (entry.disc && countsDisc[k] < this.MAX_DISCS) {
            dum.position.set(t.x, k === "WATER" ? 0.06 : 0.05, t.y);
            dum.rotation.set(0, 0, 0);
            dum.scale.set(r * 1.12, 1.0, r * 1.12);
            dum.updateMatrix();
            entry.disc.setMatrixAt(countsDisc[k]++, dum.matrix);
          }

          if (entry.props.length > 0) {
            const count = k === "FIRE"
              ? Math.min(24, Math.max(8, Math.round(r * 1.7)))
              : (k === "STEAM"
                ? Math.min(16, Math.max(6, Math.round(r * 1.3)))
                : Math.min(20, Math.max(6, Math.round(r * 1.15))));
            const rotBase = k === "STEAM" ? tick * 0.005 : 0;
            for (let i = 0; i < count; i++) {
              const idx = countsProp[k];
              if (idx >= this.MAX_PROPS) break;
              const frac = (i + 0.5) / count;
              const rr = k === "ICE" ? r * (0.45 + 0.48 * Math.sqrt(frac)) : r * 0.86 * Math.sqrt(frac);
              const ang = i * 2.39996 + voxHash(i, 1, 2, 97) * 0.35 + rotBase;
              const px = t.x + Math.cos(ang) * rr;
              const pz = t.y + Math.sin(ang) * rr;
              const bs = k === "FIRE"
                ? (0.85 + voxHash(i, 3, 4, 97) * 0.65)
                : (k === "STEAM" ? (0.9 + voxHash(i, 3, 4, 97) * 0.6) : (0.75 + voxHash(i, 3, 4, 97) * 0.55));
              const ph = i * 1.37 + t.x * 0.13;
              let py = k === "STEAM" ? (0.3 + (i % 3) * 0.65) : 0.04;
              let sx = bs, sy = bs, sz = bs;
              let ry = voxHash(i, 5, 6, 97) * Math.PI * 2;
              let rz = 0;
              if (k === "FIRE") {
                sy = bs * (0.75 + Math.sin(tick * 0.55 + ph) * 0.35);
                sx = sz = bs * (0.92 + Math.cos(tick * 0.48 + ph) * 0.12);
                ry += tick * 0.03;
              } else if (k === "STEAM") {
                py += Math.sin(tick * 0.16 + ph) * 0.35;
                sx = sy = sz = bs * (0.9 + Math.sin(tick * 0.14 + ph) * 0.14);
              } else if (k === "POISON_CLOUD") {
                sy = bs * (0.75 + Math.sin(tick * 0.32 + ph) * 0.3);
              } else if (k === "GRASS") {
                rz = Math.sin(tick * 0.10 + ph) * 0.10;
              }
              dum.position.set(px, py, pz);
              dum.rotation.set(0, ry, rz);
              dum.scale.set(sx, sy, sz);
              dum.updateMatrix();
              for (let p = 0; p < entry.props.length; p++) {
                entry.props[p].setMatrixAt(idx, dum.matrix);
              }
              countsProp[k]++;
            }
          }
        }
      }

      for (const k of this.kinds) {
        const entry = this.pools[k];
        if (entry.disc) {
          entry.disc.count = countsDisc[k];
          entry.disc.instanceMatrix.needsUpdate = true;
        }
        for (let p = 0; p < entry.props.length; p++) {
          entry.props[p].count = countsProp[k];
          entry.props[p].instanceMatrix.needsUpdate = true;
        }
      }
    }

    clear() {
      for (const k of this.kinds) {
        const entry = this.pools[k];
        if (entry.disc) { entry.disc.count = 0; entry.disc.instanceMatrix.needsUpdate = true; }
        for (let p = 0; p < entry.props.length; p++) {
          entry.props[p].count = 0;
          entry.props[p].instanceMatrix.needsUpdate = true;
        }
      }
    }
  }

  // 柔和地面接觸陰影材質（單一 InstancedMesh，1 Draw Call 讓所有建築/樹/高台立體落地！）
  let _contactShadowMat = null;
  function getContactShadowMat() {
    if (_contactShadowMat) return _contactShadowMat;
    const cv = document.createElement("canvas");
    cv.width = 64; cv.height = 64;
    const g = cv.getContext("2d");
    const grad = g.createRadialGradient(32, 32, 6, 32, 32, 30);
    grad.addColorStop(0, "rgba(15, 23, 42, 0.42)");
    grad.addColorStop(0.7, "rgba(15, 23, 42, 0.22)");
    grad.addColorStop(1, "rgba(15, 23, 42, 0.0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, 64, 64);
    const tex = new THREE.CanvasTexture(cv);
    _contactShadowMat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false });
    return _contactShadowMat;
  }

    function buildStaticArena(engine, st) {
      engine.staticGroup.clear();
      engine.gridTiles.length = 0;
      const cell = st.cell_size || 100;
      const mapSize = cell * 5;
      const zones = st.grid_zones || st.zone_layout;

      // 5x5 地塊重構：頂面 25 個單材質 Plane（25 Draw Calls）+ 6m 懸崖基座 1 個 InstancedMesh（1 Draw Call）
      const topGeo = new THREE.PlaneGeometry(cell, cell);
      topGeo.rotateX(-Math.PI / 2);
      const baseBoxGeo = new THREE.BoxGeometry(cell - 0.1, 6.0, cell - 0.1);
      const sideMat = new THREE.MeshStandardMaterial({ color: 0x7A7294, roughness: 0.92 });
      const baseInst = new THREE.InstancedMesh(baseBoxGeo, sideMat, 25);
      baseInst.receiveShadow = true;
      const baseDum = new THREE.Object3D();
      let baseIdx = 0;

      for (let r = 0; r < 5; r++) {
        engine.gridTiles[r] = [];
        for (let c = 0; c < 5; c++) {
          const zone = zones[r][c];
          const tex = getZoneTexture(zone);
          const topMat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.86, metalness: 0.03 });
          const tile = new THREE.Mesh(topGeo, topMat);
          const tx = c * cell + cell / 2;
          const tz = r * cell + cell / 2;
          tile.position.set(tx, 0.0, tz);
          tile.receiveShadow = true;
          engine.staticGroup.add(tile);
          baseDum.position.set(tx, -3.02, tz);
          baseDum.scale.set(1, 1, 1);
          baseDum.updateMatrix();
          baseInst.setMatrixAt(baseIdx, baseDum.matrix);
          engine.gridTiles[r][c] = { mesh: tile, topMat, baseIdx, baseInst, tx, tz, dropped: false };
          baseIdx++;
        }
      }
      baseInst.instanceMatrix.needsUpdate = true;
      engine.staticGroup.add(baseInst);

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

      // 5. 街道與生態裝飾物（全部 InstancedMesh 批次渲染：升級鑄鐵底座路燈罩 + 靠背公園長椅！）
      const lampBaseGeo = new THREE.BoxGeometry(0.62, 0.72, 0.62);
      const lampPostGeo = new THREE.CylinderGeometry(0.11, 0.17, 5.2, 6);
      const lampArmGeo = new THREE.BoxGeometry(1.5, 0.18, 0.24);
      const lampHoodGeo = new THREE.BoxGeometry(0.75, 0.18, 0.55);
      const lampBulbGeo = new THREE.BoxGeometry(0.55, 0.22, 0.38);
      const lampPostMat = new THREE.MeshStandardMaterial({ color: 0x1E293B, roughness: 0.55, metalness: 0.45 });
      const lampBulbMat = new THREE.MeshBasicMaterial({ color: 0xFEF08A });
      const benchSeatGeo = new THREE.BoxGeometry(2.2, 0.20, 0.72);
      const benchBackGeo = new THREE.BoxGeometry(2.2, 0.52, 0.16);
      const benchMat = new THREE.MeshStandardMaterial({ color: 0x9A6234, roughness: 0.85 });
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
      const lampBases = [], lampPosts = [], lampArms = [], lampHoods = [], lampBulbs = [], benches = [], benchBacks = [], bushes = [], flowersY = [], flowersP = [], cones = [], reeds = [], pads = [];
      for (let r = 0; r < 5; r++) {
        for (let c = 0; c < 5; c++) {
          const zName = zones[r][c];
          const cx = c * cell + cell * 0.5, cz = r * cell + cell * 0.5;
          if (zName === "CITY") {
            // 真實人行道內緣整齊排佈路燈，與建築及轉角掩體箱 0 穿模
            for (const [lx, lz] of [[-10.5, -10.5], [10.5, 10.5], [-10.5, 16.5], [10.5, -16.5], [-10.5, -32], [10.5, 32]]) {
              const armX = cx + lx + (lx < 0 ? 0.65 : -0.65);
              const tipX = cx + lx + (lx < 0 ? 1.15 : -1.15);
              lampBases.push([cx + lx, 0.36, cz + lz]);
              lampPosts.push([cx + lx, 2.9, cz + lz]);
              lampArms.push([armX, 5.45, cz + lz]);
              lampHoods.push([tipX, 5.42, cz + lz]);
              lampBulbs.push([tipX, 5.26, cz + lz]);
            }
            for (const [bx, bz, ry] of [[-14.5, 22, Math.PI / 2], [10.5, -28, Math.PI / 2], [10.5, 21, Math.PI / 2], [-22, 10.5, 0]]) {
              benches.push([cx + bx, 0.46, cz + bz, 1, 1, 1, ry]);
              const ox = Math.sin(ry) * -0.28, oz = Math.cos(ry) * -0.28;
              benchBacks.push([cx + bx + ox, 0.82, cz + bz + oz, 1, 1, 1, ry]);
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
          } else if (zName === "HIGHGROUND") {
            for (const [hx, hz] of [[-28, -22], [24, 24], [24, -22], [-24, 24]]) {
              lampPosts.push([cx + hx, 1.8, cz + hz, 1.1, 0.75, 1.1]);
              lampBulbs.push([cx + hx, 3.6, cz + hz, 1.2, 0.9, 1.2]);
            }
          } else if (zName === "CONTEST") {
            for (const [kx, kz] of [[-22, -22], [22, -22], [-22, 22], [22, 22]]) {
              cones.push([cx + kx, 0.48, cz + kz, 1.2, 1.2, 1.2]);
              lampPosts.push([cx + kx * 1.15, 2.0, cz + kz * 1.15]);
              lampBulbs.push([cx + kx * 1.15, 4.3, cz + kz * 1.15]);
            }
          } else if (zName === "BOSS_PLAZA") {
            for (let k = 0; k < 8; k++) {
              const a = (k / 8) * Math.PI * 2 + Math.PI / 8;
              const bx = cx + Math.cos(a) * 34, bz = cz + Math.sin(a) * 34;
              lampPosts.push([bx, 1.9, bz, 1.6, 0.82, 1.6]);
              lampBulbs.push([bx, 3.9, bz, 1.5, 1.3, 1.5]);
            }
          }
        }
      }
      addInstanced(lampBaseGeo, lampPostMat, lampBases);
      addInstanced(lampPostGeo, lampPostMat, lampPosts);
      addInstanced(lampArmGeo, lampPostMat, lampArms);
      addInstanced(lampHoodGeo, lampPostMat, lampHoods);
      addInstanced(lampBulbGeo, lampBulbMat, lampBulbs);
      addInstanced(benchSeatGeo, benchMat, benches);
      addInstanced(benchBackGeo, benchMat, benchBacks);
      addInstanced(bushGeo, bushMat, bushes);
      addInstanced(flowerGeo, flowerMatY, flowersY);
      addInstanced(flowerGeo, flowerMatP, flowersP);
      addInstanced(coneGeoDeco, coneMatDeco, cones);
      addInstanced(reedGeo, reedMat, reeds);
      addInstanced(padGeo, padMat, pads);

      // 交換所販賣機（0.05m 精細建模 + 1 個 InstancedMesh 繪製全部地面亮金標示環）
      const vmRingGeo = new THREE.RingGeometry(2.6, 3.0, 24);
      vmRingGeo.rotateX(-Math.PI / 2);
      const vmRingMat = new THREE.MeshBasicMaterial({ color: 0xFACC15, side: THREE.DoubleSide });
      const vmRingItems = [];
      for (const vm of st.vending_machines) {
        const mesh = buildVendingMachineModel();
        mesh.position.set(vm.x, 0, vm.y);
        mesh.userData._sharedTemplate = true;
        engine.staticGroup.add(mesh);
        vmRingItems.push([vm.x, 0.05, vm.y]);
      }
      addInstanced(vmRingGeo, vmRingMat, vmRingItems);
      engine.staticBuilt = true;
    }


  Object.assign(Art, {
    createSkyDome,
    zoneTexCache,
    ZONE_STYLE_REGISTRY,
    registerZoneStyle,
    getZoneTexture,
    getTerrainGroundTex,
    getTerrainPropTemplate,
    buildTerrainPatchModel,
    disposeTerrainPatch,
    TerrainInstancedPool,
    getContactShadowMat,
    buildStaticArena,
  });
})(window);

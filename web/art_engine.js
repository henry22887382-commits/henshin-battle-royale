// ============================================================================
// 《變身大亂鬥》商業級 0.05m 微體素美術與風格化實心體素特效引擎 (ArtEngine v2)
// 參考：chen-006/meow-ai-arena (battle/fx.py, fxsys.py, looks.py, soccer-train/web)
//      + MagicaVoxel / Minecraft Dungeons 實戰標準（Face Culling + Vertex AO + Outline）
// ============================================================================
(function (global) {
  "use strict";

  // 座標雜湊（決定性微明度噪點與不規則體素團）
  function voxHash(x, y, z, seed = 0) {
    let n = (x * 374761393 + y * 668265263 + z * 2147483647 + seed * 1274126177) | 0;
    n = (n ^ (n >>> 13)) * 1274126177;
    return ((n ^ (n >>> 16)) >>> 0) / 4294967295;
  }

  function hexToRgb(hex) {
    return [((hex >> 16) & 255) / 255, ((hex >> 8) & 255) / 255, (hex & 255) / 255];
  }

  function parseHex(c, fallback = 0x38bdf8) {
    if (typeof c === "number") return c;
    if (typeof c === "string") {
      const s = c.startsWith("!") ? c.slice(1) : c;
      if (s.startsWith("#")) {
        const n = parseInt(s.slice(1), 16);
        if (!Number.isNaN(n)) return n;
      }
    }
    return fallback;
  }

  // ============================================================================
  // 1. 高精細度微體素網格建構器（Face Culling + 0fps.net Vertex AO + Quad Flip + 自發光分離）
  // ============================================================================
  const AO_CURVE = [0.50, 0.72, 0.87, 1.00];
  // 6 個面的定義：法線、4 個頂點偏移、以及每個頂點對應的 (side1, side2, corner) 檢查偏移
  const VOX_FACES = [
    { // +Y 頂面（最亮微暖）
      dir: [0, 1, 0], shade: [1.05, 1.04, 1.00],
      corners: [
        { pos: [0, 1, 1], s1: [-1, 1, 0], s2: [0, 1, 1], c: [-1, 1, 1] },
        { pos: [1, 1, 1], s1: [1, 1, 0],  s2: [0, 1, 1], c: [1, 1, 1] },
        { pos: [1, 1, 0], s1: [1, 1, 0],  s2: [0, 1, -1], c: [1, 1, -1] },
        { pos: [0, 1, 0], s1: [-1, 1, 0], s2: [0, 1, -1], c: [-1, 1, -1] },
      ],
    },
    { // -Y 底面（冷暗紫藍偏）
      dir: [0, -1, 0], shade: [0.72, 0.74, 0.82],
      corners: [
        { pos: [0, 0, 0], s1: [-1, -1, 0], s2: [0, -1, -1], c: [-1, -1, -1] },
        { pos: [1, 0, 0], s1: [1, -1, 0],  s2: [0, -1, -1], c: [1, -1, -1] },
        { pos: [1, 0, 1], s1: [1, -1, 0],  s2: [0, -1, 1],  c: [1, -1, 1] },
        { pos: [0, 0, 1], s1: [-1, -1, 0], s2: [0, -1, 1],  c: [-1, -1, 1] },
      ],
    },
    { // +X 右面（受陽側面）
      dir: [1, 0, 0], shade: [0.96, 0.96, 0.98],
      corners: [
        { pos: [1, 0, 1], s1: [1, -1, 0], s2: [1, 0, 1],  c: [1, -1, 1] },
        { pos: [1, 0, 0], s1: [1, -1, 0], s2: [1, 0, -1], c: [1, -1, -1] },
        { pos: [1, 1, 0], s1: [1, 1, 0],  s2: [1, 0, -1], c: [1, 1, -1] },
        { pos: [1, 1, 1], s1: [1, 1, 0],  s2: [1, 0, 1],  c: [1, 1, 1] },
      ],
    },
    { // -X 左面（微冷側面）
      dir: [-1, 0, 0], shade: [0.85, 0.87, 0.94],
      corners: [
        { pos: [0, 0, 0], s1: [-1, -1, 0], s2: [-1, 0, -1], c: [-1, -1, -1] },
        { pos: [0, 0, 1], s1: [-1, -1, 0], s2: [-1, 0, 1],  c: [-1, -1, 1] },
        { pos: [0, 1, 1], s1: [-1, 1, 0],  s2: [-1, 0, 1],  c: [-1, 1, 1] },
        { pos: [0, 1, 0], s1: [-1, 1, 0],  s2: [-1, 0, -1], c: [-1, 1, -1] },
      ],
    },
    { // +Z 正面
      dir: [0, 0, 1], shade: [0.93, 0.94, 0.97],
      corners: [
        { pos: [0, 0, 1], s1: [-1, 0, 1], s2: [0, -1, 1], c: [-1, -1, 1] },
        { pos: [1, 0, 1], s1: [1, 0, 1],  s2: [0, -1, 1], c: [1, -1, 1] },
        { pos: [1, 1, 1], s1: [1, 0, 1],  s2: [0, 1, 1],  c: [1, 1, 1] },
        { pos: [0, 1, 1], s1: [-1, 0, 1], s2: [0, 1, 1],  c: [-1, 1, 1] },
      ],
    },
    { // -Z 背面
      dir: [0, 0, -1], shade: [0.84, 0.86, 0.93],
      corners: [
        { pos: [1, 0, 0], s1: [1, 0, -1],  s2: [0, -1, -1], c: [1, -1, -1] },
        { pos: [0, 0, 0], s1: [-1, 0, -1], s2: [0, -1, -1], c: [-1, -1, -1] },
        { pos: [0, 1, 0], s1: [-1, 0, -1], s2: [0, 1, -1],  c: [-1, 1, -1] },
        { pos: [1, 1, 0], s1: [1, 0, -1],  s2: [0, 1, -1],  c: [1, 1, -1] },
      ],
    },
  ];

  // 共用材質（啞光積木質感 + 自發光體素 + 平滑外描邊）
  const sharedMatteMat = new THREE.MeshStandardMaterial({
    vertexColors: true,
    roughness: 0.82,
    metalness: 0.04,
  });
  const sharedEmissiveMat = new THREE.MeshBasicMaterial({
    vertexColors: true,
  });
  const sharedOutlineMat = new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(0x1a1626) },
      uThickness: { value: 0.032 },
    },
    vertexShader: `
      attribute vec3 aSmoothNormal;
      uniform float uThickness;
      void main() {
        vec3 p = position + aSmoothNormal * uThickness;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uColor;
      void main() {
        gl_FragColor = vec4(uColor, 1.0);
      }
    `,
    side: THREE.BackSide,
  });

  // 為幾何體計算平滑焊接法線（供 Inverted-Hull 外描邊不裂角使用）
  function attachSmoothNormals(geo) {
    const pos = geo.attributes.position;
    const norm = geo.attributes.normal;
    const acc = new Map();
    const keyOf = (i) => `${Math.round(pos.getX(i) * 1000)},${Math.round(pos.getY(i) * 1000)},${Math.round(pos.getZ(i) * 1000)}`;
    for (let i = 0; i < pos.count; i++) {
      const k = keyOf(i);
      let v = acc.get(k);
      if (!v) { v = [0, 0, 0]; acc.set(k, v); }
      v[0] += norm.getX(i); v[1] += norm.getY(i); v[2] += norm.getZ(i);
    }
    const smooth = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) {
      const v = acc.get(keyOf(i));
      const l = Math.hypot(v[0], v[1], v[2]) || 1;
      smooth[i * 3] = v[0] / l;
      smooth[i * 3 + 1] = v[1] / l;
      smooth[i * 3 + 2] = v[2] / l;
    }
    geo.setAttribute("aSmoothNormal", new THREE.BufferAttribute(smooth, 3));
    return geo;
  }

  class VoxelMeshBuilder {
    constructor(unit = 0.05, noiseAmt = 0.025) {
      this.unit = unit;
      this.noiseAmt = noiseAmt;
      this.map = new Map(); // "x,y,z" -> { x, y, z, color, emissive }
    }
    _k(x, y, z) { return `${x},${y},${z}`; }
    has(x, y, z) { return this.map.has(`${x},${y},${z}`); }
    put(x, y, z, color, emissive = false) {
      const ix = Math.round(x), iy = Math.round(y), iz = Math.round(z);
      let em = emissive;
      let hex = color;
      if (typeof color === "string") {
        if (color.startsWith("!")) em = true;
        hex = parseHex(color);
      }
      this.map.set(`${ix},${iy},${iz}`, { x: ix, y: iy, z: iz, color: hex, emissive: em });
    }
    del(x, y, z) {
      this.map.delete(`${Math.round(x)},${Math.round(y)},${Math.round(z)}`);
    }
    fillBox(x0, y0, z0, x1, y1, z1, color, emissive = false) {
      const a0 = Math.round(Math.min(x0, x1)), a1 = Math.round(Math.max(x0, x1));
      const b0 = Math.round(Math.min(y0, y1)), b1 = Math.round(Math.max(y0, y1));
      const c0 = Math.round(Math.min(z0, z1)), c1 = Math.round(Math.max(z0, z1));
      for (let x = a0; x <= a1; x++)
        for (let y = b0; y <= b1; y++)
          for (let z = c0; z <= c1; z++)
            this.put(x, y, z, color, emissive);
    }
    fillSphere(cx, cy, cz, r, color, emissive = false, squashY = 1.0, jitter = 0.0, seed = 1) {
      const ir = Math.ceil(r + 1);
      for (let dx = -ir; dx <= ir; dx++) {
        for (let dy = -ir; dy <= ir; dy++) {
          for (let dz = -ir; dz <= ir; dz++) {
            const d = Math.hypot(dx, dy / squashY, dz);
            const j = jitter > 0 ? voxHash(cx + dx, cy + dy, cz + dz, seed) * jitter : 0;
            if (d <= r - j) {
              const col = typeof color === "function" ? color(cx + dx, cy + dy, cz + dz, d / Math.max(0.01, r)) : color;
              if (col != null) this.put(cx + dx, cy + dy, cz + dz, col, emissive);
            }
          }
        }
      }
    }
    fillCyl(cx, cy0, cy1, cz, r, color, emissive = false) {
      const ir = Math.ceil(r);
      for (let y = Math.round(cy0); y <= Math.round(cy1); y++) {
        for (let dx = -ir; dx <= ir; dx++) {
          for (let dz = -ir; dz <= ir; dz++) {
            if (dx * dx + dz * dz <= r * r + 0.15) {
              this.put(cx + dx, y, cz + dz, color, emissive);
            }
          }
        }
      }
    }

    _buildGeometry(filterEmissive) {
      const pos = [];
      const norm = [];
      const col = [];
      const idx = [];
      const u = this.unit;
      let vCount = 0;

      for (const vox of this.map.values()) {
        if (vox.emissive !== filterEmissive) continue;
        const [br, bg, bb] = hexToRgb(vox.color);
        const jitter = this.noiseAmt > 0 ? (1.0 + (voxHash(vox.x, vox.y, vox.z, 17) - 0.5) * 2 * this.noiseAmt) : 1.0;

        for (let fi = 0; fi < 6; fi++) {
          const f = VOX_FACES[fi];
          const nx = vox.x + f.dir[0], ny = vox.y + f.dir[1], nz = vox.z + f.dir[2];
          if (this.has(nx, ny, nz)) continue; // 內部面剔除

          const aos = [3, 3, 3, 3];
          for (let ci = 0; ci < 4; ci++) {
            const c = f.corners[ci];
            if (!filterEmissive) {
              const s1 = this.has(vox.x + c.s1[0], vox.y + c.s1[1], vox.z + c.s1[2]) ? 1 : 0;
              const s2 = this.has(vox.x + c.s2[0], vox.y + c.s2[1], vox.z + c.s2[2]) ? 1 : 0;
              const cr = this.has(vox.x + c.c[0], vox.y + c.c[1], vox.z + c.c[2]) ? 1 : 0;
              aos[ci] = (s1 && s2) ? 0 : (3 - (s1 + s2 + cr));
            }
            const ao = filterEmissive ? 1.0 : AO_CURVE[aos[ci]];
            // 暗階微偏冷紫藍（MagicaVoxel 凹槽質感）
            const coolBias = (1.0 - ao) * 0.14;
            const sr = filterEmissive ? 1.0 : f.shade[0];
            const sg = filterEmissive ? 1.0 : f.shade[1];
            const sb = filterEmissive ? 1.0 : f.shade[2];
            pos.push((vox.x + c.pos[0]) * u, (vox.y + c.pos[1]) * u, (vox.z + c.pos[2]) * u);
            norm.push(f.dir[0], f.dir[1], f.dir[2]);
            col.push(
              Math.min(1, br * sr * ao * jitter * (1 - coolBias * 0.45)),
              Math.min(1, bg * sg * ao * jitter * (1 - coolBias * 0.2)),
              Math.min(1, bb * sb * ao * jitter * (1 + coolBias * 0.65))
            );
          }

          // Quad Flip 修正 AO 對角線插值畸變
          if (aos[0] + aos[2] > aos[1] + aos[3]) {
            idx.push(vCount, vCount + 1, vCount + 2, vCount, vCount + 2, vCount + 3);
          } else {
            idx.push(vCount + 1, vCount + 2, vCount + 3, vCount + 1, vCount + 3, vCount);
          }
          vCount += 4;
        }
      }

      if (vCount === 0) return null;
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      geo.setAttribute("normal", new THREE.Float32BufferAttribute(norm, 3));
      geo.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
      geo.setIndex(idx);
      geo.computeBoundingSphere();
      return geo;
    }

    buildMesh(opts = {}) {
      const {
        castShadow = true,
        receiveShadow = true,
        outline = false,
        matteMat = sharedMatteMat,
        emissiveMat = sharedEmissiveMat,
      } = opts;
      const grp = new THREE.Group();
      const matteGeo = this._buildGeometry(false);
      if (matteGeo) {
        const m = new THREE.Mesh(matteGeo, matteMat);
        m.castShadow = castShadow;
        m.receiveShadow = receiveShadow;
        grp.add(m);
        if (outline) {
          attachSmoothNormals(matteGeo);
          const om = new THREE.Mesh(matteGeo, sharedOutlineMat);
          om.castShadow = false;
          om.receiveShadow = false;
          grp.add(om);
        }
      }
      const emGeo = this._buildGeometry(true);
      if (emGeo) {
        const em = new THREE.Mesh(emGeo, emissiveMat);
        em.castShadow = false;
        em.receiveShadow = false;
        grp.add(em);
      }
      return grp;
    }

    buildSingleGeometry(emissive = false) {
      return this._buildGeometry(emissive);
    }
  }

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

  // ============================================================================
  // 3. 0.05m 精細微體素靜態物件與場景裝置工廠（建築、汽車、樹、貨櫃、販賣機、空投）
  // ============================================================================
  const propTemplateCache = new Map();

  function buildBuildingModel(w, d, h, styleIdx) {
    // 建築物用 0.20m 細緻體素：內凹窗框 + 突出窗台 + 1F 入口大門遮雨棚 + 屋頂水塔/冷氣機/天線
    const u = 0.20;
    const vw = Math.max(8, Math.round(w / u));
    const vd = Math.max(8, Math.round(d / u));
    const vh = Math.max(12, Math.round(h / u));
    const key = `bld2_${vw}_${vd}_${vh}_${styleIdx}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const palettes = [
      { wall: 0xEDE4D3, trim: 0xC6B497, roof: 0xD86444, win: "!#FFF3B0", base: 0x6E6C7C, awning: 0xDC2626 },
      { wall: 0xDCE8F4, trim: 0x94AEC8, roof: 0x4E6E92, win: "!#BAE6FD", base: 0x5B677A, awning: 0x2563EB },
      { wall: 0xE6D5C6, trim: 0xBA9B86, roof: 0x5E6B7A, win: "!#FDE68A", base: 0x70625E, awning: 0xEA580C },
      { wall: 0xD8E4D8, trim: 0x9BB2A0, roof: 0xB85842, win: "!#E0F2FE", base: 0x606E66, awning: 0x16A34A },
    ];
    const pal = palettes[styleIdx % palettes.length];
    const vb = new VoxelMeshBuilder(u, 0.02);
    const ox = -Math.floor(vw / 2), oz = -Math.floor(vd / 2);

    // 外殼（角柱突出、每 5 格一層樓、窗戶內凹 1 格 + 窗台凸出 1 格！）
    for (let x = 0; x < vw; x++) {
      for (let z = 0; z < vd; z++) {
        const onX = (x === 0 || x === vw - 1);
        const onZ = (z === 0 || z === vd - 1);
        const edge = onX || onZ;
        const innerWall = (x === 1 || x === vw - 2 || z === 1 || z === vd - 2);
        for (let y = 0; y < vh; y++) {
          if (y === vh - 1) {
            vb.put(ox + x, y, oz + z, pal.roof);
            continue;
          }
          if (!edge && !innerWall) continue;
          const isWinRow = y >= 5 && y <= vh - 4 && (y % 5 === 1 || y % 5 === 2);
          const isWinX = onX && !onZ && z >= 2 && z <= vd - 3 && (z % 4 === 1 || z % 4 === 2);
          const isWinZ = onZ && !onX && x >= 2 && x <= vw - 3 && (x % 4 === 1 || x % 4 === 2);
          if (edge) {
            if (isWinRow && (isWinX || isWinZ)) {
              // 挖空外牆形成真實 1 格凹陷窗洞！
              continue;
            }
            let col = y < 3 ? pal.base : ((y % 5 === 4 || y === 3) ? pal.trim : pal.wall);
            if ((onX && onZ)) col = pal.trim; // 四角建築裝飾柱
            vb.put(ox + x, y, oz + z, col);
          } else if (innerWall && isWinRow) {
            // 凹陷玻璃窗放於內層
            vb.put(ox + x, y, oz + z, pal.win);
          }
        }
      }
    }
    // 1F 正面大門與條紋遮雨棚
    const midX = ox + Math.floor(vw / 2);
    const frontZ = oz + vd - 1;
    vb.fillBox(midX - 2, 0, frontZ - 1, midX + 2, 3, frontZ - 1, "!#FEF08A");
    for (let dx = -3; dx <= 3; dx++) {
      vb.del(midX + dx, 0, frontZ);
      vb.del(midX + dx, 1, frontZ);
      vb.del(midX + dx, 2, frontZ);
      const stripe = Math.abs(dx) % 2 === 0 ? pal.awning : 0xF8FAFC;
      vb.put(midX + dx, 4, frontZ + 1, stripe);
      vb.put(midX + dx, 3, frontZ + 2, stripe);
    }
    // 屋頂女兒牆 + 冷氣機群 + 圓柱水塔 + 紅燈天線
    for (let x = 0; x < vw; x++) {
      vb.put(ox + x, vh, oz, pal.trim); vb.put(ox + x, vh, oz + vd - 1, pal.trim);
      if (x % 2 === 0) { vb.put(ox + x, vh + 1, oz, pal.trim); vb.put(ox + x, vh + 1, oz + vd - 1, pal.trim); }
    }
    for (let z = 0; z < vd; z++) {
      vb.put(ox, vh, oz + z, pal.trim); vb.put(ox + vw - 1, vh, oz + z, pal.trim);
    }
    if (vw >= 10 && vd >= 10) {
      // 屋頂水塔
      vb.fillCyl(ox + 4, vh + 1, vh + 4, oz + 4, 1.8, 0x94A3B8);
      vb.fillCyl(ox + 4, vh + 5, vh + 5, oz + 4, 1.2, 0x64748B);
      // 雙台冷氣機室外機 + 散熱黑格
      vb.fillBox(ox + vw - 6, vh, oz + 3, ox + vw - 3, vh + 2, oz + 5, 0xCBD5E1);
      vb.put(ox + vw - 5, vh + 1, oz + 5, 0x334155);
      // 避雷針紅燈天線
      vb.fillBox(ox + vw - 3, vh, oz + vd - 3, ox + vw - 3, vh + 6, oz + vd - 3, 0x64748B);
      vb.put(ox + vw - 3, vh + 7, oz + vd - 3, "!#EF4444");
    }
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true, outline: false });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildTreeModel(h, styleIdx) {
    // 0.10m 高精細多層體素樹（根系分叉 + 枝幹 + 5 團錯落葉簇）
    const key = `tree2_${Math.round(h)}_${styleIdx % 3}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
    const vb = new VoxelMeshBuilder(0.10, 0.04);
    const trunkH = Math.max(18, Math.round((h * 0.48) / 0.10));
    vb.fillCyl(0, 0, trunkH, 0, 2.6, 0x8A5A3A);
    // 樹根抓地分叉
    vb.fillBox(-5, 0, -1, 5, 2, 1, 0x7A4E32);
    vb.fillBox(-1, 0, -5, 1, 2, 5, 0x7A4E32);
    // 樹枝分岔
    vb.fillBox(2, trunkH - 3, 0, 7, trunkH + 2, 1, 0x7A4E32);
    vb.fillBox(-7, trunkH - 1, -1, -2, trunkH + 3, 1, 0x7A4E32);
    const leafPal = styleIdx % 3 === 2
      ? [0xE87A98, 0xF9B4C6, 0xFFE6EE]
      : [0x347E44, 0x56AA58, 0x92D670];
    const pickLeaf = (x, y, z) => leafPal[Math.floor(voxHash(x, y, z, 5) * 3) % 3];
    vb.fillSphere(0, trunkH + 11, 0, 10.2, pickLeaf, false, 0.82, 2.0, 11);
    vb.fillSphere(7, trunkH + 7, 4, 6.8, pickLeaf, false, 0.85, 1.4, 23);
    vb.fillSphere(-7, trunkH + 8, -3, 7.0, pickLeaf, false, 0.85, 1.4, 31);
    vb.fillSphere(2, trunkH + 6, -6, 6.0, pickLeaf, false, 0.85, 1.2, 41);
    vb.fillSphere(-3, trunkH + 15, 2, 5.5, pickLeaf, false, 0.78, 1.1, 53);
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildCrateOrRockModel(obs, zone = "SCRAPYARD") {
    const isWall = obs.kind === "WALL";
    const isStonePlatform = isWall && (zone === "HIGHGROUND" || zone === "BOSS_PLAZA");
    const isIronCrate = !isWall && zone === "SCRAPYARD";
    const u = isWall ? 0.10 : 0.05; // 可破壞掩體箱直接用真 0.05m 精雕木板凹槽與斜撐！
    const vw = Math.max(8, Math.round(obs.w / u));
    const vd = Math.max(8, Math.round(obs.d / u));
    const vh = Math.max(8, Math.round(obs.h / u));
    const key = `obs2_${obs.kind}_${isStonePlatform ? zone : (isIronCrate ? "IRON" : "DEF")}_${vw}_${vd}_${vh}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const vb = new VoxelMeshBuilder(u, 0.03);
    const ox = -Math.floor(vw / 2), oz = -Math.floor(vd / 2);
    if (isStonePlatform) {
      // 高地岩台 / 神殿石柱：階梯岩壁與頂部石板紋理（不再用貨櫃充數）
      const baseCol = zone === "BOSS_PLAZA" ? 0xD6C8AC : 0x8C9BB0;
      const topCol = zone === "BOSS_PLAZA" ? 0xEFE6D0 : 0xCBD5E1;
      const trimCol = zone === "BOSS_PLAZA" ? 0xF59E0B : 0x64748B;
      for (let x = 0; x < vw; x++) {
        for (let z = 0; z < vd; z++) {
          const edge = (x === 0 || x === vw - 1 || z === 0 || z === vd - 1);
          const inner = (x === 1 || x === vw - 2 || z === 1 || z === vd - 2);
          for (let y = 0; y < vh; y++) {
            if (y === vh - 1) {
              vb.put(ox + x, y, oz + z, (edge || inner) ? trimCol : topCol);
            } else if (edge || inner) {
              vb.put(ox + x, y, oz + z, ((x + z + y) % 5 === 0) ? trimCol : baseCol);
            }
          }
        }
      }
    } else if (isWall) {
      // 貨櫃箱：真實 1 格凹凸波浪鐵皮 + 角落防撞金屬柱
      const main = vw > vd ? 0xD97736 : 0x3B82B6;
      const dark = vw > vd ? 0xA85420 : 0x29628C;
      for (let x = 0; x < vw; x++) {
        for (let z = 0; z < vd; z++) {
          const edge = (x === 0 || x === vw - 1 || z === 0 || z === vd - 1);
          const inner = (x === 1 || x === vw - 2 || z === 1 || z === vd - 2);
          for (let y = 0; y < vh; y++) {
            if (y === vh - 1) { vb.put(ox + x, y, oz + z, (x % 3 === 0) ? dark : main); continue; }
            if (!edge && !inner) continue;
            const corner = (x <= 1 || x >= vw - 2) && (z <= 1 || z >= vd - 2);
            const rib = (x % 3 === 0 || z % 3 === 0);
            if (edge) {
              if (corner || y <= 1 || y >= vh - 2) vb.put(ox + x, y, oz + z, 0x475569);
              else if (!rib) vb.put(ox + x, y, oz + z, main);
            } else if (inner) {
              vb.put(ox + x, y, oz + z, dark);
            }
          }
        }
      }
    } else {
      // 真 0.05m 精雕戰術箱（廢料場為鉚釘鐵箱，其他區域為木板凹槽與斜撐）
      const plank = isIronCrate ? 0x64748B : 0xC89052;
      const groove = isIronCrate ? 0x475569 : 0x9C6A38;
      const frame = isIronCrate ? 0x334155 : 0x8A5A2E;
      const iron = isIronCrate ? 0x94A3B8 : 0x475569;
      for (let x = 0; x < vw; x++) {
        for (let z = 0; z < vd; z++) {
          for (let y = 0; y < vh; y++) {
            const onOuter = (x === 0 || x === vw - 1 || z === 0 || z === vd - 1 || y === 0 || y === vh - 1);
            const onInner = (x === 1 || x === vw - 2 || z === 1 || z === vd - 2 || y === 1 || y === vh - 2);
            if (!onOuter && !onInner) continue;
            const bx = (x < 3 || x >= vw - 3);
            const by = (y < 3 || y >= vh - 3);
            const bz = (z < 3 || z >= vd - 3);
            const isFrame = (bx && by) || (bx && bz) || (by && bz);
            const isCorner = bx && by && bz;
            // 對角斜撐木條（凸在外層）
            const diagX = (x === 0 || x === vw - 1) && Math.abs((y / vh) - (z / vd)) < 0.12;
            const diagZ = (z === 0 || z === vd - 1) && Math.abs((y / vh) - (x / vw)) < 0.12;
            const diagY = (y === vh - 1) && Math.abs((x / vw) - (z / vd)) < 0.12;
            if (onOuter) {
              if (isCorner) vb.put(ox + x, y, oz + z, iron);
              else if (isFrame || diagX || diagZ || diagY) vb.put(ox + x, y, oz + z, frame);
            } else if (onInner) {
              const seam = (y % 5 === 0) || (x % 5 === 0 && (y === 1 || y === vh - 2));
              vb.put(ox + x, y, oz + z, seam ? groove : plank);
            }
          }
        }
      }
    }
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildDeviceModel(kind, triggered) {
    const key = `dev2_${kind}_${triggered ? 1 : 0}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const vb = new VoxelMeshBuilder(0.05, 0.02); // 真 0.05m 精雕街頭互動裝置！
    if (kind === "CAR") {
      const bodyCol = triggered ? 0x3A3A44 : 0xE8483E;
      const stripeCol = triggered ? 0x26262E : 0xF8FAFC;
      const trimCol = triggered ? 0x1E1E24 : 0xB91C1C;
      // 4 顆精雕圓輪胎 + 銀輪框 + 輪軸點
      for (const [wx, wz] of [[-12, -16], [12, -16], [-12, 16], [12, 16]]) {
        vb.fillBox(wx - 2, 1, wz - 4, wx + 2, 5, wz + 4, 0x1E222B);
        vb.fillBox(wx - 2, 0, wz - 2, wx + 2, 6, wz + 2, 0x1E222B);
        vb.fillBox(wx - 3, 2, wz - 2, wx + 3, 4, wz + 2, 0xCBD5E1);
        vb.put(wx < 0 ? wx - 3 : wx + 3, 3, wz, 0x475569);
      }
      // 流線車身底盤 + 引擎蓋斜坡倒角 + 賽車條紋
      vb.fillBox(-13, 3, -24, 13, 11, 24, bodyCol);
      vb.fillBox(-12, 11, -22, 12, 12, 22, bodyCol);
      vb.fillBox(-3, 12, -22, 3, 12, 22, stripeCol);
      // 輪拱凹槽切出（讓輪胎立體不穿幫）
      for (const [wx, wz] of [[-13, -16], [13, -16], [-13, 16], [13, 16]]) {
        for (let dy = 3; dy <= 7; dy++) for (let dz = -5; dz <= 5; dz++) vb.del(wx, dy, wz + dz);
      }
      // 圓弧倒角車頂駕駛艙 + 雙側後照鏡
      vb.fillBox(-11, 12, -12, 11, 19, 10, stripeCol);
      vb.fillBox(-10, 20, -10, 10, 21, 8, stripeCol);
      vb.fillBox(-9, 21, -8, 9, 22, 6, bodyCol);
      vb.fillBox(-15, 13, -10, -12, 15, -8, trimCol); // 左後照鏡
      vb.fillBox(12, 13, -10, 15, 15, -8, trimCol);   // 右後照鏡
      // 內凹擋風玻璃（前/後/側）
      const glass = triggered ? 0x1E293B : 0x7DD3FC;
      vb.fillBox(-9, 13, -12, 9, 18, -12, glass);
      vb.fillBox(-9, 13, 10, 9, 18, 10, glass);
      vb.fillBox(-11, 14, -9, -11, 18, 7, triggered ? 0x1E293B : 0x38BDF8);
      vb.fillBox(11, 14, -9, 11, 18, 7, triggered ? 0x1E293B : 0x38BDF8);
      // 前水箱格柵 + 雙排氣管 + 保險桿 + 車燈
      vb.fillBox(-13, 3, -25, 13, 5, -24, 0x94A3B8);
      vb.fillBox(-13, 3, 24, 13, 5, 25, 0x94A3B8);
      for (let gx = -5; gx <= 5; gx += 2) vb.fillBox(gx, 6, -25, gx, 9, -24, 0x1E293B);
      vb.fillBox(-8, 3, 25, -6, 4, 27, 0x64748B); // 排氣管
      vb.fillBox(6, 3, 25, 8, 4, 27, 0x64748B);
      if (!triggered) {
        vb.fillBox(-11, 7, -25, -7, 10, -24, "!#FEF08A");
        vb.fillBox(7, 7, -25, 11, 10, -24, "!#FEF08A");
        vb.fillBox(-11, 7, 24, -7, 10, 25, "!#F43F5E");
        vb.fillBox(7, 7, 24, 11, 10, 25, "!#F43F5E");
      }
    } else if (kind === "HYDRANT") {
      const c = triggered ? 0x38BDF8 : 0xEF4444;
      vb.fillCyl(0, 0, 2, 0, 6.0, 0x64748B);
      vb.fillCyl(0, 2, 4, 0, 4.8, 0x94A3B8);
      vb.fillCyl(0, 4, 18, 0, 3.8, c);
      vb.fillBox(-7, 10, -2, 7, 14, 2, 0xCBD5E1);
      vb.fillBox(-8, 11, -1, -7, 13, 1, 0x475569);
      vb.fillBox(7, 11, -1, 8, 13, 1, 0x475569);
      vb.fillBox(-2, 10, 3, 2, 14, 6, 0xCBD5E1);
      vb.fillCyl(0, 18, 21, 0, 5.2, c);
      vb.fillCyl(0, 21, 24, 0, 3.2, c);
      vb.fillCyl(0, 24, 26, 0, 1.8, 0xE2E8F0);
      if (triggered) vb.fillCyl(0, 26, 38, 0, 2.4, "!#7DD3FC");
    } else {
      // WIRE 高壓電箱與電線桿（帶變壓箱門、警告標誌、瓷瓶礙子）
      vb.fillBox(-6, 0, -6, 6, 18, 6, 0x64748B);
      vb.fillBox(-5, 2, 6, 5, 16, 7, 0x475569);
      vb.fillBox(-2, 8, 7, 2, 12, 7, "!#FACC15"); // 高壓電警告燈
      vb.fillCyl(0, 18, 50, 0, 2.2, 0x475569);
      vb.fillBox(-14, 42, -2, 14, 45, 2, 0x94A3B8);
      vb.fillBox(-10, 36, -1, 10, 38, 1, 0x64748B);
      for (const ix of [-12, 0, 12]) {
        vb.fillCyl(ix, 45, 49, 0, 1.5, triggered ? "!#FEF08A" : "!#FACC15");
      }
    }
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true, outline: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildVendingMachineModel() {
    const key = "vending2_005";
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
    const vb = new VoxelMeshBuilder(0.05, 0.015);
    // 帶倒角外框 + 內凹商品櫥窗 + 3 層立體飲料罐 + 內凹取物槽 + 頂部發光燈箱
    vb.fillBox(-12, 0, -9, 12, 44, 8, 0x2563EB);
    vb.fillBox(-12, 0, 8, 12, 44, 10, 0x1D4ED8);
    // 挖空櫥窗與取物口呈現真實 2 格景深凹槽！
    for (let x = -9; x <= 4; x++) for (let y = 16; y <= 37; y++) { vb.del(x, y, 10); vb.del(x, y, 9); }
    for (let x = -9; x <= 9; x++) for (let y = 4; y <= 12; y++) { vb.del(x, y, 10); vb.del(x, y, 9); }
    vb.fillBox(-9, 16, 8, 4, 37, 8, "!#E0F2FE"); // 內層背光板
    vb.fillBox(-9, 4, 8, 9, 12, 8, 0x0F172A);    // 內層取物黑槽
    // 3 層層架 + 立體彩色瓶罐
    for (let row = 0; row < 3; row++) {
      const y = 17 + row * 7;
      vb.fillBox(-9, y, 9, 4, y, 9, 0x94A3B8);
      vb.fillBox(-8, y + 1, 9, -6, y + 4, 9, "!#F97316");
      vb.fillBox(-4, y + 1, 9, -2, y + 4, 9, "!#4ADE80");
      vb.fillBox(0, y + 1, 9, 2, y + 4, 9, "!#FACC15");
    }
    // 投幣面板與按鈕
    vb.fillBox(6, 17, 9, 10, 36, 10, 0x0F172A);
    vb.fillBox(7, 29, 10, 9, 33, 10, "!#38BDF8");
    vb.fillBox(7, 24, 10, 9, 26, 10, "!#FACC15");
    vb.fillBox(7, 20, 10, 9, 21, 10, "!#F43F5E");
    // 頂部階梯倒角發光招牌燈箱
    vb.fillBox(-11, 44, -9, 11, 50, 9, 0xF8FAFC);
    vb.fillBox(-10, 51, -8, 10, 51, 8, 0xE2E8F0);
    vb.fillBox(-9, 45, 9, 9, 49, 10, "!#FACC15");
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true, outline: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildAirdropModel(landed) {
    const key = `airdrop_${landed ? 1 : 0}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    vb.fillBox(-12, 0, -12, 12, 20, 12, 0xDC2626);
    vb.fillBox(-13, 0, -13, 13, 3, 13, 0xFACC15);
    vb.fillBox(-13, 18, -13, 13, 21, 13, 0xFACC15);
    vb.fillBox(-3, 4, -13, 3, 17, 13, 0xF8FAFC);
    vb.fillBox(-13, 4, -3, 13, 17, 3, 0xF8FAFC);
    vb.fillBox(-3, 21, -3, 3, 24, 3, "!#FACC15");
    if (!landed) {
      vb.fillSphere(0, 42, 0, 18, 0xF8FAFC, false, 0.55);
      for (const [sx, sz] of [[-12, -12], [12, -12], [-12, 12], [12, 12]]) {
        for (let y = 21; y <= 38; y += 2) vb.put(sx, y, sz, 0xCBD5E1);
      }
    }
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true, outline: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildLootDropModel(kind) {
    const key = `loot2_${kind}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    if (kind === "POWER") {
      // 真 0.05m 菱形多面體海克斯晶簇（中心主晶 + 四周斜晶 + 暗金底座）
      vb.fillCyl(0, 0, 2, 0, 6.0, 0x334155);
      for (let y = 2; y <= 18; y++) {
        const r = y < 10 ? (y - 1) * 0.55 : (19 - y) * 0.55;
        vb.fillCyl(0, y, y, 0, r, y > 13 || y < 5 ? "!#F5D0FE" : "!#A855F7");
      }
      vb.fillBox(-6, 2, -2, -4, 9, 0, "!#C084FC");
      vb.fillBox(4, 2, 0, 6, 8, 2, "!#C084FC");
    } else if (kind === "ARMOR") {
      // 真 0.05m 雙色戰術裝備箱（凸出頂部提把 + 兩側鎖扣 + 防撞凹槽）
      vb.fillBox(-9, 0, -6, 9, 10, 6, 0x0284C7);
      vb.fillBox(-10, 0, -7, 10, 2, 7, 0x334155);
      vb.fillBox(-10, 9, -7, 10, 11, 7, 0x38BDF8);
      // 凸出雙鎖扣
      vb.fillBox(-6, 5, -7, -4, 9, 7, "!#FACC15");
      vb.fillBox(4, 5, -7, 6, 9, 7, "!#FACC15");
      // 頂部中空提把
      vb.fillBox(-4, 11, -1, -3, 14, 1, 0x1E293B);
      vb.fillBox(3, 11, -1, 4, 14, 1, 0x1E293B);
      vb.fillBox(-4, 14, -1, 4, 15, 1, 0xCBD5E1);
    } else if (kind === "FINISHER") {
      // 真 0.05m 必殺能量核心球 + 雙軸旋轉約束環
      vb.fillSphere(0, 9, 0, 4.5, "!#F43F5E");
      vb.fillSphere(0, 9, 0, 2.4, "!#FEF08A");
      for (let a = 0; a < 16; a++) {
        const th = (a / 16) * Math.PI * 2;
        vb.put(Math.round(Math.cos(th) * 7), 9, Math.round(Math.sin(th) * 7), 0xFACC15);
        vb.put(Math.round(Math.cos(th) * 7), 9 + Math.round(Math.sin(th) * 7), 0, 0xE2E8F0);
      }
    } else {
      // 終極強化器：階梯金座 + 懸浮白熱菱晶
      vb.fillBox(-7, 0, -7, 7, 3, 7, 0xB45309);
      vb.fillBox(-5, 3, -5, 5, 6, 5, 0xFACC15);
      for (let y = 7; y <= 21; y++) {
        const r = y < 14 ? (y - 6) * 0.65 : (22 - y) * 0.65;
        vb.fillCyl(0, y, y, 0, r, y > 16 ? "!#FFFFFF" : "!#FDE047");
      }
    }
    const mesh = vb.buildMesh({ castShadow: false, receiveShadow: false, outline: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  // ============================================================================
  // 4. 0.05m 半尺寸高精度大頭微體素角色 + 武器 + 裝甲 + 怪物（對齊 Chibi 2:3 黃金比例）
  // ============================================================================
  const FIGHTER_PALETTES = [
    { main: 0x3B82F6, sub: 0x1D4ED8, accent: 0x93C5FD, glow: "!#38BDF8", ring: 0x38BDF8 }, // 1 藍
    { main: 0xEF4444, sub: 0xB91C1C, accent: 0xFCA5A5, glow: "!#FB7185", ring: 0xF43F5E }, // 2 紅
    { main: 0x22C55E, sub: 0x15803D, accent: 0x86EFAC, glow: "!#4ADE80", ring: 0x22C55E }, // 3 綠
    { main: 0xA855F7, sub: 0x7E22CE, accent: 0xD8B4FE, glow: "!#E879F9", ring: 0xC084FC }, // 4 紫
    { main: 0xF59E0B, sub: 0xB45309, accent: 0xFDE68A, glow: "!#FACC15", ring: 0xF59E0B }, // 5 金
    { main: 0x06B6D4, sub: 0x0E7490, accent: 0xA5F3FC, glow: "!#22D3EE", ring: 0x06B6D4 }, // 6 青
    { main: 0xF97316, sub: 0xC2410C, accent: 0xFDBA74, glow: "!#FB923C", ring: 0xF97316 }, // 7 橘
    { main: 0xEC4899, sub: 0xBE185D, accent: 0xF9A8D4, glow: "!#F472B6", ring: 0xEC4899 }, // 8 粉
    { main: 0x84CC16, sub: 0x4D7C0F, accent: 0xD9F99D, glow: "!#A3E635", ring: 0x84CC16 }, // 9 萊姆
    { main: 0xE2E8F0, sub: 0x64748B, accent: 0xF8FAFC, glow: "!#FFFFFF", ring: 0xE2E8F0 }, // 10 白
  ];

  // 角色專用材質（支援受擊暖白提亮 uFlash 與隱身透明度，同 soccer-train/web/main.js）
  function createCharacterMaterial() {
    const mat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.78,
      metalness: 0.05,
    });
    mat.userData.uFlash = { value: 0.0 };
    mat.userData.uTint = { value: new THREE.Color(0xffffff) };
    mat.onBeforeCompile = (sh) => {
      sh.uniforms.uFlash = mat.userData.uFlash;
      sh.uniforms.uTint = mat.userData.uTint;
      sh.fragmentShader = "uniform float uFlash;\nuniform vec3 uTint;\n" + sh.fragmentShader;
      sh.fragmentShader = sh.fragmentShader.replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        diffuseColor.rgb *= uTint;
        totalEmissiveRadiance += vec3(1.0, 0.96, 0.86) * uFlash * 0.95;`
      );
    };
    mat.customProgramCacheKey = () => "charMatV2";
    return mat;
  }

  // 0.05m 真實 Armor 武器微體素精雕（100% 對齊 engine/pools.py 全部 28 種真實 ID）
  function buildWeaponMesh(weaponId, matteMat) {
    const vb = new VoxelMeshBuilder(0.05, 0.015);
    const id = weaponId || "";
    if (id === "finisher_sword") {
      // 必殺劍：立體翼形金護手 + 雙刃階梯劍身 + 中央發光血槽 + 銳利劍尖
      vb.fillBox(-1, -5, -1, 1, 2, 1, 0x334155);
      vb.fillBox(-2, -6, -2, 2, -5, 2, 0xFACC15);
      vb.fillBox(-6, 2, -2, 6, 4, 2, 0xFACC15);
      vb.fillBox(-7, 3, -1, -6, 5, 1, "!#FEF08A");
      vb.fillBox(6, 3, -1, 7, 5, 1, "!#FEF08A");
      vb.fillBox(-3, 5, -1, 3, 24, 1, 0xCBD5E1);
      vb.fillBox(-1, 5, -1, 1, 27, 1, "!#38BDF8");
      vb.fillBox(-2, 25, 0, 2, 28, 0, 0xE2E8F0);
      vb.fillBox(-1, 29, 0, 1, 31, 0, "!#FFFFFF");
    } else if (id === "reaper_scythe") {
      // 必殺鐮刀：長曲柄 + 骷髏金屬套環 + 雙層彎弧紅光鋸齒鐮刃！
      vb.fillBox(-1, -8, -1, 1, 30, 1, 0x1E293B);
      vb.fillBox(-2, 25, -2, 2, 29, 2, 0x64748B);
      for (let i = 0; i <= 18; i++) {
        const yOff = Math.round(29 - (i * i) / 36);
        const thick = i < 12 ? 3 : (i < 16 ? 2 : 1);
        vb.fillBox(2 + i, yOff - thick, -1, 2 + i, yOff, 1, 0xCBD5E1);
        vb.put(2 + i, yOff - thick - 1, 0, "!#F43F5E");
        if (i > 4 && i < 15 && i % 3 === 0) vb.put(2 + i, yOff + 1, 0, 0x94A3B8);
      }
    } else if (id === "stretch_spear" || id === "bounce_staff") {
      // 伸縮槍 / 彈跳長棍：分段伸縮金屬環 + 鋒利稜形槍頭（或雙端彈簧環）
      const isStaff = id === "bounce_staff";
      vb.fillBox(-1, -10, -1, 1, 28, 1, isStaff ? 0x22C55E : 0x92400E);
      for (let y = 0; y <= 24; y += 6) vb.fillBox(-2, y, -2, 2, y + 1, 2, 0xFACC15);
      if (isStaff) {
        vb.fillBox(-3, 27, -3, 3, 31, 3, "!#4ADE80");
        vb.fillBox(-3, -12, -3, 3, -9, 3, "!#4ADE80");
      } else {
        vb.fillBox(-3, 27, -1, 3, 31, 1, 0xE2E8F0);
        vb.fillBox(-2, 32, -1, 2, 36, 1, "!#67E8F9");
        vb.fillBox(-1, 37, 0, 1, 40, 0, "!#FFFFFF");
      }
    } else if (id === "breaker_hammer") {
      // 破壞槌：倒角八角重鎚頭 + 雙側亮橘能量撞擊面 + 釘刺
      vb.fillBox(-1, -6, -1, 1, 22, 1, 0x78350F);
      vb.fillBox(-8, 17, -4, 8, 27, 4, 0x475569);
      vb.fillBox(-7, 16, -5, 7, 28, 5, 0x64748B);
      vb.fillBox(-9, 18, -3, -8, 26, 3, "!#F97316");
      vb.fillBox(8, 18, -3, 9, 26, 3, "!#F97316");
      vb.fillBox(-2, 28, -2, 2, 30, 2, 0xFACC15);
    } else if (id === "pew_bow") {
      // 咻咻弓：優美弧形雙層弓臂 + 發光弓弦 + 搭弦光箭！
      for (let y = -15; y <= 15; y++) {
        const z = Math.round(7 - (y * y) / 28);
        vb.fillBox(-1, y, z, 1, y, z + 1, Math.abs(y) > 10 ? 0xFACC15 : 0xB45309);
      }
      vb.fillBox(0, -14, -1, 0, 14, -1, "!#38BDF8"); // 發光弓弦
      vb.fillBox(0, 0, -1, 0, 0, 12, "!#FEF08A");    // 搭弦光箭
      vb.fillBox(-1, 0, 10, 1, 0, 13, "!#FFFFFF");
    } else if (id === "triple_cannon") {
      // 三連結炮：品字型三管重砲 + 散熱鰭片 + 發光砲口！
      vb.fillBox(-5, -2, -3, 5, 10, 5, 0x334155);
      for (const [cx, cz] of [[-3, 0], [3, 0], [0, 3]]) {
        vb.fillCyl(cx, 8, 24, cz, 2.0, 0x475569);
        vb.fillCyl(cx, 22, 25, cz, 1.4, "!#F97316");
      }
      vb.fillBox(-6, 14, -3, 6, 16, 6, 0xFACC15); // 束砲箍環
    } else if (id === "flamethrower") {
      // 噴火槍：雙橘紅燃料罐 + 長噴火管 + 熾熱點火口
      vb.fillBox(-3, -2, -2, 3, 18, 3, 0x334155);
      vb.fillCyl(-4, 2, 12, 0, 2.2, 0xEA580C);
      vb.fillCyl(4, 2, 12, 0, 2.2, 0xEA580C);
      vb.fillCyl(0, 18, 25, 0, 2.0, 0x64748B);
      vb.fillBox(-1, 25, -1, 1, 27, 1, "!#FEF08A");
    } else if (id === "clumsy_musket") {
      // 笨火槍：木質槍托 + 喇叭型寬口鐵砲管
      vb.fillBox(-2, -6, -4, 2, 4, 1, 0x92400E);
      vb.fillBox(-2, 4, -2, 2, 18, 2, 0x475569);
      vb.fillBox(-4, 17, -4, 4, 21, 4, 0x64748B);
      vb.fillBox(-2, 19, -2, 2, 21, 2, 0x0F172A);
    } else if (id === "agile_whip") {
      // 靈動鞭：護手握柄 + S 型捲曲青光能量鞭身
      vb.fillBox(-1, -4, -1, 1, 4, 1, 0x475569);
      for (let i = 0; i < 22; i++) {
        const x = Math.round(Math.sin(i * 0.45) * 4.5);
        vb.fillBox(x, 4 + i, 0, x + 1, 5 + i, 1, i % 3 === 0 ? "!#4ADE80" : 0x16A34A);
      }
    } else if (id === "stun_baton") {
      // 電擊棒：絕緣握把 + 雙叉高壓電弧尖端
      vb.fillBox(-1, -4, -1, 1, 16, 1, 0x1E293B);
      vb.fillBox(-2, 14, -2, 2, 18, 2, 0xFACC15);
      vb.fillBox(-3, 18, 0, -2, 24, 1, "!#FEF08A");
      vb.fillBox(2, 18, 0, 3, 24, 1, "!#FEF08A");
    } else if (id === "poison_dagger") {
      // 毒匕首：彎刃淬毒綠光短刃
      vb.fillBox(-1, -3, -1, 1, 2, 1, 0x1E293B);
      vb.fillBox(-3, 2, -1, 3, 3, 1, 0x64748B);
      vb.fillBox(-2, 4, 0, 1, 14, 0, 0xCBD5E1);
      vb.fillBox(1, 5, 0, 2, 16, 0, "!#4ADE80");
    } else if (id === "hypnosis_flute") {
      // 催眠笛：紫金長笛 + 發光音孔
      vb.fillBox(-1, -6, -1, 1, 20, 1, 0xFACC15);
      for (let y = 0; y <= 14; y += 4) vb.put(0, y, -2, "!#C084FC");
      vb.fillBox(-2, 19, -2, 2, 22, 2, "!#E879F9");
    } else if (id === "impact_shield" || id === "immortal_rock_shield") {
      // 衝擊盾 / 不滅巖盾：六角倒角巨盾 + 中央凸紋能量核
      const isRock = id === "immortal_rock_shield";
      vb.fillBox(-8, -4, -2, 8, 16, 1, isRock ? 0x78716C : 0x2563EB);
      vb.fillBox(-6, -6, -2, 6, 18, 1, isRock ? 0x57534E : 0x1D4ED8);
      vb.fillBox(-9, -2, -1, 9, 14, 0, 0xFACC15);
      vb.fillBox(-3, 3, -3, 3, 9, -2, isRock ? "!#F59E0B" : "!#38BDF8");
    } else if (id === "mole_claws" || id === "creation_gauntlet") {
      // 鼴鼠爪 / 造物拳套：巨型裝甲拳套 + 三支發光銳爪
      const isGauntlet = id === "creation_gauntlet";
      vb.fillBox(-4, -2, -4, 4, 7, 4, isGauntlet ? 0xF59E0B : 0x78350F);
      vb.fillBox(-4, 7, -2, -3, 15, 2, isGauntlet ? "!#FEF08A" : 0xCBD5E1);
      vb.fillBox(-1, 7, -2, 1, 17, 2, isGauntlet ? "!#FFFFFF" : 0xE2E8F0);
      vb.fillBox(3, 7, -2, 4, 15, 2, isGauntlet ? "!#FEF08A" : 0xCBD5E1);
    } else {
      // 無武器時的精緻變身戰術拳套
      vb.fillBox(-3, -1, -3, 3, 5, 3, 0x334155);
      vb.fillBox(-3, 4, -3, 3, 6, 3, "!#38BDF8");
    }
    return vb.buildMesh({ castShadow: true, receiveShadow: false, outline: true, matteMat });
  }

  // 腳底柔邊接觸陰影 + 陣營光環（對齊 soccer-train/web/main.js blobMaterial）
  const contactShadowGeo = new THREE.PlaneGeometry(1.9, 1.9);
  contactShadowGeo.rotateX(-Math.PI / 2);
  const contactShadowMat = new THREE.ShaderMaterial({
    uniforms: {},
    vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
    fragmentShader: `
      varying vec2 vUv;
      void main(){
        float d = length(vUv - 0.5) * 2.0;
        float a = smoothstep(1.0, 0.25, d) * 0.42;
        gl_FragColor = vec4(0.10, 0.12, 0.20, a);
      }
    `,
    transparent: true,
    depthWrite: false,
  });
  const footRingGeo = new THREE.RingGeometry(0.72, 0.92, 24);
  footRingGeo.rotateX(-Math.PI / 2);

  // 升級：多層階梯狀 0.08m 體素冰晶牢籠（底部寬、頂部帶 4 根不等高銳利冰稜柱）
  function buildIceCageGeo() {
    const vb = new VoxelMeshBuilder(0.08, 0.01);
    vb.fillBox(-7, 0, -7, 7, 3, 7, 0x7DD3FC);
    vb.fillBox(-6, 4, -6, 6, 14, 6, 0xBAE6FD);
    vb.fillBox(-5, 15, -5, 5, 20, 5, 0xE0F2FE);
    // 4 根頂部錯落冰稜尖柱
    vb.fillBox(-5, 21, -5, -3, 25, -3, 0xFFFFFF);
    vb.fillBox(3, 21, -5, 5, 24, -3, 0xE0F2FE);
    vb.fillBox(-5, 21, 3, -3, 23, 5, 0xE0F2FE);
    vb.fillBox(3, 21, 3, 5, 26, 5, 0xFFFFFF);
    // 底座外圍斜插冰刺
    vb.fillBox(-9, 0, -2, -8, 6, 2, 0x38BDF8);
    vb.fillBox(8, 0, -2, 9, 5, 2, 0x38BDF8);
    vb.fillBox(-2, 0, -9, 2, 7, -8, 0x7DD3FC);
    vb.fillBox(-2, 0, 8, 2, 5, 9, 0x7DD3FC);
    return vb._buildGeometry(false);
  }
  const frozenBlockGeo = buildIceCageGeo();
  const frozenBlockMat = new THREE.MeshStandardMaterial({
    vertexColors: true, transparent: true, opacity: 0.58, roughness: 0.14, metalness: 0.12,
    emissive: 0x0EA5E9, emissiveIntensity: 0.22,
  });

  // 暈眩頭頂 3D 體素星（STUN）、睡眠立體 Z 標記（SLEEP）、潮濕/中毒腳下光環
  const statusStarGeo = (() => {
    const vb = new VoxelMeshBuilder(0.05, 0.01);
    vb.fillBox(-2, 0, 0, 2, 0, 0, 0xFEF08A);
    vb.fillBox(0, -2, 0, 0, 2, 0, 0xFEF08A);
    vb.fillBox(0, 0, -2, 0, 0, 2, 0xFEF08A);
    vb.fillBox(-1, -1, -1, 1, 1, 1, 0xFFFFFF);
    return vb._buildGeometry(false);
  })();
  const statusStarMat = new THREE.MeshBasicMaterial({ color: 0xFACC15 });

  const sleepZGeo = (() => {
    const vb = new VoxelMeshBuilder(0.055, 0.01);
    vb.fillBox(-2, 3, 0, 2, 3, 0, 0xE9D5FF);
    vb.put(1, 2, 0, 0xC084FC);
    vb.put(0, 1, 0, 0xC084FC);
    vb.put(-1, 0, 0, 0xC084FC);
    vb.fillBox(-2, -1, 0, 2, -1, 0, 0xE9D5FF);
    return vb._buildGeometry(false);
  })();
  const sleepZMat = new THREE.MeshBasicMaterial({ color: 0xDDD6FE });

  const statusAuraGeo = new THREE.RingGeometry(0.95, 1.22, 20);
  statusAuraGeo.rotateX(-Math.PI / 2);
  const wetAuraMat = new THREE.MeshBasicMaterial({ color: 0x38BDF8, transparent: true, opacity: 0.65, side: THREE.DoubleSide, depthWrite: false });
  const poisonAuraMat = new THREE.MeshBasicMaterial({ color: 0xA855F7, transparent: true, opacity: 0.62, side: THREE.DoubleSide, depthWrite: false });
  const lightningUnitGeo = new THREE.BoxGeometry(1, 1, 1);
  const lightningYellowMat = new THREE.MeshBasicMaterial({ color: 0xFACC15 });
  const lightningWhiteMat = new THREE.MeshBasicMaterial({ color: 0xFFFFFF });

  // 共享資源白名單（disposeRig 絕對不誤刪）
  const PROTECTED_GEOS = new Set([contactShadowGeo, footRingGeo, frozenBlockGeo, statusStarGeo, sleepZGeo, statusAuraGeo, lightningUnitGeo]);
  const PROTECTED_MATS = new Set([sharedMatteMat, sharedEmissiveMat, sharedOutlineMat, contactShadowMat, frozenBlockMat, statusStarMat, sleepZMat, wetAuraMat, poisonAuraMat, lightningYellowMat, lightningWhiteMat]);

  function disposeRig(rig) {
    if (!rig) return;
    rig.traverse((child) => {
      if (child.isMesh) {
        if (child.geometry && !PROTECTED_GEOS.has(child.geometry)) {
          child.geometry.dispose();
        }
        if (child.material) {
          const mats = Array.isArray(child.material) ? child.material : [child.material];
          mats.forEach((m) => { if (m && !PROTECTED_MATS.has(m)) m.dispose(); });
        }
      }
    });
  }

  // 100% 對齊 engine/pools.py 的 24 種真實 Power 專屬配色與剪影特徵表
  function getPowerVisualSpec(pid, fallbackPal) {
    const specs = {
      // 主題一：元素（5）
      fire_bird:     { main: 0xEF4444, sub: 0xB91C1C, accent: 0xFACC15, visor: "!#FEF08A", crest: "fire_bird", back: "fire_wings" },
      wood_turtle:   { main: 0x22C55E, sub: 0x15803D, accent: 0x86EFAC, visor: "!#BBF7D0", crest: "leaf_horn", back: "turtle_shell" },
      earth_dragon:  { main: 0xB45309, sub: 0x78350F, accent: 0xF59E0B, visor: "!#FDE047", crest: "dragon_horns", back: "tail_spikes" },
      metal_lion:    { main: 0xCBD5E1, sub: 0x64748B, accent: 0xFACC15, visor: "!#38BDF8", crest: "lion_mane", back: "cape" },
      water_dragon:  { main: 0x0EA5E9, sub: 0x0369A1, accent: 0x7DD3FC, visor: "!#E0F2FE", crest: "water_horns", back: "fin_pack" },
      // 主題二：PSY（6）
      invisible:     { main: 0x6366F1, sub: 0x3730A3, accent: 0xA5B4FC, visor: "!#38BDF8", crest: "psy_halo", back: "cape" },
      stretch:       { main: 0xEC4899, sub: 0x9D174D, accent: 0xF9A8D4, visor: "!#FEF08A", crest: "v_crest", back: "none" },
      giant_strength:{ main: 0xEA580C, sub: 0x9A3412, accent: 0xFDBA74, visor: "!#FEF08A", crest: "heavy_helm", back: "thruster" },
      mind_read:     { main: 0x8B5CF6, sub: 0x5B21B6, accent: 0xDDD6FE, visor: "!#E879F9", crest: "third_eye", back: "psy_ring" },
      blink:         { main: 0x06B6D4, sub: 0x155E75, accent: 0x67E8F9, visor: "!#FFFFFF", crest: "psy_halo", back: "fin_pack" },
      telekinesis:   { main: 0xA855F7, sub: 0x6B21A8, accent: 0xE9D5FF, visor: "!#F0ABFC", crest: "third_eye", back: "psy_ring" },
      // 主題三：機械（4）
      motor:         { main: 0xEAB308, sub: 0x854D0E, accent: 0xFEF08A, visor: "!#38BDF8", crest: "mech_antenna", back: "exhaust" },
      engine_core:   { main: 0xF97316, sub: 0x7C2D12, accent: 0xFDBA74, visor: "!#FEF08A", crest: "mech_antenna", back: "thruster" },
      iron_shell:    { main: 0x64748B, sub: 0x334155, accent: 0xCBD5E1, visor: "!#38BDF8", crest: "heavy_helm", back: "armor_pack" },
      circuit:       { main: 0x0284C7, sub: 0x0C4A6E, accent: 0xFACC15, visor: "!#FEF08A", crest: "lightning_fin", back: "coil_pack" },
      // 主題四：野獸（5）
      forest_cat:    { main: 0x10B981, sub: 0x065F46, accent: 0xA7F3D0, visor: "!#FEF08A", crest: "cat_ears", back: "tail" },
      killer_rabbit: { main: 0xF43F5E, sub: 0x9F1239, accent: 0xF8FAFC, visor: "!#FEF08A", crest: "rabbit_ears", back: "rabbit_tail" },
      silent_eagle:  { main: 0x0284C7, sub: 0x1E3A8A, accent: 0xE0F2FE, visor: "!#FACC15", crest: "eagle_beak", back: "eagle_wings" },
      deadly_snake:  { main: 0x65A30D, sub: 0x365314, accent: 0xBEF264, visor: "!#FACC15", crest: "cobra_hood", back: "tail" },
      bloody_wolf:   { main: 0x991B1B, sub: 0x450A0A, accent: 0xFCA5A5, visor: "!#FEF08A", crest: "wolf_ears", back: "tail_spikes" },
      // 主題五：高級 T3（4）
      time_power:    { main: 0x6366F1, sub: 0x312E81, accent: 0xFACC15, visor: "!#FEF08A", crest: "crown", back: "clock_wheel" },
      perfect_lion:  { main: 0xF59E0B, sub: 0xB45309, accent: 0xFEF08A, visor: "!#FFFFFF", crest: "lion_mane", back: "royal_cape" },
      chaos_qilin:   { main: 0x9333EA, sub: 0x4C1D95, accent: 0xFACC15, visor: "!#67E8F9", crest: "qilin_horns", back: "coil_pack" },
      absolute_iron: { main: 0x475569, sub: 0x1E293B, accent: 0xF97316, visor: "!#EF4444", crest: "tank_turret", back: "armor_pack" },
    };
    return specs[pid] || { main: fallbackPal.main, sub: fallbackPal.sub, accent: fallbackPal.accent, visor: fallbackPal.glow, crest: "v_crest", back: "none" };
  }

  const WEAPON_ID_SET = new Set([
    "finisher_sword", "reaper_scythe", "stretch_spear", "bounce_staff", "agile_whip",
    "stun_baton", "mole_claws", "poison_dagger", "impact_shield", "immortal_rock_shield",
    "breaker_hammer", "creation_gauntlet", "hypnosis_flute", "pew_bow", "shotgun_arm",
    "laser_gun", "flamethrower", "triple_cannon", "energy_gun",
  ]);
  const PASSIVE_ARMOR_ACCENTS = {
    fire_armor: 0xF97316,
    water_armor: 0x38BDF8,
    electric_armor: 0xFACC15,
    wind_armor: 0x4ADE80,
    ice_armor: 0x67E8F9,
    holy_armor: 0xFEF08A,
    reinforce_armor: 0x94A3B8,
    blink_boots: 0x38BDF8,
    clairvoyance: 0xC084FC,
    reflect_cloak: 0xA855F7,
  };

  function buildFighterRig(fighter, idx) {
    const pal = FIGHTER_PALETTES[idx % FIGHTER_PALETTES.length];
    const isHumanForm = fighter.form === "HUMAN";
    const isSpecial = Boolean(fighter.special_form || fighter.form === "SPECIAL");
    const pid = fighter.power_id || "";
    const armors = fighter.armor_ids || fighter.armors || [];
    const pSpec = getPowerVisualSpec(pid, pal);
    const matteMat = createCharacterMaterial();

    const root = new THREE.Group();
    // bodyRoot 隨飛行/跳躍高度垂直上浮；shadowDisc/footRing/wetRing/poisonRing 永遠留於真實地面！
    const bodyRoot = new THREE.Group();
    const bodyTilt = new THREE.Group();
    bodyRoot.add(bodyTilt);
    root.add(bodyRoot);

    // 腳底陰影盤 + 隊伍色光環（留在地面，隨升空高度縮小變淡！）
    const shadowDisc = new THREE.Mesh(contactShadowGeo, contactShadowMat);
    shadowDisc.position.y = 0.03;
    root.add(shadowDisc);

    const ringMat = new THREE.MeshBasicMaterial({
      color: isSpecial ? 0xFACC15 : pal.ring,
      transparent: true, opacity: 0.88, side: THREE.DoubleSide, depthWrite: false,
    });
    const footRing = new THREE.Mesh(footRingGeo, ringMat);
    footRing.position.y = 0.05;
    root.add(footRing);

    const iceCage = new THREE.Mesh(frozenBlockGeo, frozenBlockMat);
    iceCage.position.y = 0.02;
    iceCage.visible = false;
    bodyRoot.add(iceCage);

    // 異常狀態 3D 附件：暈眩旋轉星環（STUN）、睡眠 Z 標記（SLEEP）、潮濕/中毒腳下光環
    const stunRing = new THREE.Group();
    stunRing.position.y = 2.45;
    stunRing.visible = false;
    for (let si = 0; si < 3; si++) {
      const ang = (si * Math.PI * 2) / 3;
      const sm = new THREE.Mesh(statusStarGeo, statusStarMat);
      sm.position.set(Math.cos(ang) * 0.55, 0, Math.sin(ang) * 0.55);
      stunRing.add(sm);
    }
    bodyRoot.add(stunRing);

    const sleepZ = new THREE.Mesh(sleepZGeo, sleepZMat);
    sleepZ.position.set(0.45, 2.35, 0);
    sleepZ.visible = false;
    bodyRoot.add(sleepZ);

    const wetRing = new THREE.Mesh(statusAuraGeo, wetAuraMat);
    wetRing.position.y = 0.06;
    wetRing.visible = false;
    root.add(wetRing);

    const poisonRing = new THREE.Mesh(statusAuraGeo, poisonAuraMat);
    poisonRing.position.y = 0.07;
    poisonRing.visible = false;
    root.add(poisonRing);

    const xrayMat = new THREE.MeshBasicMaterial({ color: 0xC084FC, transparent: true, opacity: 0.45, side: THREE.DoubleSide, depthWrite: false });
    const xrayRing = new THREE.Mesh(statusAuraGeo, xrayMat);
    xrayRing.position.y = 0.09;
    xrayRing.visible = false;
    root.add(xrayRing);

    const invulnMat = new THREE.MeshBasicMaterial({ color: 0xFACC15, transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false });
    const invulnRing = new THREE.Mesh(statusAuraGeo, invulnMat);
    invulnRing.position.y = 0.11;
    invulnRing.visible = false;
    bodyRoot.add(invulnRing);

    const skin = 0xFAD4B8;
    const suitMain = isHumanForm ? 0xE2E8F0 : (isSpecial ? 0xFACC15 : pSpec.main);
    const suitSub  = isHumanForm ? 0x475569 : (isSpecial ? 0xB45309 : pSpec.sub);
    const accent   = isHumanForm ? 0x94A3B8 : (isSpecial ? 0xFEF08A : pSpec.accent);
    const visor    = isHumanForm ? 0x1E293B : (isSpecial ? "!#FFFFFF" : pSpec.visor);

    // 1. 軀幹（真 0.05m 精雕：倒角胸甲 + 分件腹甲 + 立體變身器扣環 + 專屬背部裝備！）
    const torsoVb = new VoxelMeshBuilder(0.05, 0.015);
    // 收腰與倒角軀幹輪廓
    torsoVb.fillBox(-5, 2, -4, 5, 11, 4, suitMain);
    torsoVb.fillBox(-4, 0, -3, 4, 2, 3, suitSub); // 收腰腰帶
    torsoVb.fillBox(-5, 1, -4, 5, 2, 4, suitSub);
    // 正面立體變身器扣環（帶外框與核心燈）
    torsoVb.fillBox(-3, 0, -5, 3, 3, -4, isHumanForm ? 0x64748B : 0x1E293B);
    torsoVb.fillBox(-2, 1, -5, 2, 2, -5, isHumanForm ? 0xCBD5E1 : "!#FACC15");

    if (!isHumanForm) {
      // 凸出分件胸甲 + 內凹胸口能量核 + 鎖骨飾條
      torsoVb.fillBox(-5, 6, -5, 5, 10, -4, suitSub);
      torsoVb.fillBox(-4, 7, -5, 4, 9, -5, suitMain);
      torsoVb.del(-1, 8, -5); torsoVb.del(0, 8, -5); torsoVb.del(1, 8, -5);
      torsoVb.fillBox(-1, 7, -4, 1, 9, -4, visor);
      torsoVb.fillBox(-4, 11, -3, 4, 12, 3, accent); // 領口護頸
      // 腹甲橫條細節
      torsoVb.fillBox(-3, 4, -5, 3, 4, -4, accent);

      // 依 Power 打造專屬背部結構（龜殼 / 時鐘輪 / 排氣管 / 反應爐 / 獸尾 / 披風）
      const back = armors.includes("reflect_cloak") ? "royal_cape" : pSpec.back;
      if (back === "turtle_shell") {
        torsoVb.fillSphere(0, 6, 6, 6.2, (x, y, z) => (Math.abs(x) % 3 === 0 ? 0x14532D : 0x16A34A), false, 1.15);
        torsoVb.fillBox(-6, 1, 4, 6, 2, 7, 0xD4AE78);
      } else if (back === "clock_wheel") {
        // 時間之力：背後金色齒輪時鐘環 + 指針！
        for (let a = 0; a < 16; a++) {
          const th = (a / 16) * Math.PI * 2;
          torsoVb.put(Math.round(Math.cos(th) * 9), 9 + Math.round(Math.sin(th) * 9), 6, "!#FACC15");
        }
        torsoVb.fillBox(0, 9, 6, 0, 16, 6, "!#FFFFFF");
        torsoVb.fillBox(0, 9, 6, 5, 9, 6, "!#FEF08A");
      } else if (back === "exhaust" || back === "thruster") {
        // 馬達/引擎：雙銀色排氣煙囪 + 噴口火光
        torsoVb.fillBox(-5, 3, 4, 5, 10, 7, 0x334155);
        torsoVb.fillCyl(-4, 8, 16, 6, 1.4, 0xCBD5E1);
        torsoVb.fillCyl(4, 8, 16, 6, 1.4, 0xCBD5E1);
        torsoVb.put(-4, 17, 6, "!#F97316"); torsoVb.put(4, 17, 6, "!#F97316");
      } else if (back === "armor_pack") {
        // 鐵甲/絕對鐵御：超厚重裝砲塔背包 + 雙肩砲管！
        torsoVb.fillBox(-6, 2, 4, 6, 12, 8, 0x334155);
        torsoVb.fillBox(-6, 12, 2, -4, 16, 8, 0x64748B);
        torsoVb.fillBox(4, 12, 2, 6, 16, 8, 0x64748B);
        torsoVb.put(-5, 14, 1, "!#F97316"); torsoVb.put(5, 14, 1, "!#F97316");
      } else if (back === "coil_pack") {
        // 電路/混沌麒麟：雙特斯拉線圈電弧背包
        torsoVb.fillBox(-5, 4, 4, 5, 10, 6, 0x1E293B);
        torsoVb.fillCyl(-5, 8, 17, 6, 1.2, 0x94A3B8);
        torsoVb.fillCyl(5, 8, 17, 6, 1.2, 0x94A3B8);
        torsoVb.fillSphere(-5, 18, 6, 2.0, "!#FACC15");
        torsoVb.fillSphere(5, 18, 6, 2.0, "!#FACC15");
      } else if (back === "psy_ring") {
        // 讀心/念力：懸浮紫青念力光輪
        for (let a = 0; a < 12; a++) {
          const th = (a / 12) * Math.PI * 2;
          torsoVb.put(Math.round(Math.cos(th) * 8), 8 + Math.round(Math.sin(th) * 8), 6, "!#E879F9");
        }
      } else if (back === "royal_cape" || back === "cape") {
        // 披風（帶飄逸褶皺階梯）
        const cCol = armors.includes("reflect_cloak") ? 0x38BDF8 : (isSpecial ? 0xDC2626 : suitSub);
        torsoVb.fillBox(-6, -3, 5, 6, 10, 5, cCol);
        torsoVb.fillBox(-7, -5, 6, 7, 4, 6, cCol);
        torsoVb.fillBox(-6, -5, 6, 6, -4, 6, accent);
      } else if (back === "tail" || back === "tail_spikes") {
        // 獸尾 / 龍尾
        for (let i = 0; i < 9; i++) {
          torsoVb.fillBox(-1, 1 + Math.floor(i / 2), 4 + i, 1, 2 + Math.floor(i / 2), 5 + i, suitSub);
        }
      } else if (back === "rabbit_tail") {
        torsoVb.fillSphere(0, 2, 6, 2.8, 0xF8FAFC);
      } else if (back === "fin_pack") {
        torsoVb.fillBox(-1, 3, 5, 1, 12, 9, accent);
        torsoVb.fillBox(-1, 5, 9, 1, 10, 11, visor);
      }
    }
    const torsoMesh = torsoVb.buildMesh({ castShadow: true, receiveShadow: true, outline: true, matteMat });
    torsoMesh.position.y = 0.45;
    bodyTilt.add(torsoMesh);

    // 2. 圓頂倒角大頭微體素（真 0.05m 精雕：切去 8 角變立體圓盔 + 內凹護目鏡 + 24 種 Power 專屬頭飾！）
    const headPivot = new THREE.Group();
    headPivot.position.set(0, 1.05, 0);
    const headVb = new VoxelMeshBuilder(0.05, 0.015);
    if (isHumanForm) {
      // 肉身：圓潤臉龐 + 分層瀏海髮絲 + 雙耳 + 亮眼
      headVb.fillBox(-6, 1, -5, 6, 11, 5, skin);
      headVb.fillBox(-5, 0, -5, 5, 12, 5, skin);
      headVb.fillBox(-7, 4, -1, -6, 6, 1, skin); // 左右耳
      headVb.fillBox(6, 4, -1, 7, 6, 1, skin);
      // 層次感頭髮
      headVb.fillBox(-6, 9, -6, 6, 13, 6, pal.sub);
      headVb.fillBox(-5, 13, -5, 5, 14, 5, pal.main);
      headVb.fillBox(-7, 5, 1, 7, 12, 6, pal.sub);
      headVb.fillBox(-5, 8, -6, -2, 10, -6, pal.sub); // 瀏海缺口
      headVb.fillBox(1, 8, -6, 5, 10, -6, pal.sub);
      // 眼睛（白眼白 + 深瞳孔）
      headVb.fillBox(-4, 4, -6, -2, 6, -6, 0x0F172A);
      headVb.put(-4, 6, -6, 0xFFFFFF);
      headVb.fillBox(2, 4, -6, 4, 6, -6, 0x0F172A);
      headVb.put(2, 6, -6, 0xFFFFFF);
    } else {
      // 圓頂倒角頭盔主體（上下前後切角，絕非鈍方盒！）
      headVb.fillBox(-6, 1, -6, 6, 11, 6, suitMain);
      headVb.fillBox(-5, 0, -5, 5, 12, 5, suitMain);
      headVb.fillBox(-4, 12, -4, 4, 13, 4, suitMain); // 圓頂階梯
      // 兩側耳罩護甲
      headVb.fillBox(-7, 3, -3, -6, 8, 3, suitSub);
      headVb.fillBox(6, 3, -3, 7, 8, 3, suitSub);
      headVb.fillBox(-8, 4, -1, -7, 7, 1, accent);
      headVb.fillBox(7, 4, -1, 8, 7, 1, accent);
      // 1 格真實內凹發光護目鏡 + 口部呼吸格柵！
      for (let x = -5; x <= 5; x++) for (let y = 4; y <= 7; y++) headVb.del(x, y, -6);
      headVb.fillBox(-5, 4, -5, 5, 7, -5, visor);
      headVb.fillBox(-4, 8, -7, 4, 9, -6, suitSub); // 眉簷
      headVb.fillBox(-3, 1, -7, 3, 3, -6, 0xE2E8F0); // 面罩下顎
      headVb.put(-1, 2, -7, 0x475569); headVb.put(1, 2, -7, 0x475569);

      // 24 種真實 Power 專屬頭飾精雕
      const cr = isSpecial ? "crown" : pSpec.crest;
      if (cr === "rabbit_ears") {
        // 殺人兔：修長微彎紅白長兔耳
        headVb.fillBox(-4, 13, -1, -2, 23, 1, 0xF8FAFC);
        headVb.fillBox(2, 13, -1, 4, 23, 1, 0xF8FAFC);
        headVb.fillBox(-3, 14, -2, -3, 21, -1, 0xFDA4AF);
        headVb.fillBox(3, 14, -2, 3, 21, -1, 0xFDA4AF);
        headVb.fillBox(-4, 23, -2, -2, 25, 0, 0xF8FAFC); // 折耳尖
      } else if (cr === "wolf_ears" || cr === "cat_ears") {
        // 血腥狼 / 森林貓：尖銳立體獸耳 + 頰毛
        headVb.fillBox(-6, 12, -2, -3, 17, 2, suitSub);
        headVb.fillBox(-5, 17, -1, -4, 19, 1, suitSub);
        headVb.fillBox(3, 12, -2, 6, 17, 2, suitSub);
        headVb.fillBox(4, 17, -1, 5, 19, 1, suitSub);
        headVb.fillBox(-5, 13, -2, -4, 16, -2, accent);
        headVb.fillBox(4, 13, -2, 5, 16, -2, accent);
      } else if (cr === "lion_mane") {
        // 金獅 / 完美獅子：整圈放射狀立體金色獅鬃！
        for (let a = 0; a < 12; a++) {
          const th = (a / 12) * Math.PI * 2;
          const mx = Math.round(Math.cos(th) * 8);
          const my = 6 + Math.round(Math.sin(th) * 8);
          headVb.fillBox(mx - 1, my - 1, -2, mx + 1, my + 1, 3, accent);
        }
      } else if (cr === "fire_bird" || cr === "eagle_beak") {
        // 火鳥 / 無聲鷹：銳利鳥喙面罩 + 後掠羽冠
        headVb.fillBox(-2, 2, -8, 2, 4, -7, 0xFACC15);
        headVb.put(0, 1, -9, 0xF59E0B);
        headVb.fillBox(-1, 13, -4, 1, 18, 4, cr === "fire_bird" ? "!#F97316" : accent);
        headVb.fillBox(-1, 15, 4, 1, 19, 7, cr === "fire_bird" ? "!#FEF08A" : 0xF8FAFC);
      } else if (cr === "dragon_horns" || cr === "water_horns" || cr === "qilin_horns") {
        // 土龍 / 水蛟 / 混沌麒麟：雙分岔彎曲龍角/雷角！
        const hCol = cr === "qilin_horns" ? "!#FACC15" : accent;
        for (let i = 0; i < 8; i++) {
          headVb.fillBox(-4 - Math.floor(i / 2), 12 + i, -2 + Math.floor(i / 2), -3 - Math.floor(i / 2), 13 + i, -1 + Math.floor(i / 2), hCol);
          headVb.fillBox(3 + Math.floor(i / 2), 12 + i, -2 + Math.floor(i / 2), 4 + Math.floor(i / 2), 13 + i, -1 + Math.floor(i / 2), hCol);
        }
      } else if (cr === "cobra_hood") {
        // 致命蛇：眼鏡蛇寬大展開兜帽！
        headVb.fillBox(-9, 3, 1, 9, 13, 3, suitSub);
        headVb.fillBox(-8, 5, 0, -6, 11, 1, accent);
        headVb.fillBox(6, 5, 0, 8, 11, 1, accent);
      } else if (cr === "third_eye" || cr === "psy_halo") {
        // 讀心 / 念力 / 閃現 / 隱形：額頭發光第三眼 + 頭頂光環
        headVb.fillBox(-1, 9, -7, 1, 11, -7, "!#E879F9");
        for (let a = 0; a < 12; a++) {
          const th = (a / 12) * Math.PI * 2;
          headVb.put(Math.round(Math.cos(th) * 6), 16, Math.round(Math.sin(th) * 6), visor);
        }
      } else if (cr === "mech_antenna" || cr === "lightning_fin") {
        // 馬達 / 引擎 / 電路：雙通訊天線 + 中央散熱鰭
        headVb.fillBox(-1, 13, -3, 1, 16, 4, accent);
        headVb.fillBox(-7, 8, 0, -7, 18, 0, 0xCBD5E1);
        headVb.put(-7, 19, 0, "!#FACC15");
      } else if (cr === "tank_turret" || cr === "heavy_helm") {
        // 絕對鐵御 / 鐵甲 / 巨力：裝甲車砲塔重盔 + 測距雷達
        headVb.fillBox(-7, 9, -6, 7, 14, 6, suitSub);
        headVb.fillBox(-4, 14, -4, 4, 16, 4, 0x334155);
        headVb.fillBox(-1, 14, -10, 1, 15, -4, 0x94A3B8); // 額頭微型砲管！
        headVb.put(0, 15, -10, "!#F97316");
      } else if (cr === "crown") {
        // 時間之力 / 特殊形態：皇冠 + 懸浮黃金光環
        headVb.fillBox(-5, 13, -5, 5, 15, 5, "!#FACC15");
        for (let a = 0; a < 14; a++) {
          const th = (a / 14) * Math.PI * 2;
          headVb.put(Math.round(Math.cos(th) * 7), 18, Math.round(Math.sin(th) * 7), "!#FEF08A");
        }
      } else {
        // 經典英雄 V 字天線
        headVb.fillBox(-1, 10, -7, 1, 12, -7, "!#FACC15");
        headVb.fillBox(-5, 12, -7, -2, 14, -7, "!#FACC15");
        headVb.fillBox(2, 12, -7, 5, 14, -7, "!#FACC15");
        headVb.fillBox(-7, 14, -7, -5, 16, -7, "!#FACC15");
        headVb.fillBox(5, 14, -7, 7, 16, -7, "!#FACC15");
      }
    }
    headPivot.add(headVb.buildMesh({ castShadow: true, receiveShadow: true, outline: true, matteMat }));
    bodyTilt.add(headPivot);

    // 3. 四肢（帶分件護脛戰靴、弧形立體肩甲）
    const makeLimb = (w, h, col1, col2, withShoulder = false, isLeg = false) => {
      const vb = new VoxelMeshBuilder(0.05, 0.015);
      vb.fillBox(-w, -h + 2, -w, w, 0, w, col1);
      vb.fillBox(-w, -h, -w - (isLeg ? 1 : 0), w, -h + 3, w, col2); // 靴頭/拳套突出
      if (withShoulder && !isHumanForm) {
        vb.fillBox(-w - 2, -2, -w - 2, w + 2, 2, w + 2, col2);
        vb.fillBox(-w - 1, 2, -w - 1, w + 1, 3, w + 1, accent); // 弧頂肩甲飾邊
      }
      return vb.buildMesh({ castShadow: true, receiveShadow: true, outline: true, matteMat });
    };

    const leftLegPivot = new THREE.Group(); leftLegPivot.position.set(-0.18, 0.45, 0);
    leftLegPivot.add(makeLimb(2, 9, suitSub, 0x1E293B, false, true));
    const rightLegPivot = new THREE.Group(); rightLegPivot.position.set(0.18, 0.45, 0);
    rightLegPivot.add(makeLimb(2, 9, suitSub, 0x1E293B, false, true));
    bodyTilt.add(leftLegPivot, rightLegPivot);

    const leftArmPivot = new THREE.Group(); leftArmPivot.position.set(-0.42, 0.98, 0);
    leftArmPivot.add(makeLimb(2, 9, suitMain, suitSub, true));
    const rightArmPivot = new THREE.Group(); rightArmPivot.position.set(0.42, 0.98, 0);
    rightArmPivot.add(makeLimb(2, 9, suitMain, suitSub, true));
    bodyTilt.add(leftArmPivot, rightArmPivot);

    // 手持武器掛載在右手末端（掃描已裝備武裝中的第一把武器，避免 0 號槽是防具時漏掉武器！）
    const weaponId = armors.find(a => WEAPON_ID_SET.has(a)) || (armors.length > 0 ? armors[0] : "");
    const weaponMesh = buildWeaponMesh(weaponId, matteMat);
    weaponMesh.position.set(0.10, -0.40, -0.14);
    weaponMesh.rotation.set(Math.PI * 0.35, 0, -0.18);
    rightArmPivot.add(weaponMesh);

    // 被動防具肩甲/護靴光飾（火/水/電/風/冰/聖潔/強化/瞬移靴/千里眼/反射斗篷）
    const passiveAccentId = armors.find(a => PASSIVE_ARMOR_ACCENTS[a]);
    if (passiveAccentId && !isHumanForm) {
      const aVb = new VoxelMeshBuilder(0.05, 0.015);
      const ac = PASSIVE_ARMOR_ACCENTS[passiveAccentId];
      aVb.fillBox(-12, 17, -3, -9, 20, 3, ac);
      aVb.fillBox(9, 17, -3, 12, 20, 3, ac);
      if (passiveAccentId === "blink_boots") {
        aVb.fillBox(-6, 1, -4, -2, 4, 4, "!#38BDF8");
        aVb.fillBox(2, 1, -4, 6, 4, 4, "!#38BDF8");
      }
      bodyTilt.add(aVb.buildMesh({ castShadow: false, receiveShadow: false, outline: true, matteMat }));
    }

    // 左右獨立羽翼樞紐（支援真實高速振翅拍動動畫！火鳥/無聲鷹/天使翅膀/特殊形態皆具備）
    let leftWingPivot = null, rightWingPivot = null;
    const hasWings = isSpecial || pSpec.back === "fire_wings" || pSpec.back === "eagle_wings" || armors.includes("angel_wings");
    if (hasWings && !isHumanForm) {
      const isFireW = pSpec.back === "fire_wings" && !isSpecial;
      const wMain = isSpecial ? "!#FEF08A" : (isFireW ? "!#F97316" : (armors.includes("angel_wings") ? 0xF8FAFC : accent));
      const wTip  = isFireW ? "!#FEF08A" : "!#FFFFFF";
      const makeWing = (side) => {
        const piv = new THREE.Group();
        piv.position.set(side * 0.16, 0.88, 0.24);
        const wVb = new VoxelMeshBuilder(0.05, 0.015);
        wVb.fillBox(side * 1, 2, 0, side * 12, 7, 1, wMain);
        wVb.fillBox(side * 8, 6, 0, side * 19, 11, 1, wMain);
        wVb.fillBox(side * 15, 9, 0, side * 23, 13, 1, wTip);
        wVb.fillBox(side * 12, 2, 0, side * 17, 4, 1, wTip);
        wVb.fillBox(side * 6, -1, 0, side * 11, 1, 1, wTip);
        piv.add(wVb.buildMesh({ castShadow: true, receiveShadow: false, outline: true, matteMat }));
        bodyTilt.add(piv);
        return piv;
      };
      leftWingPivot = makeWing(-1);
      rightWingPivot = makeWing(1);
    }

    root.userData = {
      sig: `${fighter.form}|${isSpecial ? 1 : 0}|${pid}|${armors.join(",")}`,
      bodyRoot, bodyTilt, headPivot, leftLegPivot, rightLegPivot, leftArmPivot, rightArmPivot,
      leftWingPivot, rightWingPivot, shadowDisc,
      matteMat, footRing, ringMat, iceCage, stunRing, sleepZ, wetRing, poisonRing, xrayRing, xrayMat, invulnRing, invulnMat,
      prevX: fighter.x, prevY: fighter.y, prevHp: fighter.hp, prevEnergy: fighter.energy,
      prevZ: fighter.z_layer || 0, visualElev: fighter.elev || 0, jumpSquash: 0, wasAirborne: false,
      walkPhase: 0, hitFlash: 0, knockTiltX: 0, knockTiltZ: 0,
    };
    return root;
  }

  function buildMonsterRig(m) {
    // 分節骨骼怪物（依 BOSS / 菁英 / 元素怪 / 遠程怪 / 衝鋒怪區分體型與元素體素配色）
    const isBoss = !!m.is_boss;
    const isElite = !!m.is_elite;
    const elem = m.element || "NONE";
    const mkind = m.kind || "NORMAL";
    const u = isBoss ? 0.09 : (isElite ? 0.062 : (mkind === "CHARGER" ? 0.052 : 0.045));
    const elemThemes = {
      FIRE:     { body: 0xDC2626, dark: 0x7F1D1D, armor: 0x450A0A, horn: "!#FB923C", eye: "!#FEF08A" },
      WATER:    { body: 0x0284C7, dark: 0x075985, armor: 0x0C4A6E, horn: "!#38BDF8", eye: "!#BAE6FD" },
      ELECTRIC: { body: 0xD97706, dark: 0x78350F, armor: 0x451A03, horn: "!#FACC15", eye: "!#FEF08A" },
      WIND:     { body: 0x059669, dark: 0x064E3B, armor: 0x022C22, horn: "!#4ADE80", eye: "!#BBF7D0" },
      ICE:      { body: 0x0891B2, dark: 0x164E63, armor: 0x083344, horn: "!#67E8F9", eye: "!#CFFAFE" },
    };
    const et = elemThemes[elem];
    const bodyCol = isBoss ? 0x6D28D9 : (et ? et.body : (isElite ? 0xDC2626 : (mkind === "RANGED" ? 0x475569 : (mkind === "CHARGER" ? 0xB45309 : 0xEA580C))));
    const darkCol = isBoss ? 0x3B0764 : (et ? et.dark : (isElite ? 0x7F1D1D : (mkind === "RANGED" ? 0x1E293B : 0x9A3412)));
    const armorCol = isBoss ? 0x312E81 : (et ? et.armor : (isElite ? 0x450A0A : 0x431407));
    const hornCol = isBoss ? "!#FACC15" : (et ? et.horn : (isElite ? 0xF8FAFC : 0xFEF08A));
    const eyeCol = isBoss ? "!#FEF08A" : (et ? et.eye : "!#FACC15");
    const matteMat = createCharacterMaterial();

    const grp = new THREE.Group();
    const bodyTilt = new THREE.Group();
    grp.add(bodyTilt);

    // 1. 軀幹（倒角胸腔 + 發光核心 + 背棘 + 尾巴）
    const tVb = new VoxelMeshBuilder(u, 0.025);
    tVb.fillBox(-8, 0, -5, 8, 14, 5, bodyCol);
    tVb.fillBox(-6, 1, -6, 6, 12, -5, darkCol);
    tVb.fillBox(-3, 4, -6, 3, 9, -6, armorCol);
    tVb.fillBox(-2, 5, -6, 2, 8, -6, eyeCol);
    for (let y = 2; y <= 13; y += 3) tVb.fillBox(-1, y, 5, 1, y + 1, 8, hornCol);
    for (let i = 0; i < 8; i++) tVb.fillBox(-2, 1 - Math.floor(i / 4), 5 + i, 2, 3 - Math.floor(i / 4), 6 + i, darkCol);
    const torso = tVb.buildMesh({ castShadow: true, receiveShadow: true, outline: true, matteMat });
    torso.position.y = 7 * u;
    bodyTilt.add(torso);

    // 2. 頭顱 pivot（獸顎 + 獠牙 + 怒眼 + 彎角）
    const headPivot = new THREE.Group();
    headPivot.position.set(0, 21 * u, 0);
    const hVb = new VoxelMeshBuilder(u, 0.025);
    hVb.fillBox(-6, 0, -6, 6, 9, 5, bodyCol);
    hVb.fillBox(-5, 0, -8, 5, 3, -6, darkCol);
    hVb.put(-4, 3, -8, 0xFFFFFF); hVb.put(4, 3, -8, 0xFFFFFF);
    hVb.fillBox(-5, 4, -7, -2, 6, -6, eyeCol);
    hVb.fillBox(2, 4, -7, 5, 6, -6, eyeCol);
    for (let i = 0; i < 8; i++) {
      hVb.fillBox(-6 - Math.floor(i / 2), 7 + i, -2, -5 - Math.floor(i / 2), 8 + i, 0, hornCol);
      hVb.fillBox(5 + Math.floor(i / 2), 7 + i, -2, 6 + Math.floor(i / 2), 8 + i, 0, hornCol);
    }
    headPivot.add(hVb.buildMesh({ castShadow: true, receiveShadow: true, outline: true, matteMat }));
    bodyTilt.add(headPivot);

    // 3. 雙巨臂 pivot（肩甲尖刺 + 利爪）
    const makeMonArm = () => {
      const aVb = new VoxelMeshBuilder(u, 0.025);
      aVb.fillBox(-3, -12, -3, 3, 0, 3, darkCol);
      aVb.fillBox(-4, -2, -4, 4, 2, 4, armorCol);
      aVb.fillBox(-1, 2, -1, 1, 5, 1, hornCol);
      aVb.fillBox(-2, -15, -3, -1, -12, -2, hornCol);
      aVb.fillBox(1, -15, -3, 2, -12, -2, hornCol);
      return aVb.buildMesh({ castShadow: true, receiveShadow: true, outline: true, matteMat });
    };
    const leftArmPivot = new THREE.Group(); leftArmPivot.position.set(-11 * u, 19 * u, 0);
    leftArmPivot.add(makeMonArm());
    const rightArmPivot = new THREE.Group(); rightArmPivot.position.set(11 * u, 19 * u, 0);
    rightArmPivot.add(makeMonArm());
    bodyTilt.add(leftArmPivot, rightArmPivot);

    // 4. 雙腿 pivot（三趾巨爪）
    const makeMonLeg = () => {
      const lVb = new VoxelMeshBuilder(u, 0.025);
      lVb.fillBox(-3, -7, -3, 3, 0, 3, darkCol);
      lVb.fillBox(-3, -8, -5, -2, -6, -3, hornCol);
      lVb.fillBox(0, -8, -5, 1, -6, -3, hornCol);
      lVb.fillBox(2, -8, -5, 3, -6, -3, hornCol);
      return lVb.buildMesh({ castShadow: true, receiveShadow: true, outline: true, matteMat });
    };
    const leftLegPivot = new THREE.Group(); leftLegPivot.position.set(-5 * u, 8 * u, 0);
    leftLegPivot.add(makeMonLeg());
    const rightLegPivot = new THREE.Group(); rightLegPivot.position.set(5 * u, 8 * u, 0);
    rightLegPivot.add(makeMonLeg());
    bodyTilt.add(leftLegPivot, rightLegPivot);

    const sh = new THREE.Mesh(contactShadowGeo, contactShadowMat);
    const monScale = isBoss ? 2.8 : (isElite ? 1.8 : 1.2);
    sh.scale.setScalar(monScale);
    sh.position.y = 0.04;
    grp.add(sh);

    const iceCage = new THREE.Mesh(frozenBlockGeo, frozenBlockMat);
    iceCage.position.y = 0.02;
    iceCage.scale.setScalar(monScale * 0.85);
    iceCage.visible = false;
    grp.add(iceCage);

    const stunRing = new THREE.Group();
    stunRing.position.y = 30 * u;
    stunRing.visible = false;
    for (let si = 0; si < 3; si++) {
      const ang = (si * Math.PI * 2) / 3;
      const sm = new THREE.Mesh(statusStarGeo, statusStarMat);
      sm.position.set(Math.cos(ang) * 0.55 * monScale, 0, Math.sin(ang) * 0.55 * monScale);
      stunRing.add(sm);
    }
    grp.add(stunRing);

    const sleepZ = new THREE.Mesh(sleepZGeo, sleepZMat);
    sleepZ.position.set(0.45 * monScale, 28 * u, 0);
    sleepZ.visible = false;
    grp.add(sleepZ);

    const wetRing = new THREE.Mesh(statusAuraGeo, wetAuraMat);
    wetRing.position.y = 0.06;
    wetRing.scale.setScalar(monScale);
    wetRing.visible = false;
    grp.add(wetRing);

    const poisonRing = new THREE.Mesh(statusAuraGeo, poisonAuraMat);
    poisonRing.position.y = 0.07;
    poisonRing.scale.setScalar(monScale);
    poisonRing.visible = false;
    grp.add(poisonRing);

    grp.userData = {
      matteMat, bodyTilt, headPivot, leftArmPivot, rightArmPivot, leftLegPivot, rightLegPivot,
      iceCage, stunRing, sleepZ, wetRing, poisonRing,
      prevHp: m.hp, prevX: m.x, prevY: m.y, hitFlash: 0, stepPhase: 0,
      visualX: m.x, visualY: m.y, targetX: m.x, targetY: m.y,
      visualYaw: (m.facing_x !== undefined && m.facing_y !== undefined) ? (Math.atan2(m.facing_x, m.facing_y) + Math.PI) : 0,
      targetYaw: (m.facing_x !== undefined && m.facing_y !== undefined) ? (Math.atan2(m.facing_x, m.facing_y) + Math.PI) : 0,
      moveBlend: 0, lastSnap: m,
    };
    return grp;
  }

  // ============================================================================
  // 5. 風格化實心體素特效系統（對齊 battle_fx.py / battle_fxsys.py + Pop & Shrink）
  //    徹底告別模糊小圓點：100% 不透明實心體素團、四角星、像素衝擊波、實心刀光！
  // ============================================================================
  function elementColors(elem) {
    if (elem === "FIRE")     return { core: 0xFFF3A8, main: 0xFF7A1E, dark: 0xDC2626, css: "#fb923c" };
    if (elem === "ELECTRIC") return { core: 0xFFFFFF, main: 0xFACC15, dark: 0x3B82F6, css: "#fde047" };
    if (elem === "ICE")      return { core: 0xF0F9FF, main: 0x67E8F9, dark: 0x0284C7, css: "#67e8f9" };
    if (elem === "WATER")    return { core: 0xE0F2FE, main: 0x38BDF8, dark: 0x1D4ED8, css: "#38bdf8" };
    if (elem === "WIND")     return { core: 0xECFDF5, main: 0x4ADE80, dark: 0x059669, css: "#4ade80" };
    return { core: 0xFFFFFF, main: 0x60A5FA, dark: 0x2563EB, css: "#ffffff" };
  }

  // 預建 6 種實心體素粒子原件幾何（帶 Vertex AO，完全和角色統一畫風！）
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
    // battle_fx.py m_p_slash：實心發亮體素四角星（命中爆星！）
    const vb = new VoxelMeshBuilder(unit, 0.0);
    vb.fillBox(-5, 0, 0, 5, 0, 0, "!#FFFFFF");
    vb.fillBox(0, -5, 0, 0, 5, 0, "!#FFFFFF");
    vb.fillBox(0, 0, -5, 0, 0, 5, "!#FFFFFF");
    vb.fillBox(-1, -1, -1, 1, 1, 1, "!#FFF3A8");
    return vb.buildSingleGeometry(true);
  }

  function buildPixelRingGeo(unit = 0.22) {
    // battle_fx.py m_p_ring：貼地實心像素方塊衝擊波環！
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
    // 拉長實心體素火星條（沿 +Z 軸）
    const g = new THREE.BoxGeometry(0.14, 0.14, 0.72);
    return g;
  }

  function buildChipGeo() {
    const vb = new VoxelMeshBuilder(0.10, 0.03);
    vb.fillBox(-1, 0, 0, 1, 0, 0, 0xFFFFFF);
    vb.fillBox(0, 1, 0, 1, 1, 0, 0xE2E8F0);
    return vb.buildSingleGeometry(false);
  }

  // 硬邊實心月牙刀光幾何（無模糊漸層，Minecraft Dungeons 風格！）
  function buildSolidCrescentGeo(innerR, outerR, arcAngle, thickness = 0.12, segs = 16) {
    const geo = new THREE.BufferGeometry();
    const pos = [];
    const idx = [];
    for (let i = 0; i <= segs; i++) {
      const u = i / segs;
      const a = (u - 0.5) * arcAngle;
      // 兩端收尖、中間厚實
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

  // 實心體素粒子池類別（零 GC InstancedMesh + fxsys.py 彈性縮放曲線）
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
        // fxsys.py 彈性 Pop-and-Shrink 曲線（急速彈出過衝 → 飽滿停留 → 急縮消失）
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
      if (dirty) {
        this.mesh.instanceMatrix.needsUpdate = true;
      }
      if (this.colorDirty && this.mesh.instanceColor) {
        this.mesh.instanceColor.needsUpdate = true;
        this.colorDirty = false;
      }
    }
  }

  // ============================================================================
  // 6. 0.05m 精細體素投射物工廠（箭矢、火球團、重砲彈、月牙劍氣、梭形光彈）
  // ============================================================================
  const projTemplateCache = new Map();
  function getProjectileMesh(style, elem) {
    const key = `proj_${style}_${elem}`;
    if (projTemplateCache.has(key)) return projTemplateCache.get(key).clone();
    const pal = elementColors(elem);
    const vb = new VoxelMeshBuilder(0.05, 0.02);

    if (style === "ARROW") {
      // 對齊 battle_fx.py m_arrow：箭桿 + 銳利箭頭 + 十字箭羽 + 發亮拖尾條！
      vb.fillBox(0, 0, -10, 0, 0, 8, 0xC8965A);
      vb.fillBox(-1, 0, 6, 1, 0, 10, "!#FFFFFF");
      vb.put(0, 0, 11, pal.core, true);
      vb.fillBox(0, -1, -9, 0, 1, -6, 0xF8FAFC);
      vb.fillBox(-1, 0, -9, 1, 0, -6, 0xF8FAFC);
      vb.fillBox(0, 0, -24, 0, 0, -10, pal.core, true);
    } else if (style === "WAVE") {
      // 橫向立體實心體素月牙劍氣刃
      for (let i = -10; i <= 10; i++) {
        const curve = Math.round(5 - (i * i) / 22);
        vb.fillBox(i, -1, curve - 1, i, 1, curve + 1, pal.main, true);
        vb.put(i, 0, curve + 2, pal.core, true);
      }
    } else if (style === "KI_BLAST") {
      // 氣功拳：超大體積發光氣功彈（直徑 ~1.2m）
      vb.fillSphere(0, 0, 0, 11.5, (x, y, z, frac) => (frac < 0.45 ? "!#FFFFFF" : (frac < 0.78 ? 0x38BDF8 : 0x0284C7)), true, 1.0, 1.4, 3);
      for (let i = 0; i < 12; i++) {
        const a = (i / 12) * Math.PI * 2;
        vb.put(Math.round(Math.cos(a) * 13), Math.round(Math.sin(a) * 4), Math.round(Math.sin(a) * 13), "!#BAE6FD", true);
      }
    } else if (style === "FLAME" || style === "CANNON") {
      // 多色實心體素火球/電漿砲彈（中心最亮）
      const r = style === "CANNON" ? 7.5 : 6.0;
      vb.fillSphere(0, 0, 0, r, (x, y, z, frac) => (frac < 0.45 ? pal.core : (frac < 0.78 ? pal.main : pal.dark)), true, 1.0, 1.4, 3);
    } else {
      // SHOOT / SPREAD：流線發光體素梭彈
      vb.fillBox(-2, -2, -5, 2, 2, 5, pal.main, true);
      vb.fillBox(-1, -1, -7, 1, 1, 7, pal.core, true);
      vb.fillBox(0, 0, -13, 0, 0, -6, pal.main, true);
    }
    const mesh = vb.buildMesh({ castShadow: false, receiveShadow: false, outline: false });
    projTemplateCache.set(key, mesh);
    return mesh.clone();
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
      // 1.6m 高立體多稜冰晶柱
      vb.fillBox(-2, 0, -2, 2, 3, 2, 0x38BDF8);
      vb.fillBox(-1, 3, -1, 1, 10, 1, 0x7DD3FC);
      vb.fillBox(0, 10, 0, 0, 14, 0, "!#FFFFFF", true);
      vb.fillBox(2, 0, 1, 3, 6, 2, 0xBAE6FD);
      vb.put(3, 7, 2, "!#FFFFFF", true);
      const mat = new THREE.MeshStandardMaterial({ vertexColors: true, transparent: true, opacity: 0.85, roughness: 0.12, metalness: 0.15 });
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

  // ============================================================================
  // 7. 主體 ArtEngine 類別（整合場景、燈光、體素世界、角色、特效與動態更新）
  // ============================================================================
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
      this.renderer.toneMappingExposure = 1.08;
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFShadowMap;
      container.appendChild(this.renderer.domElement);

      // 天空穹頂
      this.sky = createSkyDome();
      this.scene.add(this.sky);

      // 三點光舞台（對齊 battle_looks.py + soccer-train/web + 研究報告）
      const hemi = new THREE.HemisphereLight(0xcbe8ff, 0x62567a, 0.98);
      this.scene.add(hemi);

      this.sun = new THREE.DirectionalLight(0xfff4df, 2.35);
      this.sun.castShadow = true;
      this.sun.shadow.mapSize.set(1024, 1024);
      this.sun.shadow.bias = -0.0005;
      this.sun.shadow.normalBias = 0.03;
      const sc = this.sun.shadow.camera;
      sc.left = -48; sc.right = 48; sc.top = 48; sc.bottom = -48;
      sc.near = 10; sc.far = 210;
      this.scene.add(this.sun, this.sun.target);

      const rim = new THREE.DirectionalLight(0x93d5ff, 0.65);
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
      this.onShake = null; // callback(amount, wx, wy)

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
      const mapW = this.sun.shadow.mapSize.width || 1024.0;
      const texel = 96.0 / mapW;
      const sx = Math.round(cx / texel) * texel;
      const sz = Math.round(cz / texel) * texel;
      this.sun.target.position.set(sx, 0, sz);
      this.sun.position.set(sx + 56, 92, sz + 44);
      this.sky.position.set(cx, 0, cz);
    }

    resetVisualEffects() {
      this.lastProcessedVfxId = 0;
      this.floatingTexts.length = 0;
      this.pFlash.reset(); this.pFire.reset(); this.pSmoke.reset(); this.pPuff.reset();
      this.pSpark.reset(); this.pChip.reset(); this.pStar.reset(); this.pRing.reset();
      // 上限保護：大混戰時最多保留 72 個瞬時 3D 特效，避免 draw call 暴衝
      while (this.activeFx.length > 72) {
        const old = this.activeFx.shift();
        this.scene.remove(old.obj);
        if (old.mats) old.mats.forEach(m => m.dispose());
        if (old.geos) old.geos.forEach(g => g.dispose());
      }
      for (let i = this.activeFx.length - 1; i >= 0; i--) {
        const ef = this.activeFx[i];
        this.scene.remove(ef.obj);
        if (ef.mats) ef.mats.forEach(m => m.dispose());
        if (ef.geos) ef.geos.forEach(g => g.dispose());
      }
      this.activeFx.length = 0;
    }

    // 完整重置整局場景（供「重開(選海克斯)」安全呼叫，不卡死、無殘留！）
    resetMatch() {
      this.resetVisualEffects();
      this.staticBuilt = false;
      this.staticGroup.traverse(obj => {
        if (obj.geometry) obj.geometry.dispose();
        if (obj.material) {
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          for (const m of mats) {
            if (m && typeof m.dispose === "function") m.dispose();
          }
        }
      });
      this.staticGroup.clear();
      this.gridTiles.length = 0;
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

    // ---- 實心體素特效發射配方（全部對齊 battle_fxsys.py 節奏與體量！）----
    emitSparks(wx, wy, wz, count, hexColor, speed = 10) {
      for (let i = 0; i < count; i++) {
        const a = Math.random() * Math.PI * 2;
        const sp = speed * (0.45 + Math.random() * 0.75);
        this.pSpark.emit({
          x: wx, y: wz, z: wy,
          vx: Math.cos(a) * sp, vy: 2.5 + Math.random() * speed * 0.75, vz: Math.sin(a) * sp,
          g: 18, drag: 1.8, life: 0.22 + Math.random() * 0.22,
          s0: 0.9 + Math.random() * 0.55, s1: 0.35, color: hexColor, floor: 0.1, pop: 0.02,
        });
      }
    }

    emitPuffs(wx, wy, wz, count, hexColor, spread = 0.8, speed = 3.2, size = 1.0) {
      for (let i = 0; i < count; i++) {
        const a = Math.random() * Math.PI * 2;
        const sp = speed * (0.4 + Math.random() * 0.8);
        this.pPuff.emit({
          x: wx + (Math.random() - 0.5) * spread, y: wz + Math.random() * 0.4, z: wy + (Math.random() - 0.5) * spread,
          vx: Math.cos(a) * sp, vy: 0.5 + Math.random() * 1.4, vz: Math.sin(a) * sp,
          drag: 3.2, rise: 1.2 + Math.random() * 0.9, life: 0.48 + Math.random() * 0.38,
          s0: size * 0.65, s1: size * 1.35, color: hexColor,
          sx: (Math.random() - 0.5) * 3, sy: (Math.random() - 0.5) * 3, sz: (Math.random() - 0.5) * 3, pop: 0.08,
        });
      }
    }

    emitChips(wx, wy, wz, count, colors, speed = 6.5) {
      for (let i = 0; i < count; i++) {
        const a = Math.random() * Math.PI * 2;
        const sp = speed * (0.4 + Math.random() * 0.8);
        this.pChip.emit({
          x: wx + (Math.random() - 0.5) * 0.6, y: wz + 0.3, z: wy + (Math.random() - 0.5) * 0.6,
          vx: Math.cos(a) * sp, vy: 4.5 + Math.random() * 5.5, vz: Math.sin(a) * sp,
          g: 18, drag: 0.6, life: 0.85 + Math.random() * 0.55,
          s0: 1.1 + Math.random() * 0.7, s1: 0.7,
          color: colors[i % colors.length],
          sx: (Math.random() - 0.5) * 9, sy: (Math.random() - 0.5) * 9, sz: (Math.random() - 0.5) * 9,
          floor: 0.12, pop: 0.02,
        });
      }
    }

    spawnSlashArc3D(wx, wy, wz, tx, ty, elem, isWhip = false, radiusHint = 0) {
      const pal = elementColors(elem);
      const dx = tx - wx, dy = ty - wy;
      const dist = Math.hypot(dx, dy);
      const baseYaw = dist > 0.05 ? Math.atan2(dy, dx) : Math.random() * Math.PI * 2;
      const r = Math.max(3.4, radiusHint ? radiusHint * 1.32 : (dist > 0.4 ? dist * 1.38 : 4.2));
      const isFinSlash = radiusHint >= 5.0;
      const flip = Math.random() < 0.5 ? 1 : -1;

      const grp = new THREE.Group();
      grp.position.set(wx, wz + 0.15, wy);
      grp.rotation.y = -baseYaw - flip * 0.65;
      grp.rotation.z = (Math.random() - 0.5) * 0.45;
      grp.scale.setScalar(r);

      const outerMat = new THREE.MeshBasicMaterial({ color: pal.main, side: THREE.DoubleSide });
      const coreMat = new THREE.MeshBasicMaterial({ color: pal.core, side: THREE.DoubleSide });
      const geo = isWhip ? this.whipGeo : this.slashGeo;
      const mOuter = new THREE.Mesh(geo, outerMat);
      const mCore = new THREE.Mesh(geo, coreMat);
      mCore.scale.set(0.92, 1.0, 0.92);
      mCore.position.y = 0.05;
      grp.add(mOuter, mCore);
      this.scene.add(grp);

      this.activeFx.push({
        obj: grp, mats: [outerMat, coreMat],
        age: 0, life: isWhip ? 0.20 : 0.16,
        update(u, dt) {
          grp.rotation.y += flip * 7.5 * dt;
          const sc = r * (0.85 + u * 0.32) * (1 - u * u * u);
          grp.scale.setScalar(Math.max(0.05, sc));
        },
      });

      // 沿刀弧噴出飽滿實心體素火星塊（必殺斬擊追加白閃＋擴散衝擊波）
      if (isFinSlash) {
        this.pFlash.emit({ x: wx, y: wz + 0.35, z: wy, life: 0.16, s0: 1.8, s1: 3.6, pop: 0.02 });
        this.pRing.emit({ x: wx, y: 0.18, z: wy, life: 0.42, s0: 0.5, s1: r * 0.78, color: pal.main, pop: 0.025 });
      }
      const sparkCount = isFinSlash ? 14 : 9;
      for (let i = 0; i < sparkCount; i++) {
        const a = baseYaw + ((i / (sparkCount - 1)) - 0.5) * 1.9 * flip;
        const px = wx + Math.cos(a) * r * 0.85, py = wy + Math.sin(a) * r * 0.85;
        this.pSpark.emit({
          x: px, y: wz + 0.2, z: py,
          vx: -Math.sin(a) * flip * 8 + Math.cos(a) * 4.5, vy: 1.8 + Math.random() * 3.5, vz: Math.cos(a) * flip * 8 + Math.sin(a) * 4.5,
          g: 14, drag: 2.0, life: 0.28, s0: isFinSlash ? 1.5 : 1.25, s1: 0.35, color: i % 2 === 0 ? pal.core : pal.main, pop: 0.02,
        });
      }
    }

    spawnThrustCone3D(wx, wy, wz, tx, ty, elem, isStab = false) {
      const pal = elementColors(elem);
      const dx = tx - wx, dy = ty - wy;
      const dist = Math.max(2.4, Math.hypot(dx, dy));
      const grp = new THREE.Group();
      grp.position.set(wx + dx * 0.5, wz + 0.15, wy + dy * 0.5);
      grp.rotation.y = Math.atan2(dx, dy);

      const m1 = new THREE.MeshBasicMaterial({ color: pal.main });
      const m2 = new THREE.MeshBasicMaterial({ color: pal.core });
      const rad = isStab ? 0.62 : 0.95;
      const c1 = new THREE.Mesh(this.coneGeo, m1); c1.scale.set(rad, rad, dist * 1.25);
      const c2 = new THREE.Mesh(this.coneGeo, m2); c2.scale.set(rad * 0.52, rad * 0.52, dist * 1.35);
      grp.add(c1, c2);
      this.scene.add(grp);

      this.activeFx.push({
        obj: grp, mats: [m1, m2], age: 0, life: 0.18,
        update(u, dt) {
          grp.rotation.z += 16 * dt;
          const sc = Math.max(0.05, 1.0 - u * u * u);
          grp.scale.set(sc, sc, 1.0 + u * 0.18);
        },
      });
      this.pStar.emit({ x: tx, y: wz + 0.2, z: ty, life: 0.18, s0: 1.4, s1: 2.5, pop: 0.02 });
      this.emitSparks(tx, ty, wz, 10, pal.main, 11);
    }

    spawnLightning3D(wx, wy, wz, tx, ty) {
      // 零 GC 厚實實心體素方柱折線閃電（共用 unitBoxGeo + 共享材質，絕不重建 GPU buffer！）
      const grp = new THREE.Group();
      const segs = 6;
      let px = wx, py = wz + 0.5, pz = wy;
      for (let i = 1; i <= segs; i++) {
        const t = i / segs;
        const env = Math.sin(t * Math.PI);
        const nx = wx + (tx - wx) * t + (i === segs ? 0 : (Math.random() - 0.5) * 1.6 * env);
        const ny = wz + 0.5 + (i === segs ? 0 : (Math.random() - 0.5) * 0.9 * env + 0.35 * env);
        const nz = wy + (ty - wy) * t + (i === segs ? 0 : (Math.random() - 0.5) * 1.6 * env);
        const len = Math.max(0.05, Math.hypot(nx - px, ny - py, nz - pz));
        const seg = new THREE.Group();
        seg.position.set((px + nx) * 0.5, (py + ny) * 0.5, (pz + nz) * 0.5);
        seg.lookAt(nx, ny, nz);
        const m1 = new THREE.Mesh(lightningUnitGeo, lightningYellowMat);
        m1.scale.set(0.26, 0.26, len);
        const m2 = new THREE.Mesh(lightningUnitGeo, lightningWhiteMat);
        m2.scale.set(0.13, 0.13, len);
        seg.add(m1, m2);
        grp.add(seg);
        px = nx; py = ny; pz = nz;
      }
      this.scene.add(grp);
      this.activeFx.push({
        obj: grp, age: 0, life: 0.22,
        update(u) { grp.visible = (Math.floor(u * 20) % 3 !== 2); },
      });
      this.pStar.emit({ x: tx, y: wz + 0.4, z: ty, life: 0.18, s0: 1.2, s1: 2.2, pop: 0.02 });
      this.emitSparks(tx, ty, wz + 0.3, 6, 0xFACC15, 10);
    }

    spawn3DBeam(wx, wy, radius, hexColor, life = 0.45) {
      const grp = new THREE.Group();
      grp.position.set(wx, 16, wy);
      const mOut = new THREE.MeshBasicMaterial({ color: hexColor, transparent: true, opacity: 0.72, side: THREE.DoubleSide });
      const mIn = new THREE.MeshBasicMaterial({ color: 0xFFFFFF, side: THREE.DoubleSide });
      const baseR = radius * 0.85;
      const o = new THREE.Mesh(this.beamGeo, mOut); o.scale.set(baseR, 1, baseR);
      const c = new THREE.Mesh(this.beamGeo, mIn); c.scale.set(baseR * 0.45, 1, baseR * 0.45);
      grp.add(o, c);
      this.scene.add(grp);
      this.activeFx.push({
        obj: grp, mats: [mOut, mIn], age: 0, life,
        update(u) {
          const s = Math.max(0.02, 1.0 - u * u);
          o.scale.set(baseR * (0.45 + 0.85 * s), 1, baseR * (0.45 + 0.85 * s));
          c.scale.set(baseR * 0.45 * s, 1, baseR * 0.45 * s);
          mOut.opacity = s * 0.78;
        },
      });
      this.pRing.emit({ x: wx, y: 0.16, z: wy, life: 0.55, s0: 0.6, s1: radius * 0.95, color: hexColor, pop: 0.025 });
    }

    spawnWarningRune3D(wx, wy, radius, hexColor, life = 1.2) {
      const grp = new THREE.Group();
      grp.position.set(wx, 0.16, wy);
      const mOut = new THREE.MeshBasicMaterial({ color: hexColor });
      const mIn = new THREE.MeshBasicMaterial({ color: 0xFFFFFF });
      const outer = new THREE.Mesh(this.runeGeo, mOut);
      const sc = radius / 1.45;
      outer.scale.set(sc, 1, sc);
      const inner = new THREE.Mesh(this.runeGeo, mIn);
      inner.scale.set(sc * 0.15, 1, sc * 0.15);
      grp.add(outer, inner);
      this.scene.add(grp);
      this.activeFx.push({
        obj: grp, mats: [mOut, mIn], age: 0, life, isWarning: true,
        update(u, dt) {
          outer.rotation.y += 1.6 * dt;
          inner.scale.set(sc * Math.max(0.1, u), 1, sc * Math.max(0.1, u));
          if (u > 0.72) {
            const pulse = 0.75 + 0.35 * Math.sin(u * 40.0);
            mOut.opacity = Math.min(1.0, pulse);
          }
        },
      });
    }

    resetVfxCursor(st) {
      let maxId = 0;
      if (st && Array.isArray(st.vfx)) {
        for (const v of st.vfx) {
          if (v && v.id && v.id > maxId) maxId = v.id;
        }
      }
      this.lastProcessedVfxId = maxId;
      this.floatingTexts.length = 0;
    }

    processNewVfx(vfxList, suppressVfx) {
      if (!vfxList || suppressVfx) return;
      let maxId = this.lastProcessedVfxId;
      for (const v of vfxList) {
        if (!v.id || v.id <= this.lastProcessedVfxId) continue;
        if (v.id > maxId) maxId = v.id;
        const wz = v.z === 1 ? 4.8 : 1.1;

        if (v.kind === "SLASH" || v.kind === "WHIP") {
          this.spawnSlashArc3D(v.x, v.y, wz, v.tx ?? v.x + 2, v.ty ?? v.y, v.element, v.kind === "WHIP", v.r || 0);
        } else if (v.kind === "THRUST" || v.kind === "STAB") {
          this.spawnThrustCone3D(v.x, v.y, wz, v.tx ?? v.x + 2, v.ty ?? v.y, v.element, v.kind === "STAB");
        } else if (v.kind === "SLAM") {
          const tx = v.tx ?? v.x, ty = v.ty ?? v.y;
          const pal = elementColors(v.element || "FIRE");
          const rad = v.r || 4.5;
          this.pFlash.emit({ x: tx, y: 0.8, z: ty, life: 0.16, s0: 1.8, s1: 3.4, pop: 0.025 });
          this.pRing.emit({ x: tx, y: 0.14, z: ty, life: 0.48, s0: 0.5, s1: Math.max(2.6, rad * 0.90), color: pal.main, pop: 0.025 });
          this.emitPuffs(tx, ty, 0.25, 11, 0xE4D4B0, 1.6, 5.2, 1.45);
          this.emitChips(tx, ty, 0.35, 12, [0x94A3B8, 0x64748B, pal.main], 8.5);
          this.emitSparks(tx, ty, 0.7, 12, pal.core, 12);
          if (this.onShake) this.onShake(1.7, tx, ty);
        } else if (v.kind === "LIGHTNING_ARC") {
          this.spawnLightning3D(v.x, v.y, wz, v.tx ?? v.x, v.ty ?? v.y);
        } else if (v.kind === "WARNING_RING") {
          this.spawnWarningRune3D(v.x, v.y, v.r || 4.8, parseHex(v.color, 0xFACC15), Math.max(0.5, (v.max_ttl || 26) / 20));
        } else if (v.kind === "HIT_SPARK") {
          // 對齊 battle_fxsys.py：兵器命中 = 四角星 + 火星（格擋只有藍白火星！）
          const pal = elementColors(v.element);
          if (v.blocked) {
            this.emitSparks(v.x, v.y, wz, 6, 0x60A5FA, 9);
            this.pRing.emit({ x: v.x, y: wz, z: v.y, life: 0.22, s0: 0.25, s1: 0.75, color: 0x93C5FD, pop: 0.02 });
          } else {
            const heavy = v.dmg >= 18;
            this.pStar.emit({ x: v.x, y: wz + 0.1, z: v.y, life: heavy ? 0.20 : 0.14, s0: heavy ? 1.85 : 1.25, s1: heavy ? 3.3 : 2.2, pop: 0.02 });
            this.emitSparks(v.x, v.y, wz, heavy ? 11 : 6, pal.main, heavy ? 13 : 9);
            if (heavy) {
              this.emitPuffs(v.x, v.y, 0.2, 4, 0xE4D4B0, 0.65, 3.2, 1.05);
            }
          }
          if (v.dmg >= 15 && this.onShake) this.onShake(Math.min(1.5, v.dmg * 0.05), v.x, v.y);
          const dmgVal = Math.max(1, Math.round(Number(v.dmg) || 0));
          const isCrit = dmgVal >= 22 || !!v.tag;
          const isHeavy = !isCrit && dmgVal >= 12;
          const isBlocked = !!v.blocked;
          // 連續命中同位置時左右交替扇形散開，避免多段傷害重疊
          this._dmgSide = (this._dmgSide || 1) * -1;
          let ox = this._dmgSide * (0.35 + Math.random() * 0.45);
          let oy = (Math.random() - 0.5) * 0.5;
          let oz = wz + 1.65;
          for (let j = this.floatingTexts.length - 1; j >= Math.max(0, this.floatingTexts.length - 8); j--) {
            const other = this.floatingTexts[j];
            if (other.kind === "dmg" && other.age < 0.22) {
              const dist = Math.hypot((v.x + ox) - other.x, (v.y + oy) - other.y);
              if (dist < 1.1) {
                oz += 0.55;
                ox += this._dmgSide * 0.45;
                break;
              }
            }
          }
          const col = isBlocked ? "#93c5fd" : (v.tag ? "#fde047" : (isCrit ? "#fb923c" : (v.element && v.element !== "NONE" ? pal.css : "#f8fafc")));
          this.floatingTexts.push({
            kind: "dmg",
            x: v.x + ox * 0.65, y: v.y + oy * 0.65, z: oz,
            vx: this._dmgSide * (isBlocked ? 1.4 : (0.65 + Math.random() * 0.6)),
            vy: (Math.random() - 0.5) * 0.5,
            vz: isBlocked ? 1.8 : (isCrit ? 3.2 : (isHeavy ? 2.7 : 2.3)),
            gravity: 6.5,
            text: `${dmgVal}`,
            color: col,
            tier: isBlocked ? "block" : (isCrit ? "crit" : (isHeavy ? "heavy" : "normal")),
            age: 0,
            duration: isCrit ? 0.78 : (isBlocked ? 0.52 : 0.62),
            life: 38, maxLife: 38,
          });
        } else if (v.kind === "TRANSFORM_BURST") {
          const hex = v.color === "#facc15" ? 0xFACC15 : 0x38BDF8;
          this.spawn3DBeam(v.x, v.y, v.r || 4.0, hex, 0.5);
          this.pFlash.emit({ x: v.x, y: wz + 0.4, z: v.y, life: 0.18, s0: 1.2, s1: 2.4, pop: 0.02 });
          this.emitSparks(v.x, v.y, wz, 14, hex, 12);
          this.emitPuffs(v.x, v.y, 0.3, 8, hex, 1.4, 4.0, 1.0);
          if (this.onShake) this.onShake(1.4, v.x, v.y);
        } else if (v.kind === "REVERT_BURST") {
          const col = parseHex(v.color, 0xFACC15);
          this.pRing.emit({ x: v.x, y: 0.14, z: v.y, life: 0.35, s0: 0.3, s1: 1.3, color: col, pop: 0.02 });
          this.emitPuffs(v.x, v.y, 0.4, 6, 0xE2E8F0, 0.8, 3.0, 0.9);
          this.emitSparks(v.x, v.y, 1.0, 8, col, 8);
        } else if (v.kind === "DASH_TRAIL") {
          // 衝刺揚塵（對齊 battle_fxsys.py 腳後實心塵土團！）
          const tx = v.tx ?? v.x, ty = v.ty ?? v.y;
          for (let i = 0; i < 10; i++) {
            const t = i / 9;
            this.pPuff.emit({
              x: v.x + (tx - v.x) * t, y: wz * 0.4 + 0.2, z: v.y + (ty - v.y) * t,
              vx: (Math.random() - 0.5) * 1.8, vy: 1.0, vz: (Math.random() - 0.5) * 1.8,
              drag: 3.0, rise: 0.9, life: 0.46, s0: 1.15, s1: 1.75, color: parseHex(v.color, 0xBAE6FD), pop: 0.04,
            });
          }
        } else if (v.kind === "EXPLOSION") {
          // 100% 還原 battle_fxsys.py explosion() 配方：白閃 + 衝擊波 + 火團 + 煙團 + 火星 + 碎塊！
          this.pFlash.emit({ x: v.x, y: 1.0, z: v.y, life: 0.14, s0: 1.4, s1: 2.8, pop: 0.025 });
          this.pRing.emit({ x: v.x, y: 0.14, z: v.y, life: 0.52, s0: 0.4, s1: 2.8, color: 0xFDE047, pop: 0.02 });
          for (let i = 0; i < 12; i++) {
            const a = Math.random() * Math.PI * 2;
            const sp = 5.5 + Math.random() * 6.5;
            this.pFire.emit({
              x: v.x + Math.cos(a) * 0.5, y: 0.9 + Math.random() * 0.6, z: v.y + Math.sin(a) * 0.5,
              vx: Math.cos(a) * sp, vy: 2.5 + Math.random() * 4.5, vz: Math.sin(a) * sp,
              drag: 4.8, rise: 1.6, life: 0.34 + Math.random() * 0.24,
              s0: 1.1 + Math.random() * 0.65, s1: 0.35,
              sx: (Math.random() - 0.5) * 4, sy: (Math.random() - 0.5) * 4, sz: (Math.random() - 0.5) * 4, pop: 0.04,
            });
          }
          for (let i = 0; i < 12; i++) {
            const a = Math.random() * Math.PI * 2;
            const sp = 2.5 + Math.random() * 3.8;
            this.pSmoke.emit({
              x: v.x + Math.cos(a) * 0.8, y: 1.1 + Math.random() * 0.7, z: v.y + Math.sin(a) * 0.8,
              vx: Math.cos(a) * sp, vy: 1.0 + Math.random() * 2.0, vz: Math.sin(a) * sp,
              drag: 2.6, rise: 1.5 + Math.random() * 1.1, life: 1.1 + Math.random() * 0.7,
              s0: 0.85 + Math.random() * 0.5, s1: 1.25,
              sx: (Math.random() - 0.5) * 1.5, sy: (Math.random() - 0.5) * 1.5, sz: (Math.random() - 0.5) * 1.5, pop: 0.12,
            });
          }
          this.emitSparks(v.x, v.y, 1.0, 12, 0xFFF2B0, 14);
          this.emitChips(v.x, v.y, 1.0, 10, [0x3A3234, 0x9A6A3E, 0xE8483E], 9.0);
          if (this.onShake) this.onShake(2.5, v.x, v.y);
        } else if (v.kind === "BEAM_STRIKE") {
          const brad = (v.r || 5.2) * 1.22;
          this.spawn3DBeam(v.x, v.y, brad, 0xFACC15, 0.62);
          this.pFlash.emit({ x: v.x, y: 1.1, z: v.y, life: 0.22, s0: 2.6, s1: 5.2, pop: 0.025 });
          this.emitSparks(v.x, v.y, 0.9, 22, 0xFEF08A, 16);
          this.emitPuffs(v.x, v.y, 0.35, 14, 0xFDE68A, 2.8, 6.0, 1.5);
          if (this.onShake) this.onShake(2.6, v.x, v.y);
        } else if (v.kind === "KO_BURST") {
          this.spawn3DBeam(v.x, v.y, 4.0, 0xEF4444, 0.55);
          this.pFlash.emit({ x: v.x, y: 1.4, z: v.y, life: 0.18, s0: 1.4, s1: 2.6, pop: 0.02 });
          this.emitChips(v.x, v.y, 1.2, 14, [0xEF4444, 0xFACC15, 0xFFFFFF], 9.5);
          this.emitSparks(v.x, v.y, 1.4, 14, 0xFCA5A5, 13);
          if (this.onShake) this.onShake(2.2, v.x, v.y);
        } else if (v.kind === "TIME_FREEZE_RING") {
          const rad = Math.max(10.0, v.r || 24.0);
          this.pFlash.emit({ x: v.x, y: wz + 0.5, z: v.y, life: 0.24, s0: 2.2, s1: 4.5, pop: 0.025 });
          this.pRing.emit({ x: v.x, y: 0.25, z: v.y, life: 1.0, s0: 0.8, s1: rad * 0.85, color: 0xA855F7, pop: 0.03 });
          this.pRing.emit({ x: v.x, y: 0.75, z: v.y, life: 0.85, s0: 0.5, s1: rad * 0.58, color: 0x38BDF8, pop: 0.03 });
          this.emitSparks(v.x, v.y, wz, 24, 0xE879F9, 15);
          if (this.onShake) this.onShake(2.0, v.x, v.y);
        } else if (v.kind === "LOB_BOMB") {
          const sx = v.x, sy = v.y, tx = v.tx ?? v.x, ty = v.ty ?? v.y;
          const life = Math.max(0.25, (v.max_ttl || 10) / 20);
          const col = parseHex(v.color, 0xA855F7);
          const bombMat = new THREE.MeshBasicMaterial({ color: col });
          const bomb = new THREE.Mesh(this.lobBombGeo, bombMat);
          bomb.scale.setScalar(1.85);
          bomb.position.set(sx, wz + 0.5, sy);
          this.scene.add(bomb);
          this.activeFx.push({
            obj: bomb, mats: [bombMat], age: 0, life,
            update(u, dt) {
              bomb.position.set(sx + (tx - sx) * u, (wz + 0.5) * (1 - u) + Math.sin(u * Math.PI) * 5.8 + 0.4, sy + (ty - sy) * u);
              bomb.rotation.x += 8 * dt;
              bomb.rotation.z += 6 * dt;
            },
          });
        } else if (v.kind === "RING") {
          const elem = v.element || "NONE";
          const pal = elementColors(elem);
          const hex = elem !== "NONE" ? pal.main : parseHex(v.color, 0x38BDF8);
          const rad = Math.max(2.4, v.r || 4.0);
          const isFin = Boolean(v.finisher_id) || rad >= 4.5;
          this.pRing.emit({ x: v.x, y: 0.16, z: v.y, life: isFin ? 0.54 : 0.44, s0: 0.45, s1: Math.max(1.8, rad * (isFin ? 0.94 : 0.78)), color: hex, pop: 0.025 });
          if (isFin) {
            this.pFlash.emit({ x: v.x, y: wz + 0.4, z: v.y, life: 0.16, s0: 1.5, s1: 3.0, pop: 0.02 });
          }
          if (v.finisher_id === "requiem_lullaby") {
            // 安魂搖籃曲：三層擴散紫藍催眠音波環 + 飄浮睡眠氣泡
            this.pRing.emit({ x: v.x, y: 0.42, z: v.y, life: 0.72, s0: 0.35, s1: rad * 0.88, color: 0xA855F7, pop: 0.025 });
            this.pRing.emit({ x: v.x, y: 0.82, z: v.y, life: 0.92, s0: 0.25, s1: rad * 0.72, color: 0x818CF8, pop: 0.025 });
            this.emitPuffs(v.x, v.y, 1.1, 15, 0xC084FC, rad * 0.58, 2.6, 1.15);
          } else if (v.finisher_id === "venom_throw") {
            // 惡毒投擲落地爆裂：紫綠毒液飛濺碎塊 + 濃霧
            this.emitChips(v.x, v.y, 0.5, 20, [0xA855F7, 0x7E22CE, 0x84CC16], 11.0);
            this.emitPuffs(v.x, v.y, 0.6, 15, 0x9333EA, rad * 0.62, 3.0, 1.35);
          } else if (elem === "FIRE") {
            // 火元素標準積木：白閃 + 環狀爆衝體素烈焰 + 上升黑煙 + 餘燼火星
            this.pFlash.emit({ x: v.x, y: wz + 0.3, z: v.y, life: 0.14, s0: 1.0, s1: 2.2, pop: 0.02 });
            for (let i = 0; i < 12; i++) {
              const a = (i / 12) * Math.PI * 2 + Math.random() * 0.25;
              const sp = 2.8 + Math.random() * 4.2;
              this.pFire.emit({
                x: v.x + Math.cos(a) * rad * 0.32, y: wz * 0.4 + 0.3, z: v.y + Math.sin(a) * rad * 0.32,
                vx: Math.cos(a) * sp, vy: 3.2 + Math.random() * 3.2, vz: Math.sin(a) * sp,
                drag: 2.6, rise: 1.4, life: 0.48 + Math.random() * 0.22, s0: 1.05, s1: 0.25, pop: 0.03,
              });
            }
            this.emitPuffs(v.x, v.y, 0.7, 6, 0x57534E, rad * 0.35, 2.8, 1.0);
            this.emitSparks(v.x, v.y, wz, 12, 0xFEF08A, 12);
          } else if (elem === "WATER") {
            // 水元素標準積木：雙層擴散水波環 + 高濺藍白像素水滴 + 水霧
            this.pRing.emit({ x: v.x, y: 0.24, z: v.y, life: 0.52, s0: 0.2, s1: rad * 0.38, color: 0xE0F2FE, pop: 0.02 });
            this.emitChips(v.x, v.y, 0.4, 12, [0x0EA5E9, 0x38BDF8, 0xE0F2FE, 0xFFFFFF], 8.5);
            this.emitPuffs(v.x, v.y, 0.4, 8, 0xBAE6FD, rad * 0.35, 3.0, 0.9);
          } else if (elem === "ELECTRIC") {
            // 電元素標準積木：3 道放射折線閃電弧 + 四角星 + 亮黃電花
            for (let i = 0; i < 3; i++) {
              const a = (i / 3) * Math.PI * 2 + Math.random() * 0.5;
              this.spawnLightning3D(v.x, v.y, wz, v.x + Math.cos(a) * rad * 0.85, v.y + Math.sin(a) * rad * 0.85);
            }
            this.emitSparks(v.x, v.y, wz, 12, 0xFACC15, 12);
          } else if (elem === "ICE") {
            // 冰元素標準積木：飛濺實心冰晶碎塊 + 冰藍衝擊環 + 寒氣白霧
            this.emitChips(v.x, v.y, wz * 0.5 + 0.3, 12, [0x38BDF8, 0x7DD3FC, 0xE0F2FE, 0xFFFFFF], 9.0);
            this.emitPuffs(v.x, v.y, 0.4, 8, 0xE0F2FE, rad * 0.4, 2.5, 0.95);
            this.emitSparks(v.x, v.y, wz, 10, 0xFFFFFF, 10);
          } else if (elem === "WIND") {
            // 風元素標準積木：白青雙氣流環 + 切線高速旋風火星與氣團
            this.pRing.emit({ x: v.x, y: 0.45, z: v.y, life: 0.38, s0: 0.25, s1: rad * 0.42, color: 0xECFDF5, pop: 0.02 });
            for (let i = 0; i < 10; i++) {
              const a = (i / 10) * Math.PI * 2;
              this.pPuff.emit({
                x: v.x + Math.cos(a) * rad * 0.45, y: 0.5 + (i % 3) * 0.3, z: v.y + Math.sin(a) * rad * 0.45,
                vx: -Math.sin(a) * 7.5 + Math.cos(a) * 2.0, vy: 1.8, vz: Math.cos(a) * 7.5 + Math.sin(a) * 2.0,
                drag: 2.5, rise: 0.8, life: 0.42, s0: 0.7, s1: 0.2, color: i % 2 === 0 ? 0x4ADE80 : 0xECFDF5, pop: 0.03,
              });
            }
            this.emitSparks(v.x, v.y, wz, 10, 0x4ADE80, 11);
          } else {
            this.emitSparks(v.x, v.y, wz, 8, hex, 9);
          }
          if (this.onShake) this.onShake(elem !== "NONE" ? 1.2 : 0.8, v.x, v.y);
        } else if (v.kind === "ELEM_REACTION") {
          this.spawnElemReaction(v, wz);
        }
      }
      this.lastProcessedVfxId = maxId;
    }

    spawnElemReaction(v, wz) {
      const rx = v.x, ry = v.y;
      const rad = Math.max(2.4, v.r || 4.0);
      const kind = v.reaction || "";
      if (kind === "EVAPORATE") {
        // 水火蒸發：橘白雙環 + 白閃 + 巨量高速升騰白蒸氣 + 火星
        this.pFlash.emit({ x: rx, y: 1.0, z: ry, life: 0.16, s0: 1.4, s1: 2.8, pop: 0.02 });
        this.pRing.emit({ x: rx, y: 0.16, z: ry, life: 0.55, s0: 0.5, s1: rad * 0.58, color: 0xF97316, pop: 0.02 });
        this.pRing.emit({ x: rx, y: 0.32, z: ry, life: 0.65, s0: 0.3, s1: rad * 0.72, color: 0xF8FAFC, pop: 0.03 });
        for (let i = 0; i < 16; i++) {
          const a = Math.random() * Math.PI * 2;
          const sp = 2.0 + Math.random() * 4.5;
          this.pPuff.emit({
            x: rx + Math.cos(a) * rad * 0.35, y: 0.5 + Math.random() * 0.6, z: ry + Math.sin(a) * rad * 0.35,
            vx: Math.cos(a) * sp, vy: 3.0 + Math.random() * 3.8, vz: Math.sin(a) * sp,
            drag: 2.2, rise: 1.5, life: 0.85 + Math.random() * 0.45,
            s0: 1.1 + Math.random() * 0.5, s1: 1.9, color: 0xF8FAFC, pop: 0.08,
          });
        }
        this.emitSparks(rx, ry, 1.0, 12, 0xFDE047, 12);
        if (this.onShake) this.onShake(1.6, rx, ry);
      } else if (kind === "ELECTRO_WATER") {
        // 水窪導電：4 道跳躍折線電弧 + 藍黃雙環 + 電火星
        for (let i = 0; i < 4; i++) {
          const a1 = (i / 4) * Math.PI * 2 + Math.random() * 0.6;
          const a2 = a1 + 1.4 + Math.random() * 1.2;
          this.spawnLightning3D(
            rx + Math.cos(a1) * rad * 0.7, ry + Math.sin(a1) * rad * 0.7, 0.3,
            rx + Math.cos(a2) * rad * 0.7, ry + Math.sin(a2) * rad * 0.7
          );
        }
        this.pRing.emit({ x: rx, y: 0.15, z: ry, life: 0.42, s0: 0.35, s1: rad * 0.55, color: 0xFACC15, pop: 0.02 });
        this.pRing.emit({ x: rx, y: 0.22, z: ry, life: 0.50, s0: 0.25, s1: rad * 0.45, color: 0x38BDF8, pop: 0.02 });
        this.emitSparks(rx, ry, 0.5, 14, 0xFACC15, 11);
        if (this.onShake) this.onShake(1.1, rx, ry);
      } else if (kind === "ELECTRO_SHOCK") {
        // 潮濕感電麻痺：2 道短電弧 + 四角星 + 黃藍電花
        this.spawnLightning3D(rx - 0.8, ry - 0.6, wz + 0.5, rx + 0.8, ry + 0.6);
        this.spawnLightning3D(rx + 0.7, ry - 0.7, wz + 0.2, rx - 0.7, ry + 0.7);
        this.pStar.emit({ x: rx, y: wz + 0.6, z: ry, life: 0.22, s0: 1.3, s1: 2.3, pop: 0.02 });
        this.emitSparks(rx, ry, wz + 0.4, 10, 0xFACC15, 10);
      } else if (kind === "WIND_FIRE") {
        // 風助火勢：翠綠旋轉氣流環 + 火焰龍捲升騰
        this.pRing.emit({ x: rx, y: 0.16, z: ry, life: 0.52, s0: 0.4, s1: rad * 0.62, color: 0x4ADE80, pop: 0.02 });
        this.pRing.emit({ x: rx, y: 0.35, z: ry, life: 0.46, s0: 0.3, s1: rad * 0.48, color: 0xFF7A1E, pop: 0.02 });
        for (let i = 0; i < 12; i++) {
          const a = (i / 12) * Math.PI * 2;
          const r0 = rad * 0.45;
          // 切線速度 + 向上速度 = 龍捲升騰感
          this.pFire.emit({
            x: rx + Math.cos(a) * r0, y: 0.4 + (i % 3) * 0.4, z: ry + Math.sin(a) * r0,
            vx: -Math.sin(a) * 6.5 + Math.cos(a) * 1.5, vy: 4.5 + Math.random() * 3.0, vz: Math.cos(a) * 6.5 + Math.sin(a) * 1.5,
            drag: 2.4, rise: 1.5, life: 0.55 + Math.random() * 0.25, s0: 1.0, s1: 0.25, pop: 0.03,
          });
        }
        this.emitSparks(rx, ry, 1.0, 10, 0x4ADE80, 12);
        if (this.onShake) this.onShake(1.2, rx, ry);
      } else if (kind === "FREEZE_WATER") {
        // 水面凍結：冰藍擴散環 + 飛濺冰晶塊 + 寒氣白團
        this.pRing.emit({ x: rx, y: 0.15, z: ry, life: 0.46, s0: 0.3, s1: rad * 0.58, color: 0x67E8F9, pop: 0.02 });
        this.emitChips(rx, ry, 0.3, 10, [0x67E8F9, 0xBAE6FD, 0xFFFFFF], 7.5);
        this.emitPuffs(rx, ry, 0.3, 8, 0xE0F2FE, rad * 0.4, 2.5, 0.95);
      } else if (kind === "SHATTER") {
        // 碎冰暴擊：白閃 + 冰藍衝擊環 + 14 塊飛濺碎冰塊！
        this.pFlash.emit({ x: rx, y: wz + 0.5, z: ry, life: 0.14, s0: 1.2, s1: 2.4, pop: 0.02 });
        this.pRing.emit({ x: rx, y: wz + 0.2, z: ry, life: 0.38, s0: 0.3, s1: 1.5, color: 0x67E8F9, pop: 0.02 });
        this.emitChips(rx, ry, wz + 0.6, 14, [0x38BDF8, 0x7DD3FC, 0xE0F2FE, 0xFFFFFF], 10.5);
        this.emitSparks(rx, ry, wz + 0.5, 10, 0xE0F2FE, 12);
        if (this.onShake) this.onShake(1.4, rx, ry);
      } else if (kind === "WAKE_CRIT") {
        // 驚醒暴擊：紫金像素環 + 大四角星
        this.pRing.emit({ x: rx, y: wz + 0.2, z: ry, life: 0.36, s0: 0.3, s1: 1.4, color: 0xC084FC, pop: 0.02 });
        this.pStar.emit({ x: rx, y: wz + 0.6, z: ry, life: 0.24, s0: 1.5, s1: 2.8, pop: 0.02 });
        this.emitSparks(rx, ry, wz + 0.5, 10, 0xFACC15, 11);
      } else if (kind === "IGNITE") {
        // 草地著火：環狀火團 + 黑煙
        for (let i = 0; i < 8; i++) {
          const a = (i / 8) * Math.PI * 2;
          this.pFire.emit({
            x: rx + Math.cos(a) * rad * 0.45, y: 0.35, z: ry + Math.sin(a) * rad * 0.45,
            vx: Math.cos(a) * 2.5, vy: 2.8 + Math.random() * 2.0, vz: Math.sin(a) * 2.5,
            drag: 2.8, rise: 1.2, life: 0.45, s0: 0.9, s1: 0.25, pop: 0.04,
          });
        }
        this.emitPuffs(rx, ry, 0.5, 6, 0x57534E, rad * 0.35, 2.5, 0.9);
      } else if (kind === "HYDRANT_BURST") {
        // 消防栓爆裂：高壓垂直水柱噴泉 + 雙道水波環
        this.pRing.emit({ x: rx, y: 0.14, z: ry, life: 0.55, s0: 0.35, s1: rad * 0.55, color: 0x38BDF8, pop: 0.02 });
        this.pRing.emit({ x: rx, y: 0.24, z: ry, life: 0.42, s0: 0.2, s1: rad * 0.35, color: 0xE0F2FE, pop: 0.02 });
        for (let i = 0; i < 14; i++) {
          const a = Math.random() * Math.PI * 2;
          const sp = 1.5 + Math.random() * 3.5;
          this.pChip.emit({
            x: rx + (Math.random() - 0.5) * 0.4, y: 0.8, z: ry + (Math.random() - 0.5) * 0.4,
            vx: Math.cos(a) * sp, vy: 7.5 + Math.random() * 5.0, vz: Math.sin(a) * sp,
            g: 18, drag: 0.4, life: 0.75 + Math.random() * 0.35,
            s0: 1.2, s1: 0.6, color: i % 3 === 0 ? 0xFFFFFF : 0x38BDF8,
            sx: 5, sy: 5, sz: 5, floor: 0.12, pop: 0.02,
          });
        }
        this.emitPuffs(rx, ry, 0.6, 6, 0xE0F2FE, 0.8, 3.2, 0.95);
      }
    }

    updateVfx(dt) {
      this.pFlash.update(dt);
      this.pFire.update(dt);
      this.pSmoke.update(dt);
      this.pPuff.update(dt);
      this.pSpark.update(dt);
      this.pChip.update(dt);
      this.pStar.update(dt);
      this.pRing.update(dt);
      // 上限保護：大混戰時最多保留 72 個瞬時 3D 特效，避免 draw call 暴衝
      while (this.activeFx.length > 72) {
        const old = this.activeFx.shift();
        this.scene.remove(old.obj);
        if (old.mats) old.mats.forEach(m => m.dispose());
        if (old.geos) old.geos.forEach(g => g.dispose());
      }
      for (let i = this.activeFx.length - 1; i >= 0; i--) {
        const ef = this.activeFx[i];
        if (!(ef.isWarning && this.timeFreezeActive)) {
          ef.age += dt;
        }
        if (ef.age >= ef.life) {
          this.scene.remove(ef.obj);
          if (ef.mats) ef.mats.forEach(m => m.dispose());
          if (ef.geos) ef.geos.forEach(g => g.dispose());
          this.activeFx.splice(i, 1);
        } else {
          ef.update(ef.age / ef.life, dt);
        }
      }
      for (let i = this.dyingRigs.length - 1; i >= 0; i--) {
        const dr = this.dyingRigs[i];
        dr.age += dt;
        const u = Math.min(1.0, dr.age / dr.life);
        dr.rig.rotation.x = -u * (Math.PI * 0.48);
        const s = Math.max(0.05, 1.0 - u * 0.72);
        dr.rig.scale.set(s, s * (1.0 - u * 0.4), s);
        dr.rig.position.y = dr.baseY - u * 0.45;
        if (dr.age >= dr.life) {
          this.dynamicGroup.remove(dr.rig);
          disposeRig(dr.rig);
          this.dyingRigs.splice(i, 1);
        }
      }
    }

    // ---- 靜態地圖建構（含 5x5 浮島懸崖邊界過渡 + 遠景碧藍海面 + 環島體素雲海 + 礁柱 + 邊界警示柱）----
    buildStaticArena(st) {
      this.staticGroup.clear();
      this.gridTiles.length = 0;
      const cell = st.cell_size || 100;
      const mapSize = cell * 5;
      const zones = st.grid_zones || st.zone_layout;

      for (let r = 0; r < 5; r++) {
        this.gridTiles[r] = [];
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
          this.staticGroup.add(tile);
          this.gridTiles[r][c] = { mesh: tile, topMat };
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
        this.staticGroup.add(im);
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
      this.staticGroup.add(sea);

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
        this.staticGroup.add(rm);
      }
      const foamRing = new THREE.Mesh(new THREE.RingGeometry(360, 390, 4), foamMat);
      foamRing.rotation.x = -Math.PI / 2;
      foamRing.rotation.z = Math.PI / 4;
      foamRing.position.set(mapSize * 0.5, -17.6, mapSize * 0.5);
      this.staticGroup.add(foamRing);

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
        this.staticGroup.add(mesh);
        const ring = new THREE.Mesh(vmRingGeo, vmRingMat);
        ring.position.set(vm.x, 0.05, vm.y);
        this.staticGroup.add(ring);
      }
      this.staticBuilt = true;
    }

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
          } else {
            tileObj.mesh.visible = true;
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

      // 2. 建築物與障礙物（含視野外距離剔除，降低 Draw Calls）
      const camCx = this.sun.target.position.x || (st.map_size || 500) * 0.5;
      const camCz = this.sun.target.position.z || (st.map_size || 500) * 0.5;
      const cullDist = 195;
      const seenObs = this._seenObs; seenObs.clear();
      if (st.obstacles) {
        let obsIdx = 0;
        for (const obs of st.obstacles) {
          seenObs.add(obs.id);
          let m = this.obstacleMeshes.get(obs.id);
          if (!m) {
            if (obs.kind === "BUILDING") m = buildBuildingModel(obs.w, obs.d, obs.h, obsIdx);
            else if (obs.kind === "TREE") m = buildTreeModel(obs.h, obsIdx);
            else {
              const zones = st.grid_zones || st.zone_layout;
              const cellSz = st.cell_size || 100;
              const zr = Math.max(0, Math.min(4, Math.floor(obs.y / cellSz)));
              const zc = Math.max(0, Math.min(4, Math.floor(obs.x / cellSz)));
              const obsZone = zones ? zones[zr][zc] : "SCRAPYARD";
              m = buildCrateOrRockModel(obs, obsZone);
            }
            m.position.set(obs.x, 0, obs.y);
            this.dynamicGroup.add(m);
            this.obstacleMeshes.set(obs.id, m);
          }
          m.visible = Math.abs(obs.x - camCx) <= cullDist && Math.abs(obs.y - camCz) <= cullDist;
          obsIdx++;
        }
      }
      for (const [id, mesh] of this.obstacleMeshes) {
        if (!seenObs.has(id)) { this.dynamicGroup.remove(mesh); this.obstacleMeshes.delete(id); }
      }

      // 3. 場景互動裝置（汽車、消防栓、電線桿）
      const seenDev = this._seenDev; seenDev.clear();
      if (st.devices) {
        for (const dev of st.devices) {
          seenDev.add(dev.id);
          const cur = this.deviceMeshes.get(dev.id);
          if (!cur || cur.userData.triggered !== dev.triggered) {
            if (cur) this.dynamicGroup.remove(cur);
            const m = buildDeviceModel(dev.kind, dev.triggered);
            m.position.set(dev.x, 0, dev.y);
            m.userData.triggered = dev.triggered;
            this.dynamicGroup.add(m);
            this.deviceMeshes.set(dev.id, m);
          }
          // 汽車點燃引信期間劇烈冒黑煙與火花警告！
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
          }
        }
      }
      for (const [id, mesh] of this.deviceMeshes) {
        if (!seenDev.has(id)) { this.dynamicGroup.remove(mesh); this.deviceMeshes.delete(id); }
      }

      // 4. 動態地形（草叢、水窪、火海、冰面、高熱蒸汽、毒雲 — 等比像素紋理＋1:1 真實比例立體體素叢！）
      const seenTer = this._seenTer; seenTer.clear();
      if (st.terrains) {
        for (const t of st.terrains) {
          seenTer.add(t.id);
          let cur = this.terrainMeshes.get(t.id);
          // 地形轉化（GRASS→FIRE、WATER→ICE）或半徑大幅變化（風助火勢）時重建正確比例的立體體素叢！
          if (!cur || cur.userData.kind !== t.kind || Math.abs((cur.userData.radius || 0) - t.r) > 0.8) {
            if (cur) {
              this.dynamicGroup.remove(cur);
              disposeTerrainPatch(cur);
            }
            cur = buildTerrainPatchModel(t.kind, t.r);
            cur.position.set(t.x, 0.0, t.y);
            cur.userData.kind = t.kind;
            cur.userData.phase = (t.x * 0.7 + t.y * 1.1) % 6.28;
            this.dynamicGroup.add(cur);
            this.terrainMeshes.set(t.id, cur);
          }
          cur.visible = Math.abs(t.x - camCx) <= cullDist && Math.abs(t.y - camCz) <= cullDist;
          if (!cur.visible) continue;

          // 每簇獨立微動畫（火海每根火焰柱各自翻騰跳動、蒸汽雲塊各自起伏公轉、草叢微風搖曳！）
          const props = cur.userData.props || [];
          if (t.kind === "FIRE") {
            for (let i = 0; i < props.length; i++) {
              const p = props[i];
              const bs = p.userData.baseScale || 1.0;
              const ph = p.userData.ph || 0;
              const fy = 0.75 + Math.sin(st.tick * 0.55 + ph) * 0.35 + Math.cos(st.tick * 0.9 + ph * 1.7) * 0.15;
              const fx = 0.92 + Math.cos(st.tick * 0.48 + ph) * 0.12;
              p.scale.set(bs * fx, bs * fy, bs * fx);
              p.rotation.y += 0.03;
            }
          } else if (t.kind === "STEAM") {
            cur.rotation.y += 0.005;
            for (let i = 0; i < props.length; i++) {
              const p = props[i];
              const bs = p.userData.baseScale || 1.0;
              const ph = p.userData.ph || 0;
              p.position.y = (p.userData.baseY || 0.5) + Math.sin(st.tick * 0.16 + ph) * 0.35;
              p.scale.setScalar(bs * (0.9 + Math.sin(st.tick * 0.14 + ph) * 0.14));
            }
          } else if (t.kind === "POISON_CLOUD") {
            for (let i = 0; i < props.length; i++) {
              const p = props[i];
              const bs = p.userData.baseScale || 1.0;
              const ph = p.userData.ph || 0;
              const pp = 0.75 + Math.sin(st.tick * 0.32 + ph) * 0.3;
              p.scale.set(bs, bs * pp, bs);
            }
          } else if (t.kind === "GRASS") {
            for (let i = 0; i < props.length; i++) {
              const p = props[i];
              p.rotation.z = Math.sin(st.tick * 0.10 + (p.userData.ph || 0)) * 0.10;
            }
          }

          // 依地形半徑面積動態調整粒子密度（r=16m 的大火海每幀多簇烈焰＋黑煙＋餘燼！）
          const areaFactor = Math.min(4, Math.max(1, Math.round(t.r / 4.2)));
          if (t.kind === "FIRE") {
            for (let k = 0; k < areaFactor; k++) {
              if (Math.random() < 0.65) {
                const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.85;
                this.pFire.emit({
                  x: t.x + Math.cos(a) * rr, y: 0.45 + Math.random() * 0.6, z: t.y + Math.sin(a) * rr,
                  vx: (Math.random() - 0.5) * 1.4, vy: 2.8 + Math.random() * 2.2, vz: (Math.random() - 0.5) * 1.4,
                  drag: 1.8, rise: 1.2, life: 0.48 + Math.random() * 0.2, s0: 0.95 + Math.random() * 0.45, s1: 0.25, pop: 0.04,
                });
              }
            }
            if (Math.random() < 0.28 * areaFactor) {
              const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.75;
              this.pSmoke.emit({
                x: t.x + Math.cos(a) * rr, y: 1.4, z: t.y + Math.sin(a) * rr,
                vx: (Math.random() - 0.5) * 0.7, vy: 1.8, vz: (Math.random() - 0.5) * 0.7,
                drag: 1.4, rise: 1.3, life: 0.9, s0: 0.65, s1: 1.25, pop: 0.1,
              });
            }
            if (Math.random() < 0.30 * areaFactor) {
              const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.8;
              this.pSpark.emit({
                x: t.x + Math.cos(a) * rr, y: 1.0, z: t.y + Math.sin(a) * rr,
                vx: (Math.random() - 0.5) * 2.2, vy: 4.5 + Math.random() * 2.5, vz: (Math.random() - 0.5) * 2.2,
                g: 2.5, drag: 1.2, life: 0.55, s0: 0.6, s1: 0.15, color: 0xFEF08A, pop: 0.02,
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
          } else if (t.kind === "STEAM" && Math.random() < 0.45 * areaFactor) {
            const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.82;
            this.pPuff.emit({
              x: t.x + Math.cos(a) * rr, y: 0.8 + Math.random() * 1.2, z: t.y + Math.sin(a) * rr,
              vx: (Math.random() - 0.5) * 1.0, vy: 1.3, vz: (Math.random() - 0.5) * 1.0,
              drag: 1.5, rise: 1.2, life: 1.0, s0: 1.25, s1: 2.1, color: 0xF8FAFC, pop: 0.12,
            });
          } else if (t.kind === "POISON_CLOUD" && Math.random() < 0.38 * areaFactor) {
            const a = Math.random() * Math.PI * 2, rr = Math.sqrt(Math.random()) * t.r * 0.78;
            this.pPuff.emit({
              x: t.x + Math.cos(a) * rr, y: 0.4, z: t.y + Math.sin(a) * rr,
              vx: (Math.random() - 0.5) * 0.7, vy: 1.2, vz: (Math.random() - 0.5) * 0.7,
              drag: 1.7, rise: 0.9, life: 0.8, s0: 0.75, s1: 1.3,
              color: Math.random() < 0.5 ? 0x84CC16 : 0x9333EA, pop: 0.08,
            });
          }
        }
      }
      for (const [id, mesh] of this.terrainMeshes) {
        if (!seenTer.has(id)) {
          this.dynamicGroup.remove(mesh);
          disposeTerrainPatch(mesh);
          this.terrainMeshes.delete(id);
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
          this.pPuff.emit({
            x: ud.visualX + (Math.random() - 0.5) * 0.4, y: 2.2, z: ud.visualY + (Math.random() - 0.5) * 0.4,
            vx: 0, vy: 0.85, vz: 0, drag: 1.0, rise: 0.7, life: 0.55, s0: 0.35, s1: 0.65, color: 0xDDD6FE, pop: 0.06,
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
        const wz = p.z === 1 ? 4.8 : 1.25;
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
        m.userData.vx = vx;
        m.userData.vy = vy;
        m.userData.targetX = p.x;
        m.userData.targetY = p.y;
        m.userData.targetZ = wz;
        if (Math.hypot(vx, vy) > 0.001) m.rotation.y = Math.atan2(vx, vy);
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
          this.pPuff.emit({
            x: p.x + (Math.random() - 0.5) * 0.25, y: wz, z: p.y + (Math.random() - 0.5) * 0.25,
            vx: -vx * 0.08, vy: 0.25, vz: -vy * 0.08, drag: 3.0, life: 0.26, s0: p.style === "KI_BLAST" ? 1.2 : 0.72, s1: 0.2, color: pal.main, pop: 0.025,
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

    updateAnimations(dt) {
      this.animClock += dt;
      const dtScale = Math.min(3.0, dt * 20.0);
      const posLerp = 1.0 - Math.exp(-22.0 * dt);
      const yawLerp = 1.0 - Math.exp(-18.0 * dt);

      // 1. 怪物 60fps 平滑位移、轉向、重生、睡眠/控場與攻擊分型動畫
      for (const [, rig] of this.monsterMeshes) {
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
        const stomp = Math.abs(Math.sin(ud.stepPhase || 0)) * (m.is_boss ? 0.24 : 0.14) * ud.moveBlend + Math.sin(this.animClock * 2.8) * 0.035 * (1 - ud.moveBlend);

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
        if (ud.sleepZ) { ud.sleepZ.visible = hasSleep; if (hasSleep) ud.sleepZ.rotation.y = Math.sin(this.animClock * 2.5) * 0.4; }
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
      for (const [, rig] of this.fighterMeshes) {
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
        const isAirborne = airH > 0.22 || (f.z_layer === 1 && groundElev < 0.1);
        const isJumpMob = isAirborne && (f.z_mobility_kind === "JUMP" || f.z_mobility_kind === "FALL");
        if (anim.wasAirborne && airH <= 0.12 && (f.z_air_timer <= 0 || f.z_layer === 0)) {
          anim.jumpSquash = -0.26;
          this.pRing.emit({ x: anim.visualX, y: groundElev + 0.12, z: anim.visualY, life: 0.30, s0: 0.3, s1: 1.25, color: 0xCBD5E1, pop: 0.02 });
          this.emitPuffs(anim.visualX, anim.visualY, groundElev + 0.15, 5, 0xE4D4B0, 0.6, 2.8, 0.7);
        }
        anim.wasAirborne = isAirborne;
        anim.jumpSquash *= Math.pow(0.76, dtScale);

        if (anim.transformPop > 0) anim.transformPop = Math.max(0, anim.transformPop - 2.8 * dt);
        if (anim.blinkPop > 0) anim.blinkPop = Math.max(0, anim.blinkPop - 4.5 * dt);
        const tPopScale = anim.transformPop > 0 ? (1.0 + Math.sin(anim.transformPop * Math.PI) * 0.22) : 1.0;

        rig.position.set(anim.visualX, groundElev, anim.visualY);
        rig.rotation.y = anim.visualYaw + (anim.transformPop > 0 ? anim.transformPop * Math.PI * 2 : 0);

        const hoverBob = (isAirborne && !isJumpMob) ? Math.sin(this.animClock * 5.0 + idx) * 0.12 : 0;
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
          const flap = Math.sin(this.animClock * flapSpeed + idx) * flapAmp;
          const lift = Math.cos(this.animClock * flapSpeed + idx) * (0.05 + anim.wingAirBlend * 0.18);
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

        // 隱身平順淡入/淡出 + 千里眼 / 無敵光環
        const isStealthed = Boolean(f.stealthed);
        anim.visualAlpha += ((isStealthed ? 0.28 : 1.0) - anim.visualAlpha) * (1.0 - Math.exp(-10.0 * dt));
        const lowPeriod = (f.energy < 15) ? 0.12 : 0.22;
        const lowFlash = f.low_energy_fx && Math.floor(this.animClock / lowPeriod) % 2 === 0;
        ud.matteMat.userData.uTint.value.setHex(
          lowFlash ? 0xFF3B3B : (f.defending ? 0x7DD3FC : (isStealthed ? 0x818CF8 : 0xFFFFFF))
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
            const xp = 1.4 + ((this.animClock * 1.6) % 1.0) * 2.2;
            ud.xrayRing.scale.setScalar(xp);
            ud.xrayMat.opacity = Math.max(0.05, 0.55 * (1.0 - (xp - 1.4) / 2.2));
          }
        }
        if (ud.invulnRing) {
          ud.invulnRing.visible = Boolean(f.invuln);
          if (f.invuln) ud.invulnRing.rotation.y += 4.5 * dt;
        }
        if (ud.iceCage) {
          ud.iceCage.visible = hasFreeze;
          if (hasFreeze) ud.iceCage.scale.setScalar(0.95 + Math.sin(this.animClock * 6.0) * 0.03);
        }
        if (ud.stunRing) {
          ud.stunRing.visible = hasStun;
          if (hasStun) {
            ud.stunRing.rotation.y += 5.5 * dt;
            ud.stunRing.position.y = 2.45 + Math.sin(this.animClock * 7.0) * 0.08;
          }
        }
        if (ud.sleepZ) {
          ud.sleepZ.visible = hasSleep;
          if (hasSleep) {
            const bobZ = Math.sin(this.animClock * 3.2);
            ud.sleepZ.position.set(0.45 + bobZ * 0.08, 2.35 + bobZ * 0.16, 0);
            ud.sleepZ.rotation.y = Math.sin(this.animClock * 2.0) * 0.4;
          }
        }
        if (ud.wetRing) { ud.wetRing.visible = hasWet; if (hasWet) ud.wetRing.scale.setScalar(1.0 + Math.sin(this.animClock * 4.8) * 0.06); }
        if (ud.poisonRing) { ud.poisonRing.visible = hasPoison; if (hasPoison) ud.poisonRing.scale.setScalar(1.0 + Math.sin(this.animClock * 6.0) * 0.08); }
        const pulse = 1.0 + Math.sin(this.animClock * 4.4 + idx) * (f.special_form ? 0.08 : 0.035);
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

        const idleBreath = Math.sin(this.animClock * 2.8 + idx) * 0.03 * (1 - anim.moveBlend);
        const swing = Math.sin(anim.walkPhase) * 0.78 * anim.moveBlend;
        const bob = Math.abs(Math.sin(anim.walkPhase)) * 0.14 * anim.moveBlend + idleBreath;

        ud.bodyTilt.position.y = bob - (f.defending ? 0.08 : 0) - ((f.casting || f.switching) ? 0.06 : 0);
        ud.bodyTilt.position.x = hasParalyze ? (Math.random() - 0.5) * 0.14 : 0;
        ud.bodyTilt.position.z = hasParalyze ? (Math.random() - 0.5) * 0.14 : 0;
        ud.bodyTilt.rotation.y = 0;

        // 空中轉向傾斜 (banking roll)
        anim.bankRoll += ((isAirborne ? Math.max(-0.32, Math.min(0.32, dYaw * 1.4)) : 0) - anim.bankRoll) * (1.0 - Math.exp(-10.0 * dt));
        ud.bodyTilt.rotation.z = (isStunned ? Math.sin(this.animClock * 12.0) * 0.22 : anim.bankRoll) + anim.knockTiltZ;
        ud.headPivot.rotation.x = hasSleep ? 0.45 : ((f.casting || f.switching) ? 0.28 : idleBreath * 1.2);
        ud.headPivot.rotation.z = isStunned ? Math.cos(this.animClock * 10.0) * 0.18 : 0;

        const targetPitch = (f.dash_anim_ticks > 0 ? 0.52 : (f.overdrive ? 0.34 : 0.22 * anim.moveBlend));
        anim.leanPitch += (targetPitch - anim.leanPitch) * (1.0 - Math.exp(-14.0 * dt));

        if (isJumpMob) {
          const airMax = Math.max(1, f.z_air_max || 18);
          const subAir = Math.max(0, (f.z_air_timer || 0) - Math.min(1.0, ud.tickAge * 20.0));
          const jp = Math.min(1.0, Math.max(0.0, 1.0 - (subAir / airMax)));
          const isDropPrep = f.pending_finisher_id === "fantasy_drop" || f.pending_finisher_id === "true_final_fantasy_drop";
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

        // 武器分型 60fps 連擊 / 射擊 / 技能施法 / 二段必殺蓄力姿勢
        if (f.attack_anim_ticks > 0) {
          const aStyle = f.attack_anim_style || "SLASH";
          const wid = f.weapon_id || "";
          const comboFlip = (f.attack_combo_step || 0) === 1 ? -1 : 1;
          const maxT = Math.max(8, f.attack_anim_max || 12);
          const subAtk = Math.max(0, f.attack_anim_ticks - Math.min(1.0, ud.tickAge * 20.0));
          const p = Math.min(1.0, Math.max(0.0, 1.0 - (subAtk / maxT)));

          if (aStyle === "SLAM" || wid === "breaker_hammer") {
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
          } else if (aStyle === "PUNCH" || wid === "creation_gauntlet" || wid === "mole_claws") {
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
          } else if (wid === "impact_shield" || wid === "immortal_rock_shield") {
            const bash = Math.sin(p * Math.PI);
            ud.bodyTilt.rotation.x = 0.28 * bash + anim.knockTiltX;
            ud.leftArmPivot.rotation.set(-1.35 * bash, 0, -0.45);
            ud.rightArmPivot.rotation.set(-0.4, 0, 0.2);
          } else if (aStyle === "THRUST" || aStyle === "STAB") {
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
          } else if (aStyle === "WHIP" || aStyle === "SLASH") {
            const wide = wid === "reaper_scythe" ? 1.35 : 1.0;
            if (p < 0.30) {
              const w = p / 0.30;
              ud.bodyTilt.rotation.y = 0.55 * w * comboFlip * wide;
              ud.bodyTilt.rotation.x = -0.15 * w + anim.knockTiltX;
              ud.rightArmPivot.rotation.set(-1.7 * w, 0, -1.25 * w * comboFlip);
              ud.leftArmPivot.rotation.set(wid === "reaper_scythe" ? -1.4 * w : -0.6 * w, 0, 0.3);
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
          } else if (aStyle === "CAST_ROAR") {
            const roar = Math.sin(p * Math.PI);
            ud.bodyTilt.rotation.x = -0.34 * roar + anim.knockTiltX;
            ud.headPivot.rotation.x = -0.35 * roar;
            ud.leftArmPivot.rotation.set(-2.1 * roar, 0, 0.65 * roar);
            ud.rightArmPivot.rotation.set(-2.1 * roar, 0, -0.65 * roar);
          } else if (aStyle === "CAST_CHANNEL") {
            const ch = Math.sin(p * Math.PI);
            ud.leftArmPivot.rotation.set(-1.35 * ch, 0, -0.45 * ch);
            ud.rightArmPivot.rotation.set(-1.35 * ch, 0, 0.45 * ch);
          } else if (aStyle === "ARROW") {
            ud.bodyTilt.rotation.y = 0.45;
            ud.leftArmPivot.rotation.set(-1.55, 0, 0.15);
            ud.rightArmPivot.rotation.set(-1.55, 0, p < 0.45 ? -0.45 : 0.1);
          } else {
            const rec = p < 0.25 ? 0 : (p < 0.55 ? Math.sin(((p - 0.25) / 0.30) * Math.PI) : 0);
            const kick = aStyle === "CANNON" ? 0.52 : 0.32;
            ud.bodyTilt.rotation.x = 0.10 - kick * rec + anim.knockTiltX;
            ud.rightArmPivot.rotation.set(-1.55 - kick * 1.2 * rec, 0, 0);
            ud.leftArmPivot.rotation.set(-1.35 - kick * 0.7 * rec, 0, -0.2);
          }
        } else if (f.pending_finisher_id === "divine_judgment") {
          ud.rightArmPivot.rotation.set(-2.65, 0, -0.2);
          ud.leftArmPivot.rotation.set(-0.5, 0, 0.25);
        } else if (f.pending_finisher_id === "fantasy_drop" || f.pending_finisher_id === "true_final_fantasy_drop") {
          ud.leftArmPivot.rotation.set(-2.4, 0, 0.4);
          ud.rightArmPivot.rotation.set(-2.4, 0, -0.4);
        } else if (f.defending) {
          ud.leftArmPivot.rotation.set(-1.15, 0, -0.65);
          ud.rightArmPivot.rotation.set(-0.65, 0, 0.35);
        } else if (f.casting || f.switching) {
          const w = Math.sin(this.animClock * 11.0) * 0.18;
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
      }

      // 3. 投射物 60fps 外插與彈出旋轉（整體子彈與必殺氣功彈顯著放大，遠距清晰可辨）
      for (const [, m] of this.projMeshes) {
        const ud = m.userData;
        ud.spawnAge = (ud.spawnAge || 0) + dt;
        const baseScale = ud.style === "KI_BLAST" ? 2.25 : (ud.style === "CANNON" || ud.style === "FLAME" || ud.style === "WAVE" ? 2.0 : 1.75);
        const popS = Math.min(1.0, 0.35 + (ud.spawnAge / 0.08) * 0.65) * baseScale;
        const pulse = ud.style === "KI_BLAST" ? (1.0 + Math.sin(this.animClock * 18.0) * 0.14) : 1.0;
        m.scale.setScalar(popS * pulse);
        if (!this.timeFreezeActive && ud.vx !== undefined) {
          m.position.x += ud.vx * 20.0 * dt;
          m.position.z += ud.vy * 20.0 * dt;
        }
        if (ud.style === "FLAME" || ud.style === "CANNON" || ud.style === "ARROW" || ud.style === "WAVE") {
          m.rotation.z += 9.0 * dt;
        }
      }
    }

    render() {
      this.renderer.render(this.scene, this.camera);
    }
  }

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
  global.ArtEngine = ArtEngine;
  global.elementCssV2 = (elem) => elementColors(elem).css;
})(window);

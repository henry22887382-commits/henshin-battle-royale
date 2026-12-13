// ============================================================================
// web/art/voxel_core.js — 微體素核心工具、共享材質、VoxelMeshBuilder 與元素色表
// ============================================================================
(function (global) {
  "use strict";
  const Art = (global.__Art = global.__Art || {});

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


  function elementColors(elem) {
    if (elem === "FIRE")     return { core: 0xFFF3A8, main: 0xFF7A1E, dark: 0xDC2626, css: "#fb923c" };
    if (elem === "ELECTRIC") return { core: 0xFFFFFF, main: 0xFACC15, dark: 0x3B82F6, css: "#fde047" };
    if (elem === "ICE")      return { core: 0xF0F9FF, main: 0x67E8F9, dark: 0x0284C7, css: "#67e8f9" };
    if (elem === "WATER")    return { core: 0xE0F2FE, main: 0x38BDF8, dark: 0x1D4ED8, css: "#38bdf8" };
    if (elem === "WIND")     return { core: 0xECFDF5, main: 0x4ADE80, dark: 0x059669, css: "#4ade80" };
    return { core: 0xFFFFFF, main: 0x60A5FA, dark: 0x2563EB, css: "#ffffff" };
  }

  const lightningUnitGeo = new THREE.BoxGeometry(1, 1, 1);
  const lightningYellowMat = new THREE.MeshBasicMaterial({ color: 0xFACC15 });
  const lightningWhiteMat = new THREE.MeshBasicMaterial({ color: 0xFFFFFF });

  const PROTECTED_GEOS = new Set([lightningUnitGeo]);
  const PROTECTED_MATS = new Set([
    sharedMatteMat, sharedEmissiveMat, sharedOutlineMat,
    lightningYellowMat, lightningWhiteMat,
  ]);

  Object.assign(Art, {
    voxHash, hexToRgb, parseHex,
    AO_CURVE, VOX_FACES,
    sharedMatteMat, sharedEmissiveMat, sharedOutlineMat,
    attachSmoothNormals, VoxelMeshBuilder,
    elementColors,
    lightningUnitGeo, lightningYellowMat, lightningWhiteMat,
    PROTECTED_GEOS, PROTECTED_MATS,
  });
})(window);

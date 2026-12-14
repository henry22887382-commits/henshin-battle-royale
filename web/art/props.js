// ============================================================================
// web/art/props.js — 0.05m 微體素靜態物件與場景裝置工廠
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const { voxHash, VoxelMeshBuilder } = Art;

  // ============================================================================
  // 3. 0.05m 精細微體素靜態物件與場景裝置工廠（建築、汽車、樹、貨櫃、販賣機、空投）
  // ============================================================================
  const propTemplateCache = new Map();
  const OBSTACLE_BUILDERS = Object.create(null);
  const DEVICE_BUILDERS = Object.create(null);

  function registerObstacleModel(kind, builderFn) {
    OBSTACLE_BUILDERS[kind] = builderFn;
  }
  function registerDeviceModel(kind, builderFn) {
    DEVICE_BUILDERS[kind] = builderFn;
  }

  // ============================================================================
  // 假像素（MC 皮膚原理）程序化像素貼圖引擎：NearestFilter 銳利像素 + 低多邊形精細建築構件
  // 1 公尺 = 16 像素（0.0625m/px），與 0.05m 微體素角色 100% 無縫融合，頂點數暴降 50 倍！
  // ============================================================================
  const pixelTexCache = new Map();
  const solidMatCache = new Map();
  const unitBoxGeo = new THREE.BoxGeometry(1, 1, 1);

  function getSolidMat(hex, opts = {}) {
    const k = `${hex}_${opts.r ?? 0.82}_${opts.m ?? 0.08}_${opts.em ?? 0}_${opts.op ?? 1}`;
    if (solidMatCache.has(k)) return solidMatCache.get(k);
    let mat;
    if (opts.em) {
      mat = new THREE.MeshBasicMaterial({ color: hex });
    } else {
      mat = new THREE.MeshStandardMaterial({
        color: hex,
        roughness: opts.r ?? 0.82,
        metalness: opts.m ?? 0.08,
        transparent: (opts.op ?? 1) < 1,
        opacity: opts.op ?? 1,
      });
    }
    mat.userData._sharedMat = true;
    solidMatCache.set(k, mat);
    return mat;
  }

  function makePixelTex(key, w, h, drawFn) {
    if (pixelTexCache.has(key)) return pixelTexCache.get(key);
    const cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    const g = cv.getContext("2d");
    g.imageSmoothingEnabled = false;
    drawFn(g, w, h);
    const tex = new THREE.CanvasTexture(cv);
    tex.magFilter = THREE.NearestFilter;
    tex.minFilter = THREE.NearestMipmapLinearFilter;
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    if (THREE.SRGBColorSpace) tex.colorSpace = THREE.SRGBColorSpace;
    pixelTexCache.set(key, tex);
    return tex;
  }

  function addPart(grp, geo, mat, x, y, z, sx = 1, sy = 1, sz = 1, cast = true, recv = true) {
    const m = new THREE.Mesh(geo, mat);
    m.position.set(x, y, z);
    if (sx !== 1 || sy !== 1 || sz !== 1) m.scale.set(sx, sy, sz);
    m.castShadow = cast;
    m.receiveShadow = recv;
    grp.add(m);
    return m;
  }

  function addBoxPart(grp, w, h, d, x, y, z, mat, cast = true, recv = true) {
    return addPart(grp, unitBoxGeo, mat, x, y, z, w, h, d, cast, recv);
  }

  // 像素貼圖：建築立面（每 128×128 = 8m 寬 × 8m 高，含磚縫、樓層腰線、深凹窗框、玻璃高光與室內微光）
  function getBuildingFacadeMat(style, repX, repY) {
    const baseTex = makePixelTex(`fac_${style}`, 128, 128, (g, W, H) => {
      const cfg = {
        NEON_TOWER: { wall: "#334155", brick: "#283548", trim: "#1E293B", winBg: "#0F172A", winGl: "#38BDF8", winHi: "#BAE6FD", base: "#1E293B", lit: "#22D3EE" },
        OFFICE:     { wall: "#CBD5E1", brick: "#B8C5D6", trim: "#64748B", winBg: "#1E3A5F", winGl: "#60A5FA", winHi: "#DBEAFE", base: "#475569", lit: "#93C5FD" },
        APARTMENT:  { wall: "#D6C3A5", brick: "#C4AE8C", trim: "#9A8468", winBg: "#3B2F2F", winGl: "#FDE68A", winHi: "#FEF9C3", base: "#57534E", lit: "#FBBF24" },
        WATCHTOWER: { wall: "#7C8B9E", brick: "#68778A", trim: "#3F4D5E", winBg: "#1E293B", winGl: "#FACC15", winHi: "#FEF08A", base: "#334155", lit: "#FB923C" },
      }[style] || { wall: "#D6C3A5", brick: "#C4AE8C", trim: "#9A8468", winBg: "#3B2F2F", winGl: "#FDE68A", winHi: "#FEF9C3", base: "#57534E", lit: "#FBBF24" };

      g.fillStyle = cfg.wall;
      g.fillRect(0, 0, W, H);
      // 精細像素砌塊／水泥板接縫
      for (let y = 0; y < H; y += 4) {
        for (let x = 0; x < W; x += 8) {
          const hVal = voxHash(x, y, 7, 13);
          if (hVal > 0.62) {
            g.fillStyle = cfg.brick;
            g.fillRect(x + ((y >> 2) % 2) * 4, y, 7, 3);
          }
        }
      }
      // 2.5 層樓佈局（每層 52px ≈ 3.2m）
      const floorH = 52;
      for (let f = 0; f < 3; f++) {
        const yBot = H - f * floorH;
        const yTop = yBot - floorH;
        // 樓層水平腰線與陰影線
        g.fillStyle = cfg.trim;
        g.fillRect(0, yBot - 5, W, 5);
        g.fillStyle = "rgba(15,23,42,0.28)";
        g.fillRect(0, yBot - 7, W, 2);
        // 窗戶列（每 32px 一扇寬 18px × 高 26px 精細窗戶）
        if (f > 0) {
          for (let wx = 7; wx < W - 10; wx += 32) {
            const wy = yTop + 12;
            // 外框陰影與窗台
            g.fillStyle = cfg.trim;
            g.fillRect(wx - 2, wy - 2, 22, 30);
            g.fillStyle = "rgba(15,23,42,0.45)";
            g.fillRect(wx - 2, wy + 28, 22, 3);
            // 深色玻璃底
            const isLit = voxHash(wx, f, 3, 71) > 0.36;
            g.fillStyle = isLit ? cfg.winGl : cfg.winBg;
            g.fillRect(wx, wy, 18, 26);
            // 窗格十字框 + 斜向像素反光
            g.fillStyle = cfg.trim;
            g.fillRect(wx + 8, wy, 2, 26);
            g.fillRect(wx, wy + 12, 18, 2);
            g.fillStyle = isLit ? cfg.winHi : "rgba(148,163,184,0.35)";
            g.fillRect(wx + 2, wy + 2, 4, 3);
            g.fillRect(wx + 2, wy + 5, 2, 4);
            g.fillRect(wx + 11, wy + 15, 4, 3);
          }
        } else {
          // 1F 石材基座與櫥窗格柵
          g.fillStyle = cfg.base;
          g.fillRect(0, H - 14, W, 14);
          for (let sx = 6; sx < W - 12; sx += 32) {
            g.fillStyle = cfg.trim;
            g.fillRect(sx - 2, H - 40, 24, 26);
            g.fillStyle = cfg.lit;
            g.fillRect(sx, H - 38, 20, 22);
            g.fillStyle = "rgba(255,255,255,0.45)";
            g.fillRect(sx + 2, H - 36, 5, 18);
          }
        }
      }
      // 垂直結構柱陰影條
      g.fillStyle = "rgba(15,23,42,0.16)";
      g.fillRect(0, 0, 3, H);
      g.fillRect(W - 3, 0, 3, H);
    });
    const tex = baseTex.clone();
    tex.needsUpdate = true;
    tex.repeat.set(Math.max(1, repX), Math.max(1, repY));
    const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.78, metalness: style === "NEON_TOWER" ? 0.25 : 0.08 });
    mat.userData._sharedMat = true;
    return mat;
  }

  // 像素貼圖：建築屋頂（磁磚／防水層拼接、邊緣 AO 暗角、排水口、停機坪 H 標）
  function getBuildingRoofMat(style, isHelipad = false) {
    const key = `roof_${style}_${isHelipad ? 1 : 0}`;
    const tex = makePixelTex(key, 128, 128, (g, W, H) => {
      const cfg = {
        NEON_TOWER: { a: "#3B4A5E", b: "#324052", line: "#222E3D" },
        OFFICE:     { a: "#5E728A", b: "#52657C", line: "#3C4C60" },
        APARTMENT:  { a: "#B8563A", b: "#A44930", line: "#7C3420" },
        WATCHTOWER: { a: "#566475", b: "#4A5768", line: "#334155" },
      }[style] || { a: "#64748B", b: "#546478", line: "#334155" };
      g.fillStyle = cfg.a;
      g.fillRect(0, 0, W, H);
      // 8x8 像素鋪面格紋與雜點質感
      for (let y = 0; y < H; y += 8) {
        for (let x = 0; x < W; x += 8) {
          g.fillStyle = ((x + y) / 8) % 2 === 0 ? cfg.a : cfg.b;
          g.fillRect(x, y, 8, 8);
          if (voxHash(x, y, 11, 5) > 0.7) {
            g.fillStyle = "rgba(15,23,42,0.14)";
            g.fillRect(x + 2, y + 2, 4, 4);
          }
          g.fillStyle = cfg.line;
          g.fillRect(x, y, 8, 1);
          g.fillRect(x, y, 1, 8);
        }
      }
      // 四周女兒牆根部環境遮蔽（AO 暗邊）
      g.fillStyle = "rgba(15,23,42,0.34)";
      g.fillRect(0, 0, W, 6); g.fillRect(0, H - 6, W, 6);
      g.fillRect(0, 0, 6, H); g.fillRect(W - 6, 0, 6, H);
      // 黃黑警示外框線
      g.fillStyle = "rgba(250,204,21,0.55)";
      g.fillRect(10, 10, W - 20, 2); g.fillRect(10, H - 12, W - 20, 2);
      g.fillRect(10, 10, 2, H - 20); g.fillRect(W - 12, 10, 2, H - 20);
      if (isHelipad) {
        g.strokeStyle = "#FACC15"; g.lineWidth = 4;
        g.beginPath(); g.arc(W / 2, H / 2, 34, 0, Math.PI * 2); g.stroke();
        g.fillStyle = "#FACC15";
        g.fillRect(W / 2 - 14, H / 2 - 18, 6, 36);
        g.fillRect(W / 2 + 8, H / 2 - 18, 6, 36);
        g.fillRect(W / 2 - 14, H / 2 - 3, 28, 6);
      }
    });
    const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.88, metalness: 0.05 });
    mat.userData._sharedMat = true;
    return mat;
  }

  // 像素貼圖：石造高台與神殿遺址（清晰石磚縫、苔蘚／金紋細節、完全不白茫茫！）
  function getStoneTexMat(isRuin, isTop, repX, repY) {
    const key = `stone_${isRuin ? "R" : "S"}_${isTop ? "T" : "W"}`;
    const baseTex = makePixelTex(key, 64, 64, (g, W, H) => {
      const c1 = isRuin ? (isTop ? "#C8B48C" : "#9E8864") : (isTop ? "#7C8B9E" : "#5B6B7F");
      const c2 = isRuin ? (isTop ? "#B8A27A" : "#8A7654") : (isTop ? "#6C7C90" : "#4E5D70");
      const mortar = isRuin ? "#5C4D34" : "#334155";
      const hi = isRuin ? "#DECBA6" : "#94A3B8";
      g.fillStyle = mortar;
      g.fillRect(0, 0, W, H);
      const bh = isTop ? 16 : 8, bw = 16;
      for (let y = 0; y < H; y += bh) {
        const shift = ((y / bh) % 2) * 8;
        for (let x = -8; x < W; x += bw) {
          const hVal = voxHash(x + 100, y, isRuin ? 3 : 9, 41);
          g.fillStyle = hVal > 0.5 ? c1 : c2;
          g.fillRect(x + shift + 1, y + 1, bw - 2, bh - 2);
          g.fillStyle = hi;
          g.fillRect(x + shift + 1, y + 1, bw - 2, 1);
          if (hVal > 0.84) {
            g.fillStyle = isRuin ? "#D97706" : "#4D7C52";
            g.fillRect(x + shift + 3, y + 3, 4, 2);
          }
        }
      }
      if (isTop && isRuin) {
        g.fillStyle = "rgba(217,119,6,0.55)";
        g.fillRect(0, 0, W, 3); g.fillRect(0, H - 3, W, 3);
      }
    });
    const tex = baseTex.clone();
    tex.needsUpdate = true;
    tex.repeat.set(Math.max(1, repX), Math.max(1, repY));
    const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.86, metalness: 0.06 });
    mat.userData._sharedMat = true;
    return mat;
  }

  // 像素貼圖：天橋／木棧橋橋面
  function getBridgeDeckMat(isSky, repX, repY) {
    const baseTex = makePixelTex(`bdeck_${isSky ? "SKY" : "WOOD"}`, 64, 64, (g, W, H) => {
      if (isSky) {
        g.fillStyle = "#475569";
        g.fillRect(0, 0, W, H);
        for (let y = 0; y < H; y += 8) {
          for (let x = 0; x < W; x += 8) {
            g.fillStyle = ((x + y) / 8) % 2 === 0 ? "#4E5E73" : "#425064";
            g.fillRect(x, y, 7, 7);
          }
        }
        g.fillStyle = "#FACC15";
        g.fillRect(0, 3, W, 3); g.fillRect(0, H - 6, W, 3);
        g.fillStyle = "#94A3B8";
        g.fillRect(0, H / 2 - 1, W, 2);
      } else {
        g.fillStyle = "#5C3A1E";
        g.fillRect(0, 0, W, H);
        for (let x = 0; x < W; x += 8) {
          g.fillStyle = voxHash(x, 1, 2, 17) > 0.5 ? "#A16B3B" : "#8E5B2F";
          g.fillRect(x + 1, 0, 6, H);
          g.fillStyle = "#3E2712";
          g.fillRect(x + 3, 5, 2, 2); g.fillRect(x + 3, H - 7, 2, 2);
        }
      }
    });
    const tex = baseTex.clone();
    tex.needsUpdate = true;
    tex.repeat.set(Math.max(1, repX), Math.max(1, repY));
    const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: isSky ? 0.65 : 0.85, metalness: isSky ? 0.25 : 0.05 });
    mat.userData._sharedMat = true;
    return mat;
  }

  // 像素貼圖：貨櫃波浪鐵皮與木箱
  function getContainerMat(isOrange, repX, repY) {
    const baseTex = makePixelTex(`cont_${isOrange ? "O" : "B"}`, 64, 64, (g, W, H) => {
      const cMain = isOrange ? "#C85A28" : "#2D6A9F";
      const cDark = isOrange ? "#8F3B16" : "#1C4970";
      const cHi   = isOrange ? "#E07A48" : "#4A8BC2";
      g.fillStyle = cMain; g.fillRect(0, 0, W, H);
      for (let x = 0; x < W; x += 6) {
        g.fillStyle = cDark; g.fillRect(x, 4, 2, H - 8);
        g.fillStyle = cHi;   g.fillRect(x + 2, 4, 1, H - 8);
      }
      g.fillStyle = "#334155";
      g.fillRect(0, 0, W, 4); g.fillRect(0, H - 4, W, 4);
      g.fillStyle = "rgba(248,250,252,0.75)";
      g.fillRect(8, 12, 16, 4); g.fillRect(8, 18, 10, 3);
    });
    const tex = baseTex.clone();
    tex.needsUpdate = true;
    tex.repeat.set(Math.max(1, repX), Math.max(1, repY));
    const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.68, metalness: 0.32 });
    mat.userData._sharedMat = true;
    return mat;
  }

  function getCrateMat(isIron) {
    const tex = makePixelTex(`crate_${isIron ? "I" : "W"}`, 64, 64, (g, W, H) => {
      const bg = isIron ? "#475569" : "#A6713E";
      const dark = isIron ? "#334155" : "#754C24";
      const frame = isIron ? "#64748B" : "#8A5A2B";
      const bolt = isIron ? "#94A3B8" : "#334155";
      g.fillStyle = bg; g.fillRect(0, 0, W, H);
      for (let y = 8; y < H - 8; y += 8) {
        g.fillStyle = dark; g.fillRect(6, y, W - 12, 2);
      }
      // 外框 + 對角斜撐
      g.fillStyle = frame;
      g.fillRect(0, 0, W, 7); g.fillRect(0, H - 7, W, 7);
      g.fillRect(0, 0, 7, H); g.fillRect(W - 7, 0, 7, H);
      g.strokeStyle = frame; g.lineWidth = 6;
      g.beginPath(); g.moveTo(6, 6); g.lineTo(W - 6, H - 6); g.stroke();
      // 四角鐵件與鉚釘
      g.fillStyle = bolt;
      for (const [bx, by] of [[1, 1], [W - 7, 1], [1, H - 7], [W - 7, H - 7]]) {
        g.fillRect(bx, by, 6, 6);
      }
    });
    const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: isIron ? 0.55 : 0.85, metalness: isIron ? 0.45 : 0.05 });
    mat.userData._sharedMat = true;
    return mat;
  }

  function buildBuildingModel(w, d, h, styleIdx, styleName = "", rotDeg = 0) {
    // 假像素（MC 皮膚原理）＋ 真實比例多層立體建築：
    // 1F 石材基座 + 像素立面貼圖 + 四角結構柱 + 樓層腰線 + 正面入口雨遮/招牌 + 豐富天台機房/管線/冷氣/水塔/天線
    const st = styleName || ["NEON_TOWER", "OFFICE", "APARTMENT", "WATCHTOWER"][styleIdx % 4];
    const key = `bld_mc_${Math.round(w)}_${Math.round(d)}_${Math.round(h * 10)}_${st}_${rotDeg}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const grp = new THREE.Group();
    const pal = {
      NEON_TOWER: { trim: 0x1E293B, parapet: 0x334155, accent: 0x22D3EE, awning: 0xF43F5E, plinth: 0x0F172A },
      OFFICE:     { trim: 0x64748B, parapet: 0x475569, accent: 0x38BDF8, awning: 0x2563EB, plinth: 0x334155 },
      APARTMENT:  { trim: 0x8C7355, parapet: 0x7A3E2A, accent: 0xFBBF24, awning: 0xDC2626, plinth: 0x44403C },
      WATCHTOWER: { trim: 0x475569, parapet: 0x334155, accent: 0xF97316, awning: 0xEA580C, plinth: 0x1E293B },
    }[st] || { trim: 0x64748B, parapet: 0x475569, accent: 0x38BDF8, awning: 0x2563EB, plinth: 0x334155 };

    const trimMat = getSolidMat(pal.trim, { r: 0.78, m: 0.15 });
    const parapetMat = getSolidMat(pal.parapet, { r: 0.82, m: 0.10 });
    const plinthMat = getSolidMat(pal.plinth, { r: 0.88, m: 0.08 });
    const metalMat = getSolidMat(0x64748B, { r: 0.45, m: 0.55 });
    const darkMetalMat = getSolidMat(0x1E293B, { r: 0.50, m: 0.50 });
    const accentEmMat = getSolidMat(pal.accent, { em: 1 });
    const awningMat = getSolidMat(pal.awning, { r: 0.65, m: 0.12 });

    // 1. 建築主體（每面獨立像素重複，1m = 16px，零拉伸！）
    const facX = getBuildingFacadeMat(st, Math.max(1, Math.round(d / 8)), Math.max(1, h / 8));
    const facZ = getBuildingFacadeMat(st, Math.max(1, Math.round(w / 8)), Math.max(1, h / 8));
    const roofMat = getBuildingRoofMat(st, st === "OFFICE" && w >= 16 && d >= 14);
    const bodyGeo = new THREE.BoxGeometry(w, h, d);
    const bodyMesh = new THREE.Mesh(bodyGeo, [facX, facX, roofMat, plinthMat, facZ, facZ]);
    bodyMesh.position.y = h * 0.5;
    bodyMesh.castShadow = true;
    bodyMesh.receiveShadow = true;
    grp.add(bodyMesh);

    // 2. 1F 突出基座線腳 + 四角立體結構柱 + 樓層立體腰線（產生真實投影！）
    addBoxPart(grp, w + 0.36, 0.7, d + 0.36, 0, 0.35, 0, plinthMat);
    for (const [cx, cz] of [[-w * 0.5, -d * 0.5], [w * 0.5, -d * 0.5], [-w * 0.5, d * 0.5], [w * 0.5, d * 0.5]]) {
      addBoxPart(grp, 0.72, h + 0.95, 0.72, cx, (h + 0.95) * 0.5, cz, trimMat);
    }
    for (let fy = 3.2; fy < h - 0.6; fy += 3.2) {
      addBoxPart(grp, w + 0.28, 0.28, d + 0.28, 0, fy, 0, trimMat);
    }
    // 霓虹大樓外牆發光飾條 + 側面直式霓虹看板
    if (st === "NEON_TOWER") {
      addBoxPart(grp, w + 0.36, 0.22, d + 0.36, 0, h - 0.35, 0, accentEmMat, false, false);
      addBoxPart(grp, 0.35, Math.min(4.2, h * 0.5), 1.4, w * 0.5 + 0.45, h * 0.55, 0, darkMetalMat);
      addBoxPart(grp, 0.40, Math.min(3.8, h * 0.45), 1.1, w * 0.5 + 0.48, h * 0.55, 0, accentEmMat, false, false);
    }

    // 3. 1F 入口雨遮與門面（放在面向鏡頭或道路的一側，不旋轉主體 AABB！）
    const frontSign = (rotDeg === 180) ? -1 : 1;
    const doorZ = frontSign * (d * 0.5 + 0.45);
    addBoxPart(grp, Math.min(4.4, w * 0.32), 0.26, 1.0, 0, 2.7, doorZ, awningMat);
    addBoxPart(grp, Math.min(3.2, w * 0.24), 2.5, 0.16, 0, 1.25, frontSign * (d * 0.5 + 0.06), getSolidMat(0xFEF08A, { em: 1 }), false, false);

    // 4. 屋頂 3D 女兒牆（四面獨立立體牆 + 金屬壓頂條）
    const pH = 0.85, pT = 0.38;
    addBoxPart(grp, w + 0.12, pH, pT, 0, h + pH * 0.5, -d * 0.5 + pT * 0.5, parapetMat);
    addBoxPart(grp, w + 0.12, pH, pT, 0, h + pH * 0.5,  d * 0.5 - pT * 0.5, parapetMat);
    addBoxPart(grp, pT, pH, d - pT * 2, -w * 0.5 + pT * 0.5, h + pH * 0.5, 0, parapetMat);
    addBoxPart(grp, pT, pH, d - pT * 2,  w * 0.5 - pT * 0.5, h + pH * 0.5, 0, parapetMat);
    // 女兒牆金屬壓頂
    addBoxPart(grp, w + 0.22, 0.12, pT + 0.12, 0, h + pH + 0.06, -d * 0.5 + pT * 0.5, trimMat);
    addBoxPart(grp, w + 0.22, 0.12, pT + 0.12, 0, h + pH + 0.06,  d * 0.5 - pT * 0.5, trimMat);
    addBoxPart(grp, pT + 0.12, 0.12, d - pT * 2, -w * 0.5 + pT * 0.5, h + pH + 0.06, 0, trimMat);
    addBoxPart(grp, pT + 0.12, 0.12, d - pT * 2,  w * 0.5 - pT * 0.5, h + pH + 0.06, 0, trimMat);

    // 5. 豐富屋頂立體設施（從俯視角 80% 視線看屋頂，絕不再光禿禿！）
    if (w >= 11 && d >= 10) {
      // 樓梯間屋突機房（含斜雨棚 + 深色鐵門）
      const phW = Math.min(4.6, w * 0.26), phD = Math.min(3.8, d * 0.24), phH = 2.3;
      const phX = -w * 0.28, phZ = -d * 0.24;
      addBoxPart(grp, phW, phH, phD, phX, h + phH * 0.5, phZ, trimMat);
      addBoxPart(grp, phW + 0.35, 0.24, phD + 0.35, phX, h + phH + 0.12, phZ, parapetMat);
      addBoxPart(grp, 1.1, 1.9, 0.14, phX, h + 0.95, phZ + phD * 0.5 + 0.05, darkMetalMat);

      // 雙組大型中央空調冷卻機組 + 頂部黑色風扇網格 + 鍍鋅銀色通風管線
      const acX = w * 0.26, acZ = -d * 0.24;
      for (let i = 0; i < 2; i++) {
        const ax = acX - i * 2.1;
        addBoxPart(grp, 1.65, 1.15, 1.45, ax, h + 0.58, acZ, metalMat);
        addBoxPart(grp, 1.15, 0.12, 1.05, ax, h + 1.18, acZ, darkMetalMat);
      }
      // 連接屋突與冷氣的銀色立體管線
      addBoxPart(grp, Math.max(2.0, (acX - phX) * 0.72), 0.42, 0.46, (acX + phX) * 0.5, h + 0.35, acZ + 0.9, metalMat);

      // 依建築風格配置專屬屋頂地標
      if (st === "APARTMENT" || st === "WATCHTOWER") {
        // 腳架圓柱水塔
        const wtX = -w * 0.28, wtZ = d * 0.24;
        for (const [lx, lz] of [[-0.7, -0.7], [0.7, -0.7], [-0.7, 0.7], [0.7, 0.7]]) {
          addBoxPart(grp, 0.18, 1.2, 0.18, wtX + lx, h + 0.6, wtZ + lz, darkMetalMat);
        }
        const tankGeo = new THREE.CylinderGeometry(1.15, 1.15, 2.0, 12);
        addPart(grp, tankGeo, metalMat, wtX, h + 2.1, wtZ);
        const capGeo = new THREE.ConeGeometry(1.25, 0.65, 12);
        addPart(grp, capGeo, darkMetalMat, wtX, h + 3.4, wtZ);
      } else if (st === "NEON_TOWER") {
        // 霓虹天台大型發光看板架
        const bbX = 0, bbZ = d * 0.28;
        addBoxPart(grp, 0.24, 2.6, 0.24, bbX - 2.4, h + 1.3, bbZ, darkMetalMat);
        addBoxPart(grp, 0.24, 2.6, 0.24, bbX + 2.4, h + 1.3, bbZ, darkMetalMat);
        addBoxPart(grp, 6.2, 1.9, 0.32, bbX, h + 2.1, bbZ, darkMetalMat);
        addBoxPart(grp, 5.7, 1.45, 0.38, bbX, h + 2.1, bbZ, accentEmMat, false, false);
      } else if (st === "OFFICE") {
        // 辦公樓斜頂藍玻採光罩（避開中央停機坪 H 標）
        addBoxPart(grp, 4.4, 0.65, 2.2, w * 0.22, h + 0.35, d * 0.26, darkMetalMat);
        addBoxPart(grp, 4.0, 0.45, 1.85, w * 0.22, h + 0.62, d * 0.26, getSolidMat(0x38BDF8, { r: 0.15, m: 0.35, op: 0.78 }));
      }
      // 通訊天線桿 + 航空警示紅燈
      const antX = w * 0.36, antZ = d * 0.34;
      addBoxPart(grp, 0.14, 3.4, 0.14, antX, h + 1.7, antZ, metalMat);
      addBoxPart(grp, 0.28, 0.28, 0.28, antX, h + 3.45, antZ, getSolidMat(0xEF4444, { em: 1 }), false, false);
    }

    grp.userData._sharedTemplate = true;
    propTemplateCache.set(key, grp);
    return grp.clone();
  }

  function buildTreeModel(h, styleIdx, styleName = "") {
    // 0.10m 高精細多樹種（OAK 闊葉 / PINE 冷杉松柏 / SAKURA 粉櫻）
    const st = styleName || ["OAK", "PINE", "SAKURA"][styleIdx % 3];
    const key = `tree3_${Math.round(h)}_${st}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
    const vb = new VoxelMeshBuilder(0.10, 0.04);
    const trunkH = Math.max(18, Math.round((h * 0.48) / 0.10));
    vb.fillCyl(0, 0, trunkH, 0, st === "PINE" ? 2.1 : 2.6, 0x7A4E32);
    vb.fillBox(-5, 0, -1, 5, 2, 1, 0x6B442A);
    vb.fillBox(-1, 0, -5, 1, 2, 5, 0x6B442A);
    if (st === "PINE") {
      // 尖塔多層松柏冷杉
      const pal = [0x1B5E3A, 0x267347, 0x358C56];
      const pick = (x, y, z) => pal[Math.floor(voxHash(x, y, z, 7) * 3) % 3];
      for (let tier = 0; tier < 4; tier++) {
        const y0 = trunkH - 4 + tier * 9;
        const rMax = 11 - tier * 2.2;
        for (let dy = 0; dy < 10; dy++) {
          const r = Math.max(1.0, rMax * (1 - dy / 11));
          vb.fillCyl(0, y0 + dy, y0 + dy, 0, r, pick(tier, dy, 0));
        }
      }
      vb.fillBox(-1, trunkH + 32, -1, 1, trunkH + 36, 1, 0x358C56);
    } else {
      vb.fillBox(2, trunkH - 3, 0, 7, trunkH + 2, 1, 0x7A4E32);
      vb.fillBox(-7, trunkH - 1, -1, -2, trunkH + 3, 1, 0x7A4E32);
      const leafPal = st === "SAKURA"
        ? [0xE87A98, 0xF9B4C6, 0xFFE6EE]
        : [0x2F7A3E, 0x4EA352, 0x8ED46C];
      const pickLeaf = (x, y, z) => leafPal[Math.floor(voxHash(x, y, z, 5) * 3) % 3];
      vb.fillSphere(0, trunkH + 11, 0, 10.2, pickLeaf, false, 0.82, 2.0, 11);
      vb.fillSphere(7, trunkH + 7, 4, 6.8, pickLeaf, false, 0.85, 1.4, 23);
      vb.fillSphere(-7, trunkH + 8, -3, 7.0, pickLeaf, false, 0.85, 1.4, 31);
      vb.fillSphere(2, trunkH + 6, -6, 6.0, pickLeaf, false, 0.85, 1.2, 41);
      vb.fillSphere(-3, trunkH + 15, 2, 5.5, pickLeaf, false, 0.78, 1.1, 53);
    }
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildTerraceModel(obs) {
    // 假像素（MC 皮膚原理）＋ 精雕石造階梯高台／山丘台地／神殿遺址祭壇（零白茫茫、頂點數暴降！）
    const isRuin = obs.style === "RUIN_DAIS";
    const w = obs.w, d = obs.d, h = obs.h;
    const key = `terrace_mc_${isRuin ? "R" : "S"}_${Math.round(w)}_${Math.round(d)}_${Math.round(h * 10)}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const grp = new THREE.Group();
    const topMat = getStoneTexMat(isRuin, true, Math.max(1, Math.round(w / 4)), Math.max(1, Math.round(d / 4)));
    const wallX = getStoneTexMat(isRuin, false, Math.max(1, Math.round(d / 4)), Math.max(1, Math.round(h / 2)));
    const wallZ = getStoneTexMat(isRuin, false, Math.max(1, Math.round(w / 4)), Math.max(1, Math.round(h / 2)));
    const trimMat = getSolidMat(isRuin ? 0xB45309 : 0x334155, { r: 0.72, m: 0.22 });
    const plinthMat = getSolidMat(isRuin ? 0x6B5A42 : 0x3F4E63, { r: 0.88, m: 0.06 });
    const copingMat = getSolidMat(isRuin ? 0xD6C098 : 0x94A3B8, { r: 0.78, m: 0.08 });

    // 1. 主體石台（每面像素獨立重複，清晰石磚縫！）
    const mainGeo = new THREE.BoxGeometry(w, h, d);
    const mainMesh = new THREE.Mesh(mainGeo, [wallX, wallX, topMat, plinthMat, wallZ, wallZ]);
    mainMesh.position.y = h * 0.5;
    mainMesh.castShadow = true;
    mainMesh.receiveShadow = true;
    grp.add(mainMesh);

    // 2. 底部外擴石基座 + 頂部凸出石壓頂框（產生鮮明立體陰影線）
    addBoxPart(grp, w + 0.55, 0.45, d + 0.55, 0, 0.225, 0, plinthMat);
    addBoxPart(grp, w + 0.32, 0.24, d + 0.32, 0, h - 0.12, 0, copingMat);

    // 3. 沿四面外牆均勻排列 3D 石扶壁柱（Buttresses），告別呆板平面牆！
    const stepX = Math.max(6, w / Math.max(2, Math.round(w / 8)));
    for (let px = -w * 0.5 + 1.5; px <= w * 0.5 - 1.4; px += stepX) {
      addBoxPart(grp, 0.9, h, 0.55, px, h * 0.5, -d * 0.5 - 0.15, plinthMat);
      addBoxPart(grp, 0.9, h, 0.55, px, h * 0.5,  d * 0.5 + 0.15, plinthMat);
    }
    const stepZ = Math.max(6, d / Math.max(2, Math.round(d / 8)));
    for (let pz = -d * 0.5 + 1.5; pz <= d * 0.5 - 1.4; pz += stepZ) {
      addBoxPart(grp, 0.55, h, 0.9, -w * 0.5 - 0.15, h * 0.5, pz, plinthMat);
      addBoxPart(grp, 0.55, h, 0.9,  w * 0.5 + 0.15, h * 0.5, pz, plinthMat);
    }

    // 4. 頂部四角護角石墩（遺址台座配青銅火焰盆；高地石台配戰術石墩與導航燈柱）
    const fireMat1 = getSolidMat(0xF97316, { em: 1 });
    const fireMat2 = getSolidMat(0xFEF08A, { em: 1 });
    const lampMat = getSolidMat(0x38BDF8, { em: 1 });
    for (const [cx, cz] of [[-w * 0.5 + 0.8, -d * 0.5 + 0.8], [w * 0.5 - 0.8, -d * 0.5 + 0.8], [-w * 0.5 + 0.8, d * 0.5 - 0.8], [w * 0.5 - 0.8, d * 0.5 - 0.8]]) {
      addBoxPart(grp, 1.35, 0.85, 1.35, cx, h + 0.42, cz, trimMat);
      addBoxPart(grp, 1.05, 0.28, 1.05, cx, h + 0.95, cz, copingMat);
      if (isRuin) {
        addBoxPart(grp, 0.65, 0.45, 0.65, cx, h + 1.25, cz, fireMat1, false, false);
        addBoxPart(grp, 0.35, 0.35, 0.35, cx, h + 1.55, cz, fireMat2, false, false);
      } else {
        addBoxPart(grp, 0.42, 0.24, 0.42, cx, h + 1.18, cz, lampMat, false, false);
      }
    }

    grp.userData._sharedTemplate = true;
    propTemplateCache.set(key, grp);
    return grp.clone();
  }

  function buildRampModel(obs) {
    // 假像素（MC 皮膚原理）＋ 真 3D 階梯斜坡（平滑階梯踏板 + 兩側厚實石/鋼/木護牆與扶手 + 高架支撐柱）
    const w = obs.w, d = obs.d, hTop = obs.h, hBase = obs.base_elev || 0;
    const dir = obs.ramp_dir || "E";
    const st = obs.style || "STONE_RAMP";
    const key = `ramp_mc_${st}_${dir}_${Math.round(w * 10)}_${Math.round(d * 10)}_${Math.round(hBase * 10)}_${Math.round(hTop * 10)}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const grp = new THREE.Group();
    const isWood = st === "WOOD_RAMP";
    const isSteel = st === "STEEL_RAMP";
    const treadMat = isWood
      ? getBridgeDeckMat(false, 2, 1)
      : (isSteel ? getSolidMat(0x475569, { r: 0.55, m: 0.45 }) : getStoneTexMat(false, true, 2, 2));
    const sideMat = isWood
      ? getSolidMat(0x6B4423, { r: 0.85, m: 0.05 })
      : (isSteel ? getSolidMat(0x334155, { r: 0.50, m: 0.50 }) : getSolidMat(0x4E5D70, { r: 0.85, m: 0.06 }));
    const railMat = isSteel
      ? getSolidMat(0xF59E0B, { r: 0.45, m: 0.45 })
      : (isWood ? getSolidMat(0x4A2E14, { r: 0.85, m: 0.05 }) : getSolidMat(0x334155, { r: 0.75, m: 0.12 }));

    const alongX = (dir === "E" || dir === "W");
    const span = alongX ? w : d;
    const width = alongX ? d : w;
    const steps = Math.max(7, Math.min(18, Math.round(span / 0.65)));
    const stepLen = span / steps;

    for (let i = 0; i < steps; i++) {
      const t = (i + 0.5) / steps;
      const tDir = (dir === "E" || dir === "S") ? t : (1 - t);
      const yTop = hBase + (hTop - hBase) * tDir;
      const yBot = (isWood || hBase > 0.4) ? Math.max(0, yTop - 0.55) : 0;
      const sh = Math.max(0.25, yTop - yBot);
      const posAlong = -span * 0.5 + (i + 0.5) * stepLen;
      if (alongX) {
        addBoxPart(grp, stepLen + 0.06, sh, width - 0.5, posAlong, yBot + sh * 0.5, 0, treadMat);
        // 兩側階梯護牆與立柱
        for (const sgn of [-1, 1]) {
          addBoxPart(grp, stepLen + 0.06, sh + 0.65, 0.34, posAlong, yBot + (sh + 0.65) * 0.5, sgn * (width * 0.5 - 0.17), sideMat);
          addBoxPart(grp, stepLen + 0.08, 0.14, 0.42, posAlong, yTop + 0.70, sgn * (width * 0.5 - 0.17), railMat);
        }
      } else {
        addBoxPart(grp, width - 0.5, sh, stepLen + 0.06, 0, yBot + sh * 0.5, posAlong, treadMat);
        for (const sgn of [-1, 1]) {
          addBoxPart(grp, 0.34, sh + 0.65, stepLen + 0.06, sgn * (width * 0.5 - 0.17), yBot + (sh + 0.65) * 0.5, posAlong, sideMat);
          addBoxPart(grp, 0.42, 0.14, stepLen + 0.08, sgn * (width * 0.5 - 0.17), yTop + 0.70, posAlong, railMat);
        }
      }
    }
    // 懸空／木棧斜坡底部支撐柱
    if (isWood || hBase > 0.4) {
      for (const [px, pz] of [[-w * 0.42, -d * 0.42], [w * 0.42, -d * 0.42], [-w * 0.42, d * 0.42], [w * 0.42, d * 0.42]]) {
        const py = (hBase + hTop) * 0.5;
        addBoxPart(grp, 0.42, py, 0.42, px, py * 0.5, pz, sideMat);
      }
    }

    grp.userData._sharedTemplate = true;
    propTemplateCache.set(key, grp);
    return grp.clone();
  }

  function buildBridgeModel(obs) {
    // 假像素（MC 皮膚原理）＋ 現代鋼構玻璃空中天橋／濕地木棧橋（下方空心可穿行 + 鋼構拱肋 + 半透明玻璃頂棚 + 橋墩）
    const w = obs.w, d = obs.d, yBot = obs.base_elev || 1.8, yTop = obs.h;
    const isSky = obs.style === "SKYBRIDGE";
    const key = `bridge_mc_${isSky ? "SKY" : "WOOD"}_${Math.round(w)}_${Math.round(d)}_${Math.round(yBot * 10)}_${Math.round(yTop * 10)}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const grp = new THREE.Group();
    const alongX = w >= d;
    const span = alongX ? w : d;
    const width = alongX ? d : w;
    const deckThick = Math.max(0.45, yTop - yBot);

    const deckMat = getBridgeDeckMat(isSky, alongX ? Math.max(1, Math.round(span / 4)) : 1, alongX ? 1 : Math.max(1, Math.round(span / 4)));
    const steelMat = getSolidMat(isSky ? 0x1E293B : 0x5C3A1E, { r: isSky ? 0.42 : 0.85, m: isSky ? 0.58 : 0.05 });
    const trimMat = getSolidMat(isSky ? 0x475569 : 0x7A5028, { r: 0.60, m: isSky ? 0.40 : 0.05 });
    const glassMat = getSolidMat(0x38BDF8, { r: 0.15, m: 0.25, op: 0.32 });
    const neonMat = getSolidMat(0x22D3EE, { em: 1 });

    // 1. 橋面板（帶像素走道貼圖）+ 底部工字鋼大梁
    const deckGeo = new THREE.BoxGeometry(w, deckThick, d);
    const deckMesh = new THREE.Mesh(deckGeo, [steelMat, steelMat, deckMat, steelMat, steelMat, steelMat]);
    deckMesh.position.y = yBot + deckThick * 0.5;
    deckMesh.castShadow = true;
    deckMesh.receiveShadow = true;
    grp.add(deckMesh);

    // 2. 兩側鋼構護欄／玻璃帷幕＋霓虹燈條（或木橋立柱＋燈籠）
    const railH = isSky ? 1.15 : 0.95;
    for (const sgn of [-1, 1]) {
      const off = sgn * (width * 0.5 - 0.16);
      if (alongX) {
        addBoxPart(grp, span, 0.22, 0.24, 0, yTop + railH, off, steelMat);
        if (isSky) {
          addBoxPart(grp, span, railH - 0.15, 0.10, 0, yTop + railH * 0.5, off, glassMat, false, false);
          addBoxPart(grp, span, 0.10, 0.28, 0, yTop + 0.12, off, neonMat, false, false);
        } else {
          addBoxPart(grp, span, 0.14, 0.16, 0, yTop + railH * 0.5, off, trimMat);
        }
      } else {
        addBoxPart(grp, 0.24, 0.22, span, off, yTop + railH, 0, steelMat);
        if (isSky) {
          addBoxPart(grp, 0.10, railH - 0.15, span, off, yTop + railH * 0.5, 0, glassMat, false, false);
          addBoxPart(grp, 0.28, 0.10, span, off, yTop + 0.12, 0, neonMat, false, false);
        } else {
          addBoxPart(grp, 0.16, 0.14, span, off, yTop + railH * 0.5, 0, trimMat);
        }
      }
    }

    // 3. 每 4.5m 一組鋼構拱門桁架 + 半透明玻璃遮雨頂棚（SKYBRIDGE 專屬建築地標！）
    const ribCount = Math.max(3, Math.floor(span / 4.5));
    for (let i = 0; i <= ribCount; i++) {
      const p = -span * 0.5 + 1.2 + (i / ribCount) * (span - 2.4);
      if (isSky) {
        const archH = 2.6;
        if (alongX) {
          addBoxPart(grp, 0.28, archH, 0.28, p, yTop + archH * 0.5, -width * 0.5 + 0.16, steelMat);
          addBoxPart(grp, 0.28, archH, 0.28, p, yTop + archH * 0.5,  width * 0.5 - 0.16, steelMat);
          addBoxPart(grp, 0.30, 0.24, width, p, yTop + archH, 0, steelMat);
        } else {
          addBoxPart(grp, 0.28, archH, 0.28, -width * 0.5 + 0.16, yTop + archH * 0.5, p, steelMat);
          addBoxPart(grp, 0.28, archH, 0.28,  width * 0.5 - 0.16, yTop + archH * 0.5, p, steelMat);
          addBoxPart(grp, width, 0.24, 0.30, 0, yTop + archH, p, steelMat);
        }
      } else {
        // 木橋欄杆立柱
        if (alongX) {
          addBoxPart(grp, 0.24, railH + 0.2, 0.24, p, yTop + railH * 0.5, -width * 0.5 + 0.16, steelMat);
          addBoxPart(grp, 0.24, railH + 0.2, 0.24, p, yTop + railH * 0.5,  width * 0.5 - 0.16, steelMat);
        } else {
          addBoxPart(grp, 0.24, railH + 0.2, 0.24, -width * 0.5 + 0.16, yTop + railH * 0.5, p, steelMat);
          addBoxPart(grp, 0.24, railH + 0.2, 0.24,  width * 0.5 - 0.16, yTop + railH * 0.5, p, steelMat);
        }
      }
    }
    if (isSky) {
      // 半透明玻璃遮雨棚頂
      addBoxPart(grp, alongX ? span - 2.0 : width - 0.4, 0.10, alongX ? width - 0.4 : span - 2.0, 0, yTop + 2.66, 0, glassMat, false, false);
    }

    // 4. 兩端強化橋墩（不擋中央路面！）
    const pierInset = Math.min(2.2, span * 0.12);
    const pierPositions = alongX
      ? [[-span * 0.5 + pierInset, -width * 0.36], [-span * 0.5 + pierInset, width * 0.36], [span * 0.5 - pierInset, -width * 0.36], [span * 0.5 - pierInset, width * 0.36]]
      : [[-width * 0.36, -span * 0.5 + pierInset], [width * 0.36, -span * 0.5 + pierInset], [-width * 0.36, span * 0.5 - pierInset], [width * 0.36, span * 0.5 - pierInset]];
    for (const [px, pz] of pierPositions) {
      addBoxPart(grp, 0.65, yBot, 0.65, px, yBot * 0.5, pz, trimMat);
      addBoxPart(grp, 0.95, 0.35, 0.95, px, 0.175, pz, steelMat);
    }

    grp.userData._sharedTemplate = true;
    propTemplateCache.set(key, grp);
    return grp.clone();
  }

  function buildPillarModel(obs) {
    // 假像素（MC 皮膚原理）＋ 雕花神殿石柱（階梯基座 + 像素石紋柱身 + 發光金符文環 + 雕花柱頭 + 聖火盆）
    const w = obs.w, h = obs.h;
    const key = `pillar_mc_${Math.round(w * 10)}_${Math.round(h * 10)}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const grp = new THREE.Group();
    const r = Math.max(0.75, w * 0.36);
    const stoneMat = getStoneTexMat(true, false, 2, Math.max(1, Math.round(h / 2)));
    const baseMat = getSolidMat(0x7C6B50, { r: 0.85, m: 0.08 });
    const goldMat = getSolidMat(0xD97706, { r: 0.40, m: 0.65 });
    const runeMat = getSolidMat(0xFACC15, { em: 1 });

    addBoxPart(grp, r * 2.5, 0.55, r * 2.5, 0, 0.275, 0, baseMat);
    addBoxPart(grp, r * 2.1, 0.40, r * 2.1, 0, 0.75, 0, goldMat);
    const shaftGeo = new THREE.CylinderGeometry(r * 0.86, r * 0.96, h - 1.7, 10);
    addPart(grp, shaftGeo, stoneMat, 0, 0.95 + (h - 1.7) * 0.5, 0);
    const ringGeo = new THREE.CylinderGeometry(r * 0.96, r * 0.96, 0.38, 10);
    addPart(grp, ringGeo, runeMat, 0, h * 0.52, 0, 1, 1, 1, false, false);
    addBoxPart(grp, r * 2.2, 0.45, r * 2.2, 0, h - 0.52, 0, goldMat);
    addBoxPart(grp, r * 2.5, 0.35, r * 2.5, 0, h - 0.17, 0, baseMat);
    // 頂部青銅火盆與聖火
    const bowlGeo = new THREE.CylinderGeometry(r * 0.85, r * 0.50, 0.45, 8);
    addPart(grp, bowlGeo, goldMat, 0, h + 0.22, 0);
    addBoxPart(grp, r * 0.75, 0.55, r * 0.75, 0, h + 0.62, 0, getSolidMat(0xF97316, { em: 1 }), false, false);
    addBoxPart(grp, r * 0.40, 0.42, r * 0.40, 0, h + 0.95, 0, getSolidMat(0xFEF08A, { em: 1 }), false, false);

    grp.userData._sharedTemplate = true;
    propTemplateCache.set(key, grp);
    return grp.clone();
  }

  function buildBoulderModel(obs) {
    // 天然苔蘚巨岩（有機削面 + 頂部平坦苔蘚可站立）
    const u = 0.20;
    const vw = Math.max(8, Math.round(obs.w / u));
    const vd = Math.max(8, Math.round(obs.d / u));
    const vh = Math.max(6, Math.round(obs.h / u));
    const key = `boulder_${vw}_${vd}_${vh}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
    const vb = new VoxelMeshBuilder(u, 0.03);
    const rx = vw * 0.5, rz = vd * 0.5;
    for (let x = -Math.floor(rx); x <= Math.floor(rx); x++) {
      for (let z = -Math.floor(rz); z <= Math.floor(rz); z++) {
        const dNorm = Math.hypot(x / rx, z / rz);
        if (dNorm > 1.02) continue;
        const maxY = Math.min(vh, Math.round(vh * (1.12 - dNorm * 0.35 + voxHash(x, 0, z, 19) * 0.12)));
        for (let y = 0; y < maxY; y++) {
          if (y === maxY - 1 && maxY >= vh - 1) vb.put(x, y, z, 0x5E9B3B);
          else if (y === maxY - 1 || dNorm > 0.72) vb.put(x, y, z, voxHash(x, y, z, 29) > 0.45 ? 0x828E96 : 0x64707A);
        }
      }
    }
    const mesh = vb.buildMesh({ castShadow: true, receiveShadow: true });
    propTemplateCache.set(key, mesh);
    return mesh.clone();
  }

  function buildCrateOrRockModel(obs, zone = "SCRAPYARD") {
    // 假像素（MC 皮膚原理）＋ 精雕立體貨櫃／戰術木箱／鐵箱（100 倍精細且頂點數僅 1/40！）
    const isWall = obs.kind === "WALL";
    const isIronCrate = !isWall && zone === "SCRAPYARD";
    const w = obs.w, d = obs.d, h = obs.h;
    const key = `obs_mc_${obs.kind}_${isIronCrate ? "IRON" : "DEF"}_${Math.round(w * 10)}_${Math.round(d * 10)}_${Math.round(h * 10)}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    const grp = new THREE.Group();
    if (isWall) {
      // 真實波浪鐵皮標準貨櫃 + 四角防撞鋼柱 + 頂部框架 + 門鎖桿
      const isOrange = w > d;
      const sideX = getContainerMat(isOrange, Math.max(1, Math.round(d / 3)), 1);
      const sideZ = getContainerMat(isOrange, Math.max(1, Math.round(w / 3)), 1);
      const topM = getContainerMat(isOrange, Math.max(1, Math.round(w / 3)), Math.max(1, Math.round(d / 3)));
      const steelMat = getSolidMat(0x334155, { r: 0.45, m: 0.55 });
      const geo = new THREE.BoxGeometry(w, h, d);
      const mesh = new THREE.Mesh(geo, [sideX, sideX, topM, steelMat, sideZ, sideZ]);
      mesh.position.y = h * 0.5;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      grp.add(mesh);
      // 8 個防撞角件 + 4 條垂直鋼柱
      for (const [cx, cz] of [[-w * 0.5, -d * 0.5], [w * 0.5, -d * 0.5], [-w * 0.5, d * 0.5], [w * 0.5, d * 0.5]]) {
        addBoxPart(grp, 0.36, h + 0.08, 0.36, cx, h * 0.5, cz, steelMat);
      }
      addBoxPart(grp, w + 0.06, 0.20, d + 0.06, 0, h - 0.10, 0, steelMat);
      addBoxPart(grp, w + 0.06, 0.20, d + 0.06, 0, 0.10, 0, steelMat);
    } else {
      // 假像素戰術木箱／鉚釘鐵箱 + 立體凸出角鐵與包邊框
      const mat = getCrateMat(isIronCrate);
      const frameMat = getSolidMat(isIronCrate ? 0x1E293B : 0x5C3A1E, { r: 0.72, m: isIronCrate ? 0.45 : 0.08 });
      const ironMat = getSolidMat(0x334155, { r: 0.45, m: 0.55 });
      const geo = new THREE.BoxGeometry(w, h, d);
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.y = h * 0.5;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      grp.add(mesh);
      // 凸出四角立柱與頂底包邊
      for (const [cx, cz] of [[-w * 0.5, -d * 0.5], [w * 0.5, -d * 0.5], [-w * 0.5, d * 0.5], [w * 0.5, d * 0.5]]) {
        addBoxPart(grp, 0.22, h + 0.06, 0.22, cx, h * 0.5, cz, ironMat);
      }
      addBoxPart(grp, w + 0.06, 0.14, d + 0.06, 0, h - 0.07, 0, frameMat);
      addBoxPart(grp, w + 0.06, 0.14, d + 0.06, 0, 0.07, 0, frameMat);
    }

    grp.userData._sharedTemplate = true;
    propTemplateCache.set(key, grp);
    return grp.clone();
  }

  function buildDeviceModel(kind, triggered) {
    const key = `dev3_${kind}_${triggered ? 1 : 0}`;
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();

    // 依真實人體比例（1.8m 角色）設定各裝置體素尺度：
    // CAR: 0.08m → 長 4.2m × 寬 2.1m × 高 1.75m（真實房車）
    // HYDRANT: 0.036m → 高 0.94m（真實街頭消防栓）
    // WIRE: 0.06m → 電線桿高 3.0m
    const u = kind === "CAR" ? 0.08 : (kind === "HYDRANT" ? 0.036 : 0.06);
    const vb = new VoxelMeshBuilder(u, 0.02);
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

  // 註冊 5 種全新互動裝置模型（完全模組化，透過 DEVICE_BUILDERS 派發）
  registerDeviceModel("JUMP_PAD", (triggered, cooling) => {
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    const glow = cooling ? 0x475569 : "!#22D3EE";
    const core = cooling ? 0x64748B : "!#E0F2FE";
    vb.fillCyl(0, 0, 3, 0, 16, 0x334155);
    vb.fillCyl(0, 3, 5, 0, 13, 0x64748B);
    vb.fillCyl(0, 5, 6, 0, 11, glow);
    vb.fillCyl(0, 6, 7, 0, 6, core);
    for (const [ax, az] of [[-13, 0], [13, 0], [0, -13], [0, 13]]) {
      vb.fillBox(ax - 2, 0, az - 2, ax + 2, 7, az + 2, 0xF59E0B);
    }
    return vb.buildMesh({ castShadow: false, receiveShadow: true, outline: true });
  });

  registerDeviceModel("FUEL_BARREL", (triggered) => {
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    const body = triggered ? 0x334155 : 0xDC2626;
    vb.fillCyl(0, 0, 24, 0, 7.5, body);
    vb.fillCyl(0, 1, 3, 0, 8.2, 0x1E293B);
    vb.fillCyl(0, 10, 14, 0, 8.0, triggered ? 0x475569 : 0xFACC15);
    vb.fillCyl(0, 21, 23, 0, 8.2, 0x1E293B);
    vb.fillCyl(0, 24, 27, 0, 2.2, 0xCBD5E1);
    if (!triggered) vb.fillBox(-2, 11, 7, 2, 13, 8, "!#EF4444");
    return vb.buildMesh({ castShadow: true, receiveShadow: true, outline: true });
  });

  registerDeviceModel("CRYO_TANK", (triggered) => {
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    vb.fillBox(-9, 0, -9, 9, 3, 9, 0x475569);
    vb.fillCyl(0, 3, 25, 0, 6.8, triggered ? 0x475569 : "!#67E8F9");
    vb.fillCyl(0, 3, 6, 0, 7.8, 0xCBD5E1);
    vb.fillCyl(0, 23, 27, 0, 7.8, 0xCBD5E1);
    for (const [px, pz] of [[-7, -7], [7, -7], [-7, 7], [7, 7]]) {
      vb.fillBox(px - 1, 3, pz - 1, px + 1, 26, pz + 1, 0x94A3B8);
    }
    vb.fillCyl(0, 27, 30, 0, 3.0, triggered ? 0x64748B : "!#E0F2FE");
    return vb.buildMesh({ castShadow: true, receiveShadow: true, outline: true });
  });

  registerDeviceModel("HEAL_BEACON", (triggered, cooling) => {
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    const glow = cooling ? 0x475569 : "!#4ADE80";
    vb.fillCyl(0, 0, 3, 0, 14, 0xE2E8F0);
    vb.fillCyl(0, 3, 6, 0, 10, 0x94A3B8);
    vb.fillCyl(0, 6, 8, 0, 8, glow);
    // 懸浮翡翠十字/菱形核心
    for (let y = 12; y <= 28; y++) {
      const r = y < 20 ? (y - 11) * 0.55 : (29 - y) * 0.55;
      vb.fillCyl(0, y, y, 0, r, cooling ? 0x64748B : (y > 23 ? "!#DCFCE7" : glow));
    }
    return vb.buildMesh({ castShadow: true, receiveShadow: true, outline: true });
  });

  registerDeviceModel("STEAM_VENT", (triggered, cooling) => {
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    vb.fillCyl(0, 0, 4, 0, 15, 0x475569);
    vb.fillCyl(0, 4, 6, 0, 13, 0xF59E0B);
    vb.fillCyl(0, 4, 6, 0, 10, 0x1E293B);
    vb.fillCyl(0, 5, 6, 0, 7, cooling ? 0x334155 : "!#FB923C");
    for (let g = -9; g <= 9; g += 4) {
      vb.fillBox(g, 6, -10, g + 1, 7, 10, 0x94A3B8);
    }
    return vb.buildMesh({ castShadow: false, receiveShadow: true, outline: true });
  });

  const _legacyBuildDeviceModel = buildDeviceModel;
  function buildDeviceModelModular(kind, triggered, cooling = false) {
    const custom = DEVICE_BUILDERS[kind];
    if (custom) {
      const key = `dev_reg_${kind}_${triggered ? 1 : 0}_${cooling ? 1 : 0}`;
      if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
      const mesh = custom(triggered, cooling);
      propTemplateCache.set(key, mesh);
      return mesh.clone();
    }
    return _legacyBuildDeviceModel(kind, triggered);
  }

  // 註冊所有內建障礙物模型（徹底消除 engine.js 的 if/else if）
  registerObstacleModel("BUILDING", (obs, idx) => buildBuildingModel(obs.w, obs.d, obs.h, idx, obs.style || "", obs.rot || 0));
  registerObstacleModel("TREE", (obs, idx) => buildTreeModel(obs.h, idx, obs.style || ""));
  registerObstacleModel("TERRACE", (obs) => buildTerraceModel(obs));
  registerObstacleModel("RAMP", (obs) => buildRampModel(obs));
  registerObstacleModel("BRIDGE", (obs) => buildBridgeModel(obs));
  registerObstacleModel("PILLAR", (obs) => buildPillarModel(obs));
  registerObstacleModel("BOULDER", (obs) => buildBoulderModel(obs));
  registerObstacleModel("WALL", (obs, idx, zone) => buildCrateOrRockModel(obs, zone));
  registerObstacleModel("CRATE", (obs, idx, zone) => buildCrateOrRockModel(obs, zone));

  function buildObstacleModel(obs, idx, zone = "SCRAPYARD") {
    const builder = OBSTACLE_BUILDERS[obs.kind];
    const m = builder ? builder(obs, idx, zone) : buildCrateOrRockModel(obs, zone);
    // BUILDING 主體須嚴格對齊世界軸向碰撞 AABB (obs.w × obs.d)，門面方向已於內部依 obs.rot 配置
    if (obs.rot && obs.kind !== "BUILDING") m.rotation.y = (obs.rot * Math.PI) / 180;
    return m;
  }

  function buildVendingMachineModel() {
    const key = "vending3_0044";
    if (propTemplateCache.has(key)) return propTemplateCache.get(key).clone();
    const vb = new VoxelMeshBuilder(0.044, 0.015); // 真實 2.24m 高 × 1.1m 寬販賣機比例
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


  Object.assign(Art, {
    propTemplateCache,
    OBSTACLE_BUILDERS,
    DEVICE_BUILDERS,
    registerObstacleModel,
    registerDeviceModel,
    buildObstacleModel,
    buildBuildingModel,
    buildTreeModel,
    buildCrateOrRockModel,
    buildDeviceModel: buildDeviceModelModular,
    buildVendingMachineModel,
    buildAirdropModel,
    buildLootDropModel,
  });
})(window);

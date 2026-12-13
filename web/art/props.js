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


  Object.assign(Art, {
    propTemplateCache,
    buildBuildingModel,
    buildTreeModel,
    buildCrateOrRockModel,
    buildDeviceModel,
    buildVendingMachineModel,
    buildAirdropModel,
    buildLootDropModel,
  });
})(window);

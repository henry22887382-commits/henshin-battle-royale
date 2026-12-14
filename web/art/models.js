// ============================================================================
// web/art/models.js — 微體素角色、武器、裝甲、怪物與投射物工廠
// ============================================================================
(function (global) {
  "use strict";
  const Art = global.__Art;
  const {
    voxHash, hexToRgb, parseHex,
    sharedMatteMat, sharedEmissiveMat, sharedOutlineMat,
    VoxelMeshBuilder, elementColors,
    PROTECTED_GEOS, PROTECTED_MATS,
  } = Art;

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

  // 0.05m 真實 Armor 武器微體素精雕（100% 對齊 engine/pools.py 全部 28 種真實 ID + 自訂註冊標準）
  // 0.05m 武器微體素精雕統一註冊表（內建與外部擴充共用同一張 WEAPON_BUILDERS，零 if/else 鏈）
  const CUSTOM_MONSTERS = Object.create(null);

  const WEAPON_BUILDERS = Object.assign(Object.create(null), {
    finisher_sword(vb) {
      vb.fillBox(-1, -5, -1, 1, 2, 1, 0x334155);
      vb.fillBox(-2, -6, -2, 2, -5, 2, 0xFACC15);
      vb.fillBox(-6, 2, -2, 6, 4, 2, 0xFACC15);
      vb.fillBox(-7, 3, -1, -6, 5, 1, "!#FEF08A");
      vb.fillBox(6, 3, -1, 7, 5, 1, "!#FEF08A");
      vb.fillBox(-3, 5, -1, 3, 24, 1, 0xCBD5E1);
      vb.fillBox(-1, 5, -1, 1, 27, 1, "!#38BDF8");
      vb.fillBox(-2, 25, 0, 2, 28, 0, 0xE2E8F0);
      vb.fillBox(-1, 29, 0, 1, 31, 0, "!#FFFFFF");
    },
    reaper_scythe(vb) {
      vb.fillBox(-1, -8, -1, 1, 30, 1, 0x1E293B);
      vb.fillBox(-2, 25, -2, 2, 29, 2, 0x64748B);
      for (let i = 0; i <= 18; i++) {
        const yOff = Math.round(29 - (i * i) / 36);
        const thick = i < 12 ? 3 : (i < 16 ? 2 : 1);
        vb.fillBox(2 + i, yOff - thick, -1, 2 + i, yOff, 1, 0xCBD5E1);
        vb.put(2 + i, yOff - thick - 1, 0, "!#F43F5E");
        if (i > 4 && i < 15 && i % 3 === 0) vb.put(2 + i, yOff + 1, 0, 0x94A3B8);
      }
    },
    stretch_spear(vb) {
      vb.fillBox(-1, -10, -1, 1, 28, 1, 0x92400E);
      for (let y = 0; y <= 24; y += 6) vb.fillBox(-2, y, -2, 2, y + 1, 2, 0xFACC15);
      vb.fillBox(-3, 27, -1, 3, 31, 1, 0xE2E8F0);
      vb.fillBox(-2, 32, -1, 2, 36, 1, "!#67E8F9");
      vb.fillBox(-1, 37, 0, 1, 40, 0, "!#FFFFFF");
    },
    bounce_staff(vb) {
      vb.fillBox(-1, -10, -1, 1, 28, 1, 0x22C55E);
      for (let y = 0; y <= 24; y += 6) vb.fillBox(-2, y, -2, 2, y + 1, 2, 0xFACC15);
      vb.fillBox(-3, 27, -3, 3, 31, 3, "!#4ADE80");
      vb.fillBox(-3, -12, -3, 3, -9, 3, "!#4ADE80");
    },
    breaker_hammer(vb) {
      vb.fillBox(-1, -6, -1, 1, 22, 1, 0x78350F);
      vb.fillBox(-8, 17, -4, 8, 27, 4, 0x475569);
      vb.fillBox(-7, 16, -5, 7, 28, 5, 0x64748B);
      vb.fillBox(-9, 18, -3, -8, 26, 3, "!#F97316");
      vb.fillBox(8, 18, -3, 9, 26, 3, "!#F97316");
      vb.fillBox(-2, 28, -2, 2, 30, 2, 0xFACC15);
    },
    pew_bow(vb) {
      for (let y = -15; y <= 15; y++) {
        const z = Math.round(7 - (y * y) / 28);
        vb.fillBox(-1, y, z, 1, y, z + 1, Math.abs(y) > 10 ? 0xFACC15 : 0xB45309);
      }
      vb.fillBox(0, -14, -1, 0, 14, -1, "!#38BDF8");
      vb.fillBox(0, 0, -1, 0, 0, 12, "!#FEF08A");
      vb.fillBox(-1, 0, 10, 1, 0, 13, "!#FFFFFF");
    },
    triple_cannon(vb) {
      vb.fillBox(-5, -2, -3, 5, 10, 5, 0x334155);
      for (const [cx, cz] of [[-3, 0], [3, 0], [0, 3]]) {
        vb.fillCyl(cx, 8, 24, cz, 2.0, 0x475569);
        vb.fillCyl(cx, 22, 25, cz, 1.4, "!#F97316");
      }
      vb.fillBox(-6, 14, -3, 6, 16, 6, 0xFACC15);
    },
    flamethrower(vb) {
      vb.fillBox(-3, -2, -2, 3, 18, 3, 0x334155);
      vb.fillCyl(-4, 2, 12, 0, 2.2, 0xEA580C);
      vb.fillCyl(4, 2, 12, 0, 2.2, 0xEA580C);
      vb.fillCyl(0, 18, 25, 0, 2.0, 0x64748B);
      vb.fillBox(-1, 25, -1, 1, 27, 1, "!#FEF08A");
    },
    clumsy_musket(vb) {
      vb.fillBox(-2, -6, -4, 2, 4, 1, 0x92400E);
      vb.fillBox(-2, 4, -2, 2, 18, 2, 0x475569);
      vb.fillBox(-4, 17, -4, 4, 21, 4, 0x64748B);
      vb.fillBox(-2, 19, -2, 2, 21, 2, 0x0F172A);
    },
    agile_whip(vb) {
      vb.fillBox(-1, -4, -1, 1, 4, 1, 0x475569);
      for (let i = 0; i < 22; i++) {
        const x = Math.round(Math.sin(i * 0.45) * 4.5);
        vb.fillBox(x, 4 + i, 0, x + 1, 5 + i, 1, i % 3 === 0 ? "!#4ADE80" : 0x16A34A);
      }
    },
    stun_baton(vb) {
      vb.fillBox(-1, -4, -1, 1, 16, 1, 0x1E293B);
      vb.fillBox(-2, 14, -2, 2, 18, 2, 0xFACC15);
      vb.fillBox(-3, 18, 0, -2, 24, 1, "!#FEF08A");
      vb.fillBox(2, 18, 0, 3, 24, 1, "!#FEF08A");
    },
    poison_dagger(vb) {
      vb.fillBox(-1, -3, -1, 1, 2, 1, 0x1E293B);
      vb.fillBox(-3, 2, -1, 3, 3, 1, 0x64748B);
      vb.fillBox(-2, 4, 0, 1, 14, 0, 0xCBD5E1);
      vb.fillBox(1, 5, 0, 2, 16, 0, "!#4ADE80");
    },
    hypnosis_flute(vb) {
      vb.fillBox(-1, -6, -1, 1, 20, 1, 0xFACC15);
      for (let y = 0; y <= 14; y += 4) vb.put(0, y, -2, "!#C084FC");
      vb.fillBox(-2, 19, -2, 2, 22, 2, "!#E879F9");
    },
    impact_shield(vb) {
      vb.fillBox(-8, -4, -2, 8, 16, 1, 0x2563EB);
      vb.fillBox(-6, -6, -2, 6, 18, 1, 0x1D4ED8);
      vb.fillBox(-9, -2, -1, 9, 14, 0, 0xFACC15);
      vb.fillBox(-3, 3, -3, 3, 9, -2, "!#38BDF8");
    },
    immortal_rock_shield(vb) {
      vb.fillBox(-8, -4, -2, 8, 16, 1, 0x78716C);
      vb.fillBox(-6, -6, -2, 6, 18, 1, 0x57534E);
      vb.fillBox(-9, -2, -1, 9, 14, 0, 0xFACC15);
      vb.fillBox(-3, 3, -3, 3, 9, -2, "!#F59E0B");
    },
    mole_claws(vb) {
      vb.fillBox(-4, -2, -4, 4, 7, 4, 0x78350F);
      vb.fillBox(-4, 7, -2, -3, 15, 2, 0xCBD5E1);
      vb.fillBox(-1, 7, -2, 1, 17, 2, 0xE2E8F0);
      vb.fillBox(3, 7, -2, 4, 15, 2, 0xCBD5E1);
    },
    creation_gauntlet(vb) {
      vb.fillBox(-4, -2, -4, 4, 7, 4, 0xF59E0B);
      vb.fillBox(-4, 7, -2, -3, 15, 2, "!#FEF08A");
      vb.fillBox(-1, 7, -2, 1, 17, 2, "!#FFFFFF");
      vb.fillBox(3, 7, -2, 4, 15, 2, "!#FEF08A");
    },
    _default(vb) {
      vb.fillBox(-3, -1, -3, 3, 5, 3, 0x334155);
      vb.fillBox(-3, 4, -3, 3, 6, 3, "!#38BDF8");
    },
  });

  function buildWeaponMesh(weaponId, matteMat) {
    const vb = new VoxelMeshBuilder(0.05, 0.015);
    const builder = WEAPON_BUILDERS[weaponId || ""] || WEAPON_BUILDERS._default;
    const customMesh = builder(vb, matteMat, VoxelMeshBuilder);
    return customMesh || vb.buildMesh({ castShadow: true, receiveShadow: false, outline: true, matteMat });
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

  // 註冊狀態共享資源至 PROTECTED 集合（disposeRig 絕對不誤刪）
  [contactShadowGeo, footRingGeo, frozenBlockGeo, statusStarGeo, sleepZGeo, statusAuraGeo]
    .forEach((g) => PROTECTED_GEOS.add(g));
  [contactShadowMat, frozenBlockMat, statusStarMat, sleepZMat, wetAuraMat, poisonAuraMat]
    .forEach((m) => PROTECTED_MATS.add(m));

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

  // 100% 對齊 engine/pools.py 的 24 種真實 Power 專屬配色與剪影特徵表（支援外部單點擴充）
  const POWER_VISUAL_SPECS = {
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

  function getPowerVisualSpec(pid, fallbackPal) {
    return POWER_VISUAL_SPECS[pid] || { main: fallbackPal.main, sub: fallbackPal.sub, accent: fallbackPal.accent, visor: fallbackPal.glow, crest: "v_crest", back: "none" };
  }

  const WEAPON_ID_SET = new Set([
    "finisher_sword", "reaper_scythe", "stretch_spear", "bounce_staff", "agile_whip",
    "stun_baton", "mole_claws", "poison_dagger", "impact_shield", "immortal_rock_shield",
    "breaker_hammer", "creation_gauntlet", "hypnosis_flute", "pew_bow", "clumsy_musket",
    "flamethrower", "triple_cannon", "shotgun_arm", "laser_gun", "energy_gun",
  ]);
  const DUAL_WEAPON_IDS = new Set(["mole_claws", "creation_gauntlet"]);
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

  // ---- 角色背部與頭冠造型統一註冊表（內建與外部擴充共用，零 if/else 鏈）----
  const BACK_BUILDERS = Object.assign(Object.create(null), {
    turtle_shell(vb) {
      vb.fillSphere(0, 6, 6, 6.2, (x) => (Math.abs(x) % 3 === 0 ? 0x14532D : 0x16A34A), false, 1.15);
      vb.fillBox(-6, 1, 4, 6, 2, 7, 0xD4AE78);
    },
    clock_wheel(vb) {
      for (let a = 0; a < 16; a++) {
        const th = (a / 16) * Math.PI * 2;
        vb.put(Math.round(Math.cos(th) * 9), 9 + Math.round(Math.sin(th) * 9), 6, "!#FACC15");
      }
      vb.fillBox(0, 9, 6, 0, 16, 6, "!#FFFFFF");
      vb.fillBox(0, 9, 6, 5, 9, 6, "!#FEF08A");
    },
    exhaust(vb) {
      vb.fillBox(-5, 3, 4, 5, 10, 7, 0x334155);
      vb.fillCyl(-4, 8, 16, 6, 1.4, 0xCBD5E1);
      vb.fillCyl(4, 8, 16, 6, 1.4, 0xCBD5E1);
      vb.put(-4, 17, 6, "!#F97316"); vb.put(4, 17, 6, "!#F97316");
    },
    armor_pack(vb) {
      vb.fillBox(-6, 2, 4, 6, 12, 8, 0x334155);
      vb.fillBox(-6, 12, 2, -4, 16, 8, 0x64748B);
      vb.fillBox(4, 12, 2, 6, 16, 8, 0x64748B);
      vb.put(-5, 14, 1, "!#F97316"); vb.put(5, 14, 1, "!#F97316");
    },
    coil_pack(vb) {
      vb.fillBox(-5, 4, 4, 5, 10, 6, 0x1E293B);
      vb.fillCyl(-5, 8, 17, 6, 1.2, 0x94A3B8);
      vb.fillCyl(5, 8, 17, 6, 1.2, 0x94A3B8);
      vb.fillSphere(-5, 18, 6, 2.0, "!#FACC15");
      vb.fillSphere(5, 18, 6, 2.0, "!#FACC15");
    },
    psy_ring(vb) {
      for (let a = 0; a < 12; a++) {
        const th = (a / 12) * Math.PI * 2;
        vb.put(Math.round(Math.cos(th) * 8), 8 + Math.round(Math.sin(th) * 8), 6, "!#E879F9");
      }
    },
    royal_cape(vb, { armors, isSpecial, suitSub, accent }) {
      const cCol = armors.includes("reflect_cloak") ? 0x38BDF8 : (isSpecial ? 0xDC2626 : suitSub);
      vb.fillBox(-6, -3, 5, 6, 10, 5, cCol);
      vb.fillBox(-7, -5, 6, 7, 4, 6, cCol);
      vb.fillBox(-6, -5, 6, 6, -4, 6, accent);
    },
    tail(vb, { suitSub }) {
      for (let i = 0; i < 9; i++) {
        vb.fillBox(-1, 1 + Math.floor(i / 2), 4 + i, 1, 2 + Math.floor(i / 2), 5 + i, suitSub);
      }
    },
    rabbit_tail(vb) { vb.fillSphere(0, 2, 6, 2.8, 0xF8FAFC); },
    fin_pack(vb, { accent, visor }) {
      vb.fillBox(-1, 3, 5, 1, 12, 9, accent);
      vb.fillBox(-1, 5, 9, 1, 10, 11, visor);
    },
  });
  BACK_BUILDERS.thruster = BACK_BUILDERS.exhaust;
  BACK_BUILDERS.cape = BACK_BUILDERS.royal_cape;
  BACK_BUILDERS.tail_spikes = BACK_BUILDERS.tail;

  const CREST_BUILDERS = Object.assign(Object.create(null), {
    rabbit_ears(vb) {
      vb.fillBox(-4, 13, -1, -2, 23, 1, 0xF8FAFC);
      vb.fillBox(2, 13, -1, 4, 23, 1, 0xF8FAFC);
      vb.fillBox(-3, 14, -2, -3, 21, -1, 0xFDA4AF);
      vb.fillBox(3, 14, -2, 3, 21, -1, 0xFDA4AF);
      vb.fillBox(-4, 23, -2, -2, 25, 0, 0xF8FAFC);
    },
    wolf_ears(vb, { suitSub, accent }) {
      vb.fillBox(-6, 12, -2, -3, 17, 2, suitSub);
      vb.fillBox(-5, 17, -1, -4, 19, 1, suitSub);
      vb.fillBox(3, 12, -2, 6, 17, 2, suitSub);
      vb.fillBox(4, 17, -1, 5, 19, 1, suitSub);
      vb.fillBox(-5, 13, -2, -4, 16, -2, accent);
      vb.fillBox(4, 13, -2, 5, 16, -2, accent);
    },
    lion_mane(vb, { accent }) {
      for (let a = 0; a < 12; a++) {
        const th = (a / 12) * Math.PI * 2;
        const mx = Math.round(Math.cos(th) * 8);
        const my = 6 + Math.round(Math.sin(th) * 8);
        vb.fillBox(mx - 1, my - 1, -2, mx + 1, my + 1, 3, accent);
      }
    },
    fire_bird(vb, { accent, cr }) {
      vb.fillBox(-2, 2, -8, 2, 4, -7, 0xFACC15);
      vb.put(0, 1, -9, 0xF59E0B);
      vb.fillBox(-1, 13, -4, 1, 18, 4, cr === "fire_bird" ? "!#F97316" : accent);
      vb.fillBox(-1, 15, 4, 1, 19, 7, cr === "fire_bird" ? "!#FEF08A" : 0xF8FAFC);
    },
    dragon_horns(vb, { accent, cr }) {
      const hCol = cr === "qilin_horns" ? "!#FACC15" : accent;
      for (let i = 0; i < 8; i++) {
        vb.fillBox(-4 - Math.floor(i / 2), 12 + i, -2 + Math.floor(i / 2), -3 - Math.floor(i / 2), 13 + i, -1 + Math.floor(i / 2), hCol);
        vb.fillBox(3 + Math.floor(i / 2), 12 + i, -2 + Math.floor(i / 2), 4 + Math.floor(i / 2), 13 + i, -1 + Math.floor(i / 2), hCol);
      }
    },
    cobra_hood(vb, { suitSub, accent }) {
      vb.fillBox(-9, 3, 1, 9, 13, 3, suitSub);
      vb.fillBox(-8, 5, 0, -6, 11, 1, accent);
      vb.fillBox(6, 5, 0, 8, 11, 1, accent);
    },
    third_eye(vb, { visor }) {
      vb.fillBox(-1, 9, -7, 1, 11, -7, "!#E879F9");
      for (let a = 0; a < 12; a++) {
        const th = (a / 12) * Math.PI * 2;
        vb.put(Math.round(Math.cos(th) * 6), 16, Math.round(Math.sin(th) * 6), visor);
      }
    },
    mech_antenna(vb, { accent }) {
      vb.fillBox(-1, 13, -3, 1, 16, 4, accent);
      vb.fillBox(-7, 8, 0, -7, 18, 0, 0xCBD5E1);
      vb.put(-7, 19, 0, "!#FACC15");
    },
    tank_turret(vb, { suitSub }) {
      vb.fillBox(-7, 9, -6, 7, 14, 6, suitSub);
      vb.fillBox(-4, 14, -4, 4, 16, 4, 0x334155);
      vb.fillBox(-1, 14, -10, 1, 15, -4, 0x94A3B8);
      vb.put(0, 15, -10, "!#F97316");
    },
    crown(vb) {
      vb.fillBox(-5, 13, -5, 5, 15, 5, "!#FACC15");
      for (let a = 0; a < 14; a++) {
        const th = (a / 14) * Math.PI * 2;
        vb.put(Math.round(Math.cos(th) * 7), 18, Math.round(Math.sin(th) * 7), "!#FEF08A");
      }
    },
    _default(vb) {
      vb.fillBox(-1, 10, -7, 1, 12, -7, "!#FACC15");
      vb.fillBox(-5, 12, -7, -2, 14, -7, "!#FACC15");
      vb.fillBox(2, 12, -7, 5, 14, -7, "!#FACC15");
      vb.fillBox(-7, 14, -7, -5, 16, -7, "!#FACC15");
      vb.fillBox(5, 14, -7, 7, 16, -7, "!#FACC15");
    },
  });
  CREST_BUILDERS.cat_ears = CREST_BUILDERS.wolf_ears;
  CREST_BUILDERS.eagle_beak = CREST_BUILDERS.fire_bird;
  CREST_BUILDERS.water_horns = CREST_BUILDERS.dragon_horns;
  CREST_BUILDERS.qilin_horns = CREST_BUILDERS.dragon_horns;
  CREST_BUILDERS.psy_halo = CREST_BUILDERS.third_eye;
  CREST_BUILDERS.lightning_fin = CREST_BUILDERS.mech_antenna;
  CREST_BUILDERS.heavy_helm = CREST_BUILDERS.tank_turret;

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

      // 依 Power 查表打造專屬背部結構（零 if/else 鏈）
      const back = armors.includes("reflect_cloak") ? "royal_cape" : pSpec.back;
      const backFn = BACK_BUILDERS[back];
      if (backFn) backFn(torsoVb, { armors, isSpecial, suitSub, accent, visor });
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

      // 24 種真實 Power 專屬頭飾查表精雕（零 if/else 鏈）
      const cr = isSpecial ? "crown" : pSpec.crest;
      const crestFn = CREST_BUILDERS[cr] || CREST_BUILDERS._default;
      crestFn(headVb, { suitSub, accent, visor, cr });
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
    // 武器附魔視覺光環（4 顆環繞武器的體素能量塊，enchant_charges > 0 時自動亮起並依附魔元素變色）
    const enchantAura = new THREE.Group();
    const enchantMat = new THREE.MeshBasicMaterial({ color: 0xFACC15 });
    const enchantGeo = new THREE.BoxGeometry(0.11, 0.11, 0.11);
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * Math.PI * 2;
      const b = new THREE.Mesh(enchantGeo, enchantMat);
      b.position.set(Math.cos(a) * 0.28, 0.25 + (i % 2) * 0.36, Math.sin(a) * 0.28);
      b.rotation.set(0.7, a, 0.7);
      enchantAura.add(b);
    }
    enchantAura.visible = false;
    weaponMesh.add(enchantAura);
    rightArmPivot.add(weaponMesh);
    if (DUAL_WEAPON_IDS.has(weaponId)) {
      const leftWeaponMesh = buildWeaponMesh(weaponId, matteMat);
      leftWeaponMesh.position.set(-0.10, -0.40, -0.14);
      leftWeaponMesh.rotation.set(Math.PI * 0.35, 0, 0.18);
      leftWeaponMesh.scale.x = -1;
      leftArmPivot.add(leftWeaponMesh);
    }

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
      enchantAura, enchantMat,
      prevX: fighter.x, prevY: fighter.y, prevHp: fighter.hp, prevEnergy: fighter.energy,
      prevZ: fighter.z_layer || 0, visualElev: fighter.elev || 0, jumpSquash: 0, wasAirborne: false,
      walkPhase: 0, hitFlash: 0, knockTiltX: 0, knockTiltZ: 0,
    };
    return root;
  }

  function buildMonsterRig(m) {
    // 若已透過統一標準註冊自訂怪物模型，優先使用
    if (m && m.kind && CUSTOM_MONSTERS[m.kind]) {
      return CUSTOM_MONSTERS[m.kind](m, { VoxelMeshBuilder, createCharacterMaterial });
    }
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
  // 6. 0.05m 精細體素投射物工廠（箭矢、火球團、重砲彈、月牙劍氣、梭形光彈）
  // ============================================================================
  const projTemplateCache = new Map();
  const PROJECTILE_BUILDERS = Object.assign(Object.create(null), {
    ARROW(vb, pal) {
      vb.fillBox(0, 0, -10, 0, 0, 8, 0xC8965A);
      vb.fillBox(-1, 0, 6, 1, 0, 10, "!#FFFFFF");
      vb.put(0, 0, 11, pal.core, true);
      vb.fillBox(0, -1, -9, 0, 1, -6, 0xF8FAFC);
      vb.fillBox(-1, 0, -9, 1, 0, -6, 0xF8FAFC);
      vb.fillBox(0, 0, -24, 0, 0, -10, pal.core, true);
    },
    WAVE(vb, pal, elem) {
      const waveMain = elem === "NONE" ? 0xC084FC : pal.main;
      const waveCore = elem === "NONE" ? "!#E9D5FF" : pal.core;
      for (let i = -8; i <= 8; i++) {
        const arc1 = Math.round(5 - (i * i) / 16);
        vb.fillBox(i, -1, arc1, i, 1, arc1 + 1, waveMain, true);
        if (Math.abs(i) <= 5) {
          const arc2 = Math.round(1 - (i * i) / 12);
          vb.put(i, 0, arc2, waveCore, true);
        }
      }
    },
    KI_BLAST(vb, pal, elem) {
      const mainC = elem === "NONE" ? 0x38BDF8 : pal.main;
      const darkC = elem === "NONE" ? 0x0284C7 : pal.dark;
      vb.fillSphere(0, 0, 0, 11.5, (x, y, z, frac) => (frac < 0.45 ? "!#FFFFFF" : (frac < 0.78 ? mainC : darkC)), true, 1.0, 1.4, 3);
      for (let i = 0; i < 12; i++) {
        const a = (i / 12) * Math.PI * 2;
        vb.put(Math.round(Math.cos(a) * 13), Math.round(Math.sin(a) * 4), Math.round(Math.sin(a) * 13), pal.core, true);
      }
    },
    FLAME(vb, pal) {
      vb.fillSphere(0, 0, 0, 6.0, (x, y, z, frac) => (frac < 0.45 ? pal.core : (frac < 0.78 ? pal.main : pal.dark)), true, 1.0, 1.4, 3);
    },
    CANNON(vb, pal) {
      vb.fillSphere(0, 0, 0, 7.5, (x, y, z, frac) => (frac < 0.45 ? pal.core : (frac < 0.78 ? pal.main : pal.dark)), true, 1.0, 1.4, 3);
    },
    _default(vb, pal) {
      vb.fillBox(-2, -2, -5, 2, 2, 5, pal.main, true);
      vb.fillBox(-1, -1, -7, 1, 1, 7, pal.core, true);
      vb.fillBox(0, 0, -13, 0, 0, -6, pal.main, true);
    },
  });

  function getProjectileMesh(style, elem) {
    const key = `proj_${style}_${elem}`;
    if (projTemplateCache.has(key)) return projTemplateCache.get(key).clone();
    const pal = elementColors(elem);
    const vb = new VoxelMeshBuilder(0.05, 0.02);
    const builder = PROJECTILE_BUILDERS[style] || PROJECTILE_BUILDERS._default;
    builder(vb, pal, elem);
    const mesh = vb.buildMesh({ castShadow: false, receiveShadow: false, outline: false });
    projTemplateCache.set(key, mesh);
    return mesh.clone();
  }


  // ---- 角色／能力形態／武器／怪物單點註冊標準 API ----
  function registerPowerStyle(id, spec) {
    if (id && spec) POWER_VISUAL_SPECS[id] = spec;
  }
  function registerWeaponModel(id, builderFn, opts = {}) {
    if (!id || typeof builderFn !== "function") return;
    WEAPON_BUILDERS[id] = builderFn;
    if (opts.isWeapon !== false) WEAPON_ID_SET.add(id);
  }
  function registerMonsterModel(id, builderFn) {
    if (id && typeof builderFn === "function") CUSTOM_MONSTERS[id] = builderFn;
  }
  function registerFighterPalette(palette) {
    if (palette && palette.main !== undefined) FIGHTER_PALETTES.push(palette);
  }
  function registerBackModel(id, builderFn) {
    if (id && typeof builderFn === "function") BACK_BUILDERS[id] = builderFn;
  }
  function registerCrestModel(id, builderFn) {
    if (id && typeof builderFn === "function") CREST_BUILDERS[id] = builderFn;
  }

  Object.assign(Art, {
    FIGHTER_PALETTES,
    POWER_VISUAL_SPECS,
    createCharacterMaterial,
    buildWeaponMesh,
    disposeRig,
    getPowerVisualSpec,
    WEAPON_ID_SET,
    PASSIVE_ARMOR_ACCENTS,
    buildFighterRig,
    buildMonsterRig,
    getProjectileMesh,
    registerPowerStyle,
    registerWeaponModel,
    registerMonsterModel,
    registerFighterPalette,
    registerBackModel,
    registerCrestModel,
  });
})(window);

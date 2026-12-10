# 《變身大亂鬥》開發與驗證狀態快照（Dev Snapshot）

> 本文件供壓縮對話或新開工作階段快速接續專案使用。

## 1. 專案文件清單
- 專案首頁：[README.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/README.md)
- 官方 AI Bot 規則書：[ai-bot-guide.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/ai-bot-guide.md)
- 設計問答全紀錄：[qa-log.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/qa-log.md)
- 方案總綱：[game-skeleton.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/game-skeleton.md)
- 系統規格草案：[system-spec.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/system-spec.md)
- 5×5 地圖設計：[map-5x5-design.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/map-5x5-design.md)
- 美術與視覺規範：[art-style-spec.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/art-style-spec.md)
- 三大池規格：[pool-power.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/pool-power.md)、[pool-armor.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/pool-armor.md)、[pool-finisher.md](file:///d:/Henry/Documents/%E8%AE%8A%E8%BA%AB%E5%A4%A7%E4%BA%82%E9%AC%A5/docs/pool-finisher.md)

## 2. 程式模組與最新優化
- **完整三大池**：`engine/pools.py` 已完整實作 **24 Power / 28 Armor / 16 Finisher**。
- **核心物理與規則強化**：`engine/simulation.py` 新增分段安全位移（杜絕突進／閃避／擊退穿牆）、撞牆暈眩、可破壞掩體、`DEFEND` 格擋、碎冰加傷、聖潔盔甲淨化、重新變身回滿必殺槽與 `visible_obstacles` / `visible_terrains` AI 觀測。
- **Bot 與跑分**：`bots/sample_bots.py` 加入主動避障與全技能呼叫；新增外部參賽範本 `bots/template_bot.py`。
- **2.5D 觀察窗**：`web/index.html` 支援動態掩體生成／破壞、冰／毒霧地形切換、格擋／隱身視覺回饋與完整人類按鍵。

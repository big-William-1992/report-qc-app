# DESIGN.md — 星衍放射质控系统 UI

来源：`web/static/css/style.css`（现有实现为权威）。本份文档固化现有设计语言，供后续 UI 改动遵循。

## 模式（Mode）

**Operate**（操作型）。医院放射科医师在桌面端完成报告质控任务。可扫性、一致性、状态可读性优先于表达力。品牌体现在精确细节，而非装饰。

## 视觉世界（四要素）

### 1. 字体（Type）

```css
font-family: -apple-system, "system-ui", "SF Pro Display",
             "PingFang SC", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif;
```

- 基准字号 `14px`，正文行高默认
- 字重阶梯：400 / 600 / 700 / 800
- 中文为主（PingFang SC 在 mac，Microsoft YaHei 在 Windows 医院终端）
- **待改进**：数字类（评分、统计、表格）应启用 `font-variant-numeric: tabular-nums`，当前 0 处

### 2. 调色板（Palette）

| 角色 | Token | 值 | 说明 |
|---|---|---|---|
| 主色 | `--primary` | `#2d6cdf` | 医用蓝，按钮、链接、焦点环 |
| 主色浅底 | `--primary-light` | `#e7effd` | 选中态背景 |
| 通过 | `--success` | `#1fa971` | 绿 |
| 通过浅底 | `--success-light` | `#eafaf2` | 绿徽章底 |
| 警告 | `--warning` | `#e8941a` | 橙 |
| 警告浅底 | `--warning-light` | `#fdf3e3` | |
| 危险 | `--danger` | `#e5484d` | 红 |
| 危险浅底 | `--danger-light` | `#fbecec` | |
| 中性信息 | `--info` | `#64748b` | 石板灰 |
| 正文 | `--text-primary` | `#2d3436` | |
| 次文本 | `--text-secondary` | `#505a5e` | 2026-12-28 由 `#636e72` 加深（玻璃卡上 4.42→6.02:1） |
| 弱文本 | `--text-muted` | `#556167` | v4.5.0 由 `#b2bec3` 加深；2026-12-28 再加深（玻璃卡上 5.42:1） |
| 状态文字（绿） | `--success-text` | `#0f7040` | 2026-12-28 由 `#14804f` 加深（玻璃卡上 4.51 压线 → 5.59:1；白底 6.15） |
| 状态文字（橙） | `--warning-text` | `#9a5a06` | 同上（白底 5.47 / 玻璃 4.79:1） |
| 状态文字（红） | `--danger-text` | `#c4302f` | 同上（白底 5.51 / 玻璃 4.83:1） |
| 边框 | `--border-color` | `#dce3ee` | |
| 卡片底 | `--card-bg` | `#ffffff` | |
| 页面底 | `--body-bg` / `--body-bg-2` | `#f4f6fb` → `#e9eef7` | 2026-12-31 白底磨玻璃：页面底改为上浅下略深的冷灰蓝渐变，白玻璃卡才有层次 |
| 侧栏底 | `--sidebar-bg` | `rgba(255,255,255,0.68)` | 2026-12-31 由 `#1a1d2e` 深蓝黑改为**浅色磨玻璃侧栏**（暗色主题覆回 `rgba(20,25,38,0.86)`） |
| 胶囊底 | `--capsule-bg` | `rgba(255,255,255,0.66)` | 2026-12-31 由 `#1f2937` 近黑改为**白底磨玻璃药丸**（暗色主题 `#0d1117`） |
| 渐变起 | `--panel-grad-from` | `#ecfdf5` | 质控发现面板渐变起点（淡青绿） |
| 渐变止 | `--panel-grad-to` | `#f0f9ff` | 渐变终点（淡青蓝） |
| 渐变边 | `--panel-border` | `#d1fae5` | |
| 玻璃底 | `--glass-bg` | `rgba(255,255,255,0.58)` | 2026-12-31 白底磨玻璃：卡片半透明白（暗色 `rgba(22,27,38,0.62)`） |
| 玻璃底·强 | `--glass-bg-strong` | `rgba(255,255,255,0.86)` | 顶栏/登录卡/模态框等需要更强不透明度的玻璃（暗色 0.84） |
| 玻璃边 | `--glass-border` / `--glass-border-soft` | 白 0.85 / 石板 0.60 | 磨玻璃高光描边 |
| 柔光色斑 | `--aura-1/2/3/4` | 靛蓝 .20 / 粉 .14 / 蜜桃 .14 / 天蓝 .10 | `body::before` 铺的四团 radial-gradient（2026-12-31 由蓝/绿/橙改为参考稿的靛/粉/蜜桃/天蓝），给玻璃透出氛围色 |

> **磨玻璃层（2026-12-27）**：`.card` / `.score-item` / `.qc-gradient-panel` / `.topbar` 统一走 `backdrop-filter: blur(18px) saturate(1.4)` + 半透明底 + 高光描边。层次来自 `body::before` 的固定色斑（`z-index:-1; pointer-events:none`），玻璃卡片背后才有「东西」可透。**注意**：`backdrop-filter` 与 `background-attachment:fixed` 是真实的重绘成本，已在实机验证 ~49fps、DOM 变更全量回流 3.5ms，无回归；若未来在低端机出现卡顿，优先降 `--glass-blur` 而非拆玻璃。

**语义不变原则**：修对比度时，状态色（绿=通过/橙=警告/红=严重/蓝=主）语义不动，只把文字端加深到过 WCAG AA 4.5:1。

### 3. 密度（Density）

- 卡片圆角 `12px`（`--radius-md`），小圆角 `8px`（`--radius-sm`）
- 卡片阴影 `shadow-sm`，hover 升 `shadow-md`
- 卡片内边距 `16px 20px`
- 间距节奏：8px 基准网格

### 4. 标志性动作（Signature move）

本套界面的身份由四件东西共同承担（2026-12-26 Revanto 结构 + 2026-12-27 磨玻璃 + **2026-12-31 白底磨玻璃**）：

1. **白底磨玻璃侧栏**（`.sidebar`，`--sidebar-bg: rgba(255,255,255,0.68)` + `backdrop-filter: blur(18px) saturate(1.4)`
   + `--sidebar-active: #2d6cdf` 高亮）。2026-12-31 按用户要求由深蓝黑 `#1a1d2e` 改为浅色玻璃——
   整页以白/浅灰为底，侧栏只是比内容区略实一点的磨砂白玻璃；暗色主题下由 `[data-theme="dark"]`
   的 token 覆回深色，两套主题共用同一组变量。
2. **白底胶囊工具条**（`.tool-capsule`，`--capsule-bg: rgba(255,255,255,0.66)`，`999px` 圆角 + 高光描边 + 大投影）。
   质控页的主操作组（运行质控 / 清空 / 粘贴全文 / 采纳修正 / 入库 / 导出 / 框选 / 一键识别 / 加入队列）
   收在这枚药丸里，悬浮在浅色页面上。主操作「运行质控」是胶囊内**唯一**的实色主色按钮（蓝底白字）。
   ⚠️ 与参考风格的差异是有意的：参考稿是纯图标竖轨，本系统**每个按钮都带中文标签**——
   放射科医生要扫读，图标不足以承载中文操作语义。
3. **大标题 + 指标卡横排 + 渐变主面板**：页面大标题在内容区 `.hero-head`（顶栏标题让位，
   用 `body.on-qc-page` 类切换，**不要用 `body:has()`**——挂在 body 上会让每次 DOM 变更
   触发全文档样式重算，实测直接卡死渲染）；四维评分是横排指标卡（大号 `tabular-nums` 数字
   + `/ 100` 小字）；质控发现承载在青绿渐变面板 `.qc-gradient-panel` 里。
4. **磨玻璃外壳 + 点击抖动**（2026-12-27 / 2026-12-31）：所有卡片/指标卡/渐变面板/顶栏/
   侧栏/胶囊/登录卡/模态框都是 `backdrop-filter` 磨砂玻璃，透出 `body::before` 的靛蓝/粉/
   蜜桃/天蓝柔光色斑；可交互控件（按钮/导航格/胶囊按钮/标签/筛选/卡片操作）在 `pointerdown`
   时横向抖一下（`uiJitter`，±1.5px / 240ms），给出「实体按键被按下」的触感。抖动由
   `motion.js` 单一委托监听统一驱动，**不要**在 `onclick` 里逐处手写；遵循
   `prefers-reduced-motion`（用户关动画时不抖）。

## 图标系统（v4.5.0 已落地）

- **唯一源**：`web/static/icons/sprite.html`（63 个 symbol）
- 规格：24×24 视图、1.75 描边、`currentColor` 跟随明暗主题
- **内联到 index.html**：`<use href="#i-x">` 只能引用同文档 symbol，故必须内联。
  内联块由 `tools/sync_icons.py` 从 sprite.html **生成**，勿手改：
  ```bash
  python3 tools/sync_icons.py          # 改完 sprite.html 后同步
  python3 tools/sync_icons.py --check  # 校验（CI 与 check_all.sh 都跑）
  ```
- 前端用法：`ico('name')`（`innerHTML` 拼接）或 `<svg class="ico"><use href="#i-name"/></svg>`
- 守卫：`tests/test_ui_icon_consistency.py` 9 条（残留符号/未定义引用/内联同步/
  描边统一/死图标/明暗对比度）

## 无障碍基线（已达成，勿动）

- ✅ `:focus-visible` 焦点环：`2px solid var(--primary)` + `offset:2px`
- ✅ 明暗双主题（`[data-theme="dark"]`）
- ✅ 语义化 HTML（`nav`/`button`/`aria-label`/`title`）
- ✅ 对比度：明暗双主题均达 WCAG AA 4.5:1（v4.5.0 修复 8 类违规）
- ✅ 数字等宽 `tabular-nums`、占位符对比度、定制滚动条

## 技术约束

- 纯静态 Web：FastAPI 托管 `web/static/`
- JS 保持经典脚本（无 import/export），合并为 `app.bundle.js`（`tools/rebuild_bundle.py`）
- 改 JS 必须重新打包；改 HTML/CSS 必须 bump `?v=YYYYMMDD` 缓存版本
- 打包产物 CI 唯一认 `tools/rebuild_bundle.py`

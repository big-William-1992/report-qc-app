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
| 次文本 | `--text-secondary` | `#636e72` | |
| 弱文本 | `--text-muted` | `#b2bec3` | ⚠️ **对比度不足，需改 `#5f6b71`（1.90→4.80:1）** |
| 边框 | `--border-color` | `#dce3ee` | |
| 卡片底 | `--card-bg` | `#ffffff` | |
| 页面底 | `--body-bg` | `#ecf0f6` | |

**语义不变原则**：修对比度时，状态色（绿=通过/橙=警告/红=严重/蓝=主）语义不动，只把文字端加深到过 WCAG AA 4.5:1。

### 3. 密度（Density）

- 卡片圆角 `12px`（`--radius-md`），小圆角 `8px`（`--radius-sm`）
- 卡片阴影 `shadow-sm`，hover 升 `shadow-md`
- 卡片内边距 `16px 20px`
- 间距节奏：8px 基准网格

### 4. 标志性动作（Signature move）

**彩色左侧导航栏**（`--sidebar-bg: #1a1d2e` 深蓝黑 + `--sidebar-active: #2d6cdf` 高亮）是这套界面的身份。它区别于「灰屏 + 一个强调色」的通用 SaaS 默认——这是一块真正被赋予了颜色的 shell 而非装饰。

## 图标系统（规划中）

**当前问题**：137 处 emoji 当图标，跨机器渲染不一致，Windows 医院终端缺字/变丑。

**目标**：一套自绘 SVG 图标（统一 `1.75` 描边、`currentColor` 跟随主题），内联 sprite + `<use>` 引用。图标库约 20–24 个，覆盖导航/操作/状态/语义标记四类。

## 无障碍基线（已达成，勿动）

- ✅ `:focus-visible` 焦点环：`2px solid var(--primary)` + `offset:2px`
- ✅ 明暗双主题（`[data-theme="dark"]`）
- ✅ 语义化 HTML（`nav`/`button`/`aria-label`/`title`）
- ⚠️ 待修：8 类对比度违规（见调色板表）
- ⚠️ 待补：数字等宽、定制滚动条、textarea 占位符对比度

## 技术约束

- 纯静态 Web：FastAPI 托管 `web/static/`
- JS 保持经典脚本（无 import/export），合并为 `app.bundle.js`（`tools/rebuild_bundle.py`）
- 改 JS 必须重新打包；改 HTML/CSS 必须 bump `?v=YYYYMMDD` 缓存版本
- 打包产物 CI 唯一认 `tools/rebuild_bundle.py`

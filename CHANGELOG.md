# 星衍放射质控软件 · 变更日志

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。
版本号遵循语义化版本（MAJOR.MINOR.PATCH）。

---

## v4.7.0 (2027-01-02)

> 快捷键设置独立页 + 添加用户界面 + 白底磨玻璃主题 + 默认密码 `12345` + 两处数据层修复（含数据库迁移 0004）
> + 标准规范类规则 R27–R34 与规则依据（basis）字段。

### 新增 (Added)
- **OCR 来源与置信度门槛 + 取消无条件自动入库（2027-01-02）**：
  - `src/ocr_provider.py` 新增 `ocr_image_detailed()`：返回文本 + `confidence`（avg/min/low_lines/total_lines/gate/confident；门槛 `QC_OCR_CONF_GATE` 默认 0.78，低置信行阈值 `QC_OCR_LOW_LINE` 0.70，低置信占比 >35% 亦判不达标）；`ocr_image()` 保持返回文本兼容。
  - `/api/v1/ocr`、`/api/v1/ocr/base64`、`/api/v1/screen/ocr` 均返回置信度（屏幕 OCR 含 per-region + overall）。前端 OCR 模态「识别填充」状态栏显示平均置信度/低置信行数，低置信 toast 提醒核对。
  - `POST /api/v1/samples` 新增 `source` / `ocr_confidence` 字段，`samples` 表新增两列（迁移 `0005_samples_source_columns` + `samplelib._upgrade_legacy_samples`）；样本详情显示「录入来源 · 置信度」。前端 `setReportSource()` 跟踪 `manual/paste/clipboard/ocr_screen/ocr_file/sample`（人工编辑后标 `*_edited`）。
  - **不再无条件自动入库**：`ocrOneClick` / `ocrPipeline` 仅在 `confidence.overall.confident === true` 时自动填充并入库；置信度偏低或无置信度时改为填充 + 运行质控 + 弹出窗口 + 提示人工核对后手动保存（静默模式也会弹回）。
- **多屏 / 窗口截屏 + 长图分块识别（2027-01-02）**：
  - 新增 `src/screen_capture.py`：`list_displays()`（macOS Quartz / Windows ctypes 枚举显示器）、`list_windows()`（可见顶层窗口）、`capture()`（macOS `screencapture -D`/`-l`，Windows `ImageGrab` bbox/窗口句柄；失败返回可读错误）。`server/ocr_runtime.grab_fullscreen(capture)` 支持指定显示器/窗口，默认仍主屏。
  - 新接口 `GET /api/v1/screen/sources`（显示器 + 窗口 + 当前选择）与 `PUT /api/v1/screen/capture-source`（保存到 OCR 配置并清空截图/区域缓存）；OCR 模态工具栏新增「截屏来源」下拉（屏幕 / 窗口），框选操作相对所选画面进行。
  - OCR 长图分块：高度 > 1100px（`QC_OCR_TILE_TRIGGER_H`）按 720px（`QC_OCR_TILE_H`）+ 64px 重叠（`QC_OCR_TILE_OVERLAP`）分条带以原生分辨率识别，再按 y/x 排序合并、按文本+中心距去重（`ocr_image_detailed(..., tile=...)`）。
  - 新增回归测试 `tests/test_ocr_confidence_source.py`（6 条：置信度门槛、重叠去重、分块识别、截屏来源接口、样本来源落库、前端门槛/下拉标记）；全量 **784 passed / 11 skipped**。
- **标准规范类质控规则 R27–R34**（2027-01-02 用户要求：按公开标准/文献形成规则集）：
  依据北京市地方标准 DB11/T 2505—2025《医学放射影像检查结果质量要求》、国家卫健委
  《放射影像专业医疗质量控制指标（2024 年版）》、RCR 2025 报告标准、Sci Rep 2026
  （中文放射报告 4 大类 13 条规则）新增 8 条 `low` 级规范提示：
  R27 程度用词不规范、R28 强化描述模糊、R29 建议空泛、R30 对比时间缺失、
  R31 结论排序不当、R32 可能性诊断过多、R33 肿瘤未分期、R34 所见段写诊断术语。
  实现 `src/engine/rules_standard.py::StandardRulesMixin`；总开关
  `rules_config.enable_standard_rules`（默认开），词表 `rules_config.standard_terms`
  （密度/信号分度、强化分度与模糊词、对比用语、空泛建议、所见段诊断术语），可在规则库增删。
- **每条质控发现带「依据（basis）」字段**（唯一来源 `src/engine/rule_sources.py::RULE_BASIS`）：
  `Finding.basis` 随 `/api/v1/qc/check`、`/api/v1/qc/rules` 返回；前端质控结果卡片与样本详情
  显示「依据：DB11/T 2505—2025 7.5.4(c)」；规则维护页新增「依据」列（并补齐清单里
  原先漏列的 R26-CRITICAL、R22-QUAL）；Word/PDF 质控报告单的发现表格新增「依据」列。
- **文档**：`docs/质控规则来源与证据.md` —— 规则集来源清单（官方规范/评分表/国际规范/论文/开源工具，
  带链接与实验数据）、R1–R34 规则总表（名称/严重度/判定要点/依据条款）、R27–R34 详解（正反例）、
  词表配置说明、尚未自动化的流程指标（签名/2h/危急值 10min/PI-RADS·BI-RADS 分类率等）与授权提示。
- **指南/规范类规则 R35–R47**（2027-01-02 第二批，用户「全部做了」）：在 `src/engine/rules_guide.py`
  （`GuideRulesMixin`）新增 13 条 `low` 级规则 —— R35 增强检查未见强化描述、R36 结论-所见尺寸不一致、
  R37 测量单位/小数位混用、R38 标点/括号格式、R39 术后改变未写部位、R40 缺临床资料（默认关）、
  R41 检查技术描述过简、R42 病灶单径测量（默认关）、R43 密度/信号缺参照（默认关）、
  R44 前列腺/乳腺阳性缺 RADS 分级、R45 RADS 分类与处置/随访不一致（BI-RADS 4/5 须活检、
  BI-RADS 3 须随访、BI-RADS 1/2 不得建议活检、PI-RADS 4/5 须穿刺/泌尿、LI-RADS 5 须写 HCC、
  Lung-RADS 3/4A/4B/4X 须对应随访）、R46 重复句/段落、R47 肺结节随访间隔与 Fleischner 2017 不符（默认关）。
  依据：Sci Rep 2026 规则 4/6/7/8/12、DB11/T 2505—2025 7.2/7.3/7.4.3.1/7.4.3.5/7.4.3.6、ESR 2011、
  ACR RADS 词典 + Lung-RADS v2022、Fleischner 2017、Vosshenrich 2021。单条开关
  `enable_r40_clinical_info` / `enable_r42_single_diameter` / `enable_r43_density_ref` /
  `enable_r47_fleischner`（默认 false，已写入 `assets/rules_config.json`，老配置自动补齐）。
- **快捷键设置独立页面**（2027-01-02 用户要求）：侧栏新增「快捷键设置」页，5 个功能
  （运行质控 / 存入样本库 / 粘贴全文并分栏 / 识别并质控（框选OCR） / 明暗主题切换）
  逐条「重绑」+「保存快捷键」（只提交 `shortcuts`，不碰其它设置）+「恢复默认」，
  页面底部列出固定按键（Esc / Enter）。原快捷键区埋在系统设置模态的滚动区底部，
  用户在系统设置里找不到入口；现改为独立页面，系统设置里的旧区只保留「打开快捷键设置」按钮。
- **添加用户界面**（2027-01-02 用户要求）：用户管理页新增「添加用户」按钮 →
  模态表单：工号（登录名）/ 姓名 / 角色（医生、管理员）/ 科室（可选）/ 初始密码
  （默认填 `12345`）；回车可提交，重复工号等后端错误就地显示并停留在弹窗，创建成功
  列表立即刷新。后端 `POST /api/v1/accounts` 新增 `role` / `dept_id` 字段。
- **后端**：`account_create` 改为用 `_emp_from_request` 识别管理员（Cookie + Bearer；
  此前只认 `Authorization` 头，SPA 走 httpOnly Cookie 时非本机部署添加用户会 401）。

### 变更 (Changed)
- **相似规则合并（2027-01-02，用户要求）**：48 → **43 条规则号**；检测逻辑不变，只统一对外 rule_id（依据/规则清单/LLM 白名单同步）：
  - `R28-ENHANCE-VAGUE` + `R35-ENHANCE-MISSING` → **`R28-ENHANCEMENT`**「强化描述不规范」（模糊强化词 + 增强检查缺强化描述）
  - `R4-UNIT` + `R22-UNIT` + `R37-MEASURE-MIXED` → **`R4-UNIT`**「计量单位问题」（非常规单位 + 尺寸单位疑似误写 + cm/mm 混用/小数位不统一；其中混用/小数位检查随 `enable_standard_rules` 开关，原 NER 单位检查不受影响）
  - `R38-PUNCT-FORMAT` + `R46-DUP-TEXT` → **`R38-FORMAT`**「文本格式/重复」（重复标点/括号不成对/重复句段）
  - `R42-SINGLE-DIAM` → **`R22-SIZE-MISSING`**「病灶尺寸不全（缺尺寸/单径）」（两个开关仍独立：`require_lesion_size`、`enable_r42_single_diameter`）
  - 旧规则号保留在 `ALLOWED_LLM_ERROR_TYPES`（历史 LLM 输出/标注兼容）。**未合并**（口径/严重度/开关不同）：R25/R30、R24/R29、R3/R44、R8/R19、R27/R43、R10/R40/R41。
- **相似规则合并第二轮（2027-01-02，用户追问后继续合并）**：**43 → 40 条规则号**（累计 48 → 40）。检测逻辑不变，只统一对外 rule_id：
  - `R22-QUAL`「定性-尺寸矛盾」→ **`R22-SIZE`**「尺寸-术语/定性矛盾」（同为 medium，同一方法 `_r22_lesion_size`；error_type 仍为「定性-尺寸矛盾」）。
  - `R27-DEGREE-WORD` + `R43-DENSITY-REF` → **`R27-DENSITY`**「密度/信号描述不规范」（DB11 7.4.3.1–7.4.3.2；原 R43 缺参照检查仍由其子开关 `enable_r43_density_ref` 默认关）。
  - `R44-RADS-MISSING` + `R45-RADS-ACTION` → **`R44-RADS`**「RADS 规范（分级/处置/随访）」（同为 low；error_type 区分「缺 PI-RADS/BI-RADS」「RADS 处置不一致」）。
  - 旧号同样保留在 `ALLOWED_LLM_ERROR_TYPES`；`tools/eval_corpus.py`、`tools/gen_reports.py`、测试与文档同步。**不再合并**（严重度/开关/口径不同）：R25/R30、R24/R29、R3/R44（R44 现为 low 文本兜底，R3 为 medium meta 检查）、R8/R19、R16/R47、R10/R40/R41。
  - 顺手修复实测发现的基础误报：`ner.py` 把 `BI-RADS 4a` 的「a」当单位 → R4-UNIT 误报（已跳过 RADS 分类后缀，新增回归测试）。
  - 全量 **773 passed / 11 skipped**，`check_all.sh` 全绿；桌面版重启后 `/api/v1/qc/rules` 40 条、旧号不在清单中。
  - **代码审核修复（2027-01-02）**：`POST /api/v1/accounts` 的本机 `X-Emp-Id` 兜底此前只判断 `client.host` 是否回环，经同机反向代理时所有请求都是 127.0.0.1 → 可免令牌伪造管理员工号创建管理员账号（已复现 200/ok）。改用 `security.local_trust_allowed(request)`（回环 + 无代理头 + `QC_LOCAL_TRUST≠0`）并校验工号存在；反代路径返回 401，本机直连仍可用。新增 2 条回归测试（`tests/test_local_trust_hardening.py`）；另外 `shell.js` 添加用户模态回车补 `keyCode===229` 防中文输入法误提交。全量 **775 passed / 11 skipped**。
  - **代码审核后续（2027-01-02）**：① `src/llm_engine.py` 旧 LLM 链路同步——提示词规则清单换成现行 40 条、新增 `CANONICAL_RULE_IDS`（40 现行号）+ `_LEGACY_COMPAT_RULE_IDS`（旧号/合并前号兼容），`ALLOWED_RULE_IDS` 改为二者并集（此前只到 R22-UNIT，`QC_ENGINE=api/local` 会丢弃 R24–R47 结果）；新增白名单覆盖测试。② `/api/v1/qc/rules` 的 `enabled`/`configurable` 改为按实时 `rules_config` 计算（R16/R19/R22-SIZE-MISSING/R40/R47 及标准类总开关），合并规则新增 `sub_switches`（R27-DENSITY→`enable_r43_density_ref`；R22-SIZE-MISSING→`require_lesion_size`+`enable_r42_single_diameter`）与 `extra_categories`（R4-UNIT 加规范性、R22-SIZE/R44-RADS 加准确性）；规则页显示多分类标签与子开关开/关。③ `_r47_fleischner` 随访间隔改为「本句优先、本句无则看结论段」，不再用全文首个「N 个月」导致多结节漏报（新增回归测试）。全量 **778 passed / 11 skipped**，bundle 同步 4728 行。
- **白底磨玻璃配色**（2026-12-31 按用户要求）：浅色主题由「深蓝黑侧栏 + 近黑胶囊」改为
  **白底磨玻璃**——侧栏 `rgba(255,255,255,0.68)`、胶囊工具条 `rgba(255,255,255,0.66)`、
  卡片/指标卡/登录卡/模态框/用户菜单全部走 `backdrop-filter: blur(18px) saturate(1.4)`；
  背景柔光由蓝/绿/橙改为靛蓝/粉/蜜桃/天蓝四团；主操作按钮改为实色医用蓝。
  暗色主题 token 覆回深色，未受影响。`DESIGN.md` 同步更新。
- **默认密码 `12345`**：`src/accounts.py::DEFAULT_PASSWORD`，创建首个账号 / 自助注册 /
  管理员重置 / 登录页改密均可直接使用 `12345`；其余密码仍要求 ≥8 位 + 字母数字 + 非弱密码。
  前端 `core.js::DEFAULT_PASSWORD` 与后端一致；登录闸门与改密页文案同步。**正式使用前请改掉**。
- **前端缓存版本**：`style.css` / `app.bundle.js` `?v=` 升至 `20270106`。

### 修复 (Fixed)
- **登录/建号/激活/改密/解锁输入框回车无效**：此前必须鼠标点确认。`auth.js` 末尾统一给
  `glEmpId/glPwd/ga*/gActCode/gp*/lockPwd` 绑定 Enter 键提交（IME 组词中不触发）。
- **自定义快捷键重绑不可用**：捕获按键时把按下的修饰键本身（`Ctrl` 等）当成主键录制，
  结果存成 `Ctrl+Control` 之类永不匹配的组合；现在捕获期间忽略纯修饰键 keydown，
  Esc 取消。另补齐 `粘贴全文并分栏` 的设置行（原缺失）、`恢复默认` 补回 `paste_split`、
  旧配置缺省快捷键时用 `_mergeShortcutDefaults` 与默认值合并。
- **管理员添加用户时被顶掉自己的会话**：`account_create` 此前对任何创建都
  `_set_auth_cookie(新用户 token)`，管理员在浏览器里添加一个医生后，自己的
  Cookie 立刻变成新用户（降级为 doctor，管理页全消失）。现仅在首个账号引导
  （`existing == 0`）时下发 Cookie；响应体里的 `token` 保留给脚本/测试使用。
- **`paste_split` 重绑保存后被丢弃**：`PUT /api/v1/settings` 只接受 `_DEFAULT_SETTINGS`
  白名单里的快捷键动作，但后端默认 `shortcuts` 少 `paste_split` → 设置页「粘贴全文并分栏」
  重绑后静默丢失。后端默认值已补齐五行（与 `core.js` 一致）。
- **后台热键未获 macOS 授权时静默失效**：未获「辅助功能 / 输入监控」授权时 pynput
  仍显示「已注册」却收不到任何按键。桌面壳新增 `globalHotkeyStatus` 桥（pynput 是否安装 +
  `AXIsProcessTrusted` 探测），设置页「快捷键」区在未生效时显示原因与授权路径，启动时
  toast 提示一次；启动日志也明确打印「已注册但当前不生效」。
- **导入 `desktop_app` 会杀掉正在运行的桌面版**（严重）：模块顶层
  `PORT = _resolve_port(PREFERRED_PORT)` 在 8500 被占时调用 `_free_preferred_port()`，
  把命令行含 `desktop_app` 的进程 SIGTERM 掉。于是任何 `import desktop_app`
  （pytest 收集 `tests/`、工具/检查脚本）都会让正在使用的软件无声退出（无报错栈、
  锁文件残留）——用户看到的「软件过一会儿自己关了」即由此产生。
  端口解析已推迟到 `main()` 且在 `_acquire_singleton()` 之后。
- **中文项目路径导致库落到百分号编码目录**（严重）：`server/db.py` 与 `src/samplelib.py`
  此前用 `urllib.parse.quote()` 拼 `sqlite:///`，但 SQLAlchemy 对 sqlite 路径**不解码** `%XX`
  → 项目目录 `AI放射质控软件` 被编码成 `AI%E6%94%BE…`，应用实际打开的是另一个字面目录里的
  `qc.db`（`assets/qc.db` 里 8 个真实账号从未被访问，用户登录 0559 一直失败）。
  现统一用 `server.db.sqlite_url_for_path()`（`URL.create`），空格/中文/`?`/`#` 原样落盘。
- **`users.disabled` 加列迁移是死代码**（严重）：2026-12-13 的 `_migrate_users_disabled`
  在迁移框架化时漏了登记、且内部 `conn.execute("字符串")` 在 SQLAlchemy 2.0 必抛异常被吞
  → 老库升级后 `users` 表无 `disabled` 列，账号查询直接 `OperationalError`。
  现登记为迁移 `0004_users_disabled_column` 并改用 `exec_driver_sql`；老库升级演练已覆盖。
- **LLM 错误类型白名单补齐 R26–R34**：`src/llm_qc.py::ALLOWED_LLM_ERROR_TYPES` 补登
  R26-CRITICAL 与 R27–R34 八个新规则号（否则 LLM 返回这些 error_type 会被当幻觉丢弃，
  且 `test_llm_error_type_whitelist` 失败）。`src/llm_fusion.py` 的规则→dict 转换补带
  `suggestion`/`explain`/`basis`，LLM 融合通道不再丢「依据」。
- 仓库根遗留的空 `qc.db`（0 字节，被忽略文件）已删除。

### 测试
- 新增：`tests/test_accounts.py::test_default_password_12345_accepted`、
  `tests/test_migrations.py::test_old_users_table_gets_disabled_column`、
  `tests/test_data_layer_unified.py::test_sqlite_url_for_path_keeps_chinese_and_space_literal`、
  `tests/test_frontend_html.py::test_gate_forms_submit_on_enter`、
  `tests/test_frontend_html.py::test_shortcut_settings_complete_and_capture_ignores_modifiers`、
  `tests/test_desktop_hotkeys.py`（修饰键转换 / 后台热键状态与授权提示）、
  `tests/test_clipboard_watch.py::test_paste_split_shortcut_in_backend_defaults`、
  `tests/test_desktop_import_safety.py`（import 不得杀运行中实例 / 端口解析在单例锁之后）、
  `tests/test_add_user_api.py`（Cookie 会话添加用户 / 角色科室落库 / 不顶掉管理员会话 / 非法角色拒绝）、
  `tests/test_frontend_html.py::test_shortcuts_dedicated_page`、
  `tests/test_frontend_html.py::test_add_user_ui`、
  `tests/test_standard_rules.py`（R27–R34 每条正例/反例、依据字段、`enable_standard_rules` 开关、
  `standard_terms` 词表覆盖、老配置合并、规则清单每条都有依据、导出 Word 带「依据」列）、
  `tests/test_guide_rules.py`（R35–R47 每条正例/反例、默认关闭开关与启用、RADS 分类-处置、
  Fleischner 默认关、规则清单/依据覆盖、老配置合并）。
- 全量 772 passed / 11 skipped；ruff / bundle 同步 / sprite 同步 / node --check 全绿。

---

## v4.6.0 (2026-12-27)

> 官网分发版：磨玻璃 UI 重构（Revanto 风格）+ 点击抖动微交互 + 对比度修复。**无数据库
> schema 变更**，可直接覆盖升级。前端全部为静态文件，随 exe 打包。

### 新增 (Added)
- **磨玻璃（Glassmorphism）视觉体系**：卡片/指标卡/渐变面板/顶栏统一磨砂玻璃质感
  （`backdrop-filter: blur(18px) saturate(1.4)` + 顶部高光 + 悬浮阴影），背景三团
  蓝/绿/橙光晕（`body::before`，不随滚动移动）；深浅双主题各有一套玻璃 token。
- **点击抖动微交互**：所有按钮/导航格/选项卡/筛选芯片点击时做 240ms 微位移抖动
  （`motion.js` 单一事件委托实现），`prefers-reduced-motion` 时自动关闭。
- **DESIGN.md**：记录玻璃 token 与「标志性动作」设计契约。

### 修复 (Fixed)
- **对比度告警（impeccable 检测器 6 类 + 2 条彩色光晕）**：磨玻璃底色让若干原合规文字
  跌破 WCAG AA——`--text-secondary`/`--text-muted` 加深、`nav-section-label` 提亮、
  成功/危险按钮与徽标改用深绿/深红实色、门字错误/严重级报告条目统一走 `--danger-text`/
  `--warning-text`、彩色发光统一去除。修复后 `impeccable detect` 对前端零告警。
- **Windows CI pytest 闸抖动（测试隔离）**：`server/main.py` import 即启动后台备份
  调度器（60 秒首触发），Windows 上整套测试跑 ~2 分钟会撞上它，调度器把当次绑定的
  测试库写成 `qc.db.<更早时间戳>` 备份 → `test_backup_run_and_restore_leave_audit_trail`
  按文件名取 `backup_files[0]` 恢复了别的库 → 401。现 conftest 强制
  `QC_BACKUP_ENABLED=0`（测试期不启调度器），该用例只恢复本次 `/backup/run`
  返回的那份备份，并新增守卫用例。
- **自动更新被 latest-desktop 抢走 Latest 导致 404**：macOS/Linux workflow 在 Windows
  之后发布 `latest-desktop`（只有 dmg/AppImage）且未标 `make_latest: false`，GitHub 的
  Latest 被它抢走 → `releases/latest` 返回没有 Windows 更新包的 release →
  `check_for_update` 拼出 `releases/download/latest-desktop/report-qc-portable.zip` 404。
  现 `latest-desktop` 发布标 `make_latest: false`；`check_for_update` 遇到资产清单
  不含本平台包的 release 自动跳过、回退 `tags/latest`。

---

## v4.5.2 (2026-12-22)

> meta 陈旧污染修复 + 版本化发布 + 装机实测清单。**无数据库 schema 变更**，
> 可直接覆盖升级。改了桌面端剪贴板回填（`qc.js`/`meta_extract.py`）、更新链路
> （`auto_updater.py`/`update_check.py`）与发布流水线（`build-windows.yml`）。

### 修复 (Fixed)
- **剪贴板回填时 meta 陈旧污染**（本版核心，最严重）：剪贴板链路只换描述/结论两框，
  **从不碰 meta 区**（性别/年龄/检查方式/部位/侧别/姓名）。后果双向：
  1. meta 空时 R1(性别)/R3(评分标准)/R6(部位)/R18(部位器官漏写)/R21(部位性别) 五条
     规则**静默退出** → 该报的没报（如乳腺漏写 BI-RADS 不报分级）。
  2. meta 留着上一位病人的值 → 干净报告被判 3 条 high 误报（实测「男 52 岁胸部 CT
     干净报告 + 上一位女病人 meta」→ R1-GENDER / R6-SITE / R21-GENDER-SITE）。
  现 `onClipboardCopy`/`_pasteAutoSplit`/`pasteAndSplit` 在填框后统一调
  `_fillMetaFromReport`：能抽到的字段同步回填，抽不到的字段**显式清空**，避免
  meta 与正文不一致；后端抽取失败也清性别/部位；姓名只在抽到非空且当前框空时
  填（不覆盖手填）。`clearInput` 同步清空 meta。
- **抽取器把泛称词当姓名**：无标签兜底把「患者，男，52岁」抽成姓名『患者』。
  现「患者/病人/受检者/就诊人/病员」并入 `_noise` 噪声表。

### 变更 (Changed)
- **版本化发布**：CI 发布从「固定 `latest` 覆盖」改为「版本 tag `vX.Y.Z`（`make_latest`）
  + `latest` 兼容镜像」。历史 release 得以保留，医院可指定装哪版、可回退；审计能说清
  某次交付对应哪个 commit。**镜像不能砍**——v4.5.1 及更早客户端把下载地址写死成
  `releases/download/latest/`，砍了它们全部更新失败。`auto_updater`/`update_check`
  的 API 查询顺序同步改为先 `releases/latest` 再 `tags/latest`，下载 URL 从 release
  assets 解析而非写死路径。

### 新增 (Added)
- **装机实测清单** `docs/INSTALL_SMOKE_TEST.md`：CI launch-test 只证明 exe 在构建机能
  启动；医院机器有域控/杀毒/防火墙/AppData 权限/内网限制外联等构建机覆盖不到的问题。
  清单覆盖 SmartScreen、防火墙、360/火绒、APPDATA 写权限、域环境、内网限制外联、
  自动更新、回退，末尾附「看起来像 bug 其实不是」对照表。

### 测试 (Tests)
- 新增 `tests/test_meta_staleness_and_release.py`（12 条）：三条回填路径都填 meta、
  抽不到清空、后端失败清空、`clearInput` 清 meta、抽取器拒绝泛称词、workflow 版本化
  tag、workflow 保留 latest 镜像、auto_updater 从 assets 解析、下载与校验同 URL、
  update_check 优先 tag、update_check 读 main、装机清单覆盖已知失效模式。每条均做
  反向验证（改回去确认测试会红）。

---

## v4.5.1 (2026-12-21)

> 「复制即质控」修复版。**无数据库 schema 变更**，可直接覆盖升级。
> 只改桌面端剪贴板监听链路（`desktop_app.py` + 前端 `qc.js`/`settings.js`）与设置项。

### 修复 (Fixed)
- **剪贴板监听开关「勾了也白勾」**（本版核心）：`_CLIP_WATCH` 是 `desktop_app.py`
  的进程内变量，默认 `False`；而 `saveSettings()` 的 payload 里**根本没有这个键**、
  后端 `_DEFAULT_SETTINGS` 里也没有 → PUT 直接丢弃。结果是每次启动都得去设置页
  重新勾一次，医生用两次就放弃了，只剩 Ctrl+Enter 可用。
  现 `clip_watch` 进默认设置并随开关即时落库，启动时自动推回桌面壳。
- **剪贴板监听零过滤**（数据丢失风险）：原 `onClipboardCopy` 拿到任何文本都无条件
  覆盖描述/结论两框并跑质控——复制病人姓名、一条链接、一个密码，报告框里正在写的
  内容都会被冲掉。现加两道闸门：
  1. 仅接管「描述 + 诊断」结构的报告（诊断标题**不在行首**，说明前面有正文）；
     判据与「粘贴即分栏」复用同一份正则 `CLIP_IMP_HEADING`，两处不会漂。
  2. 报告框里若有用户手打且尚未质控的内容 → 不覆盖，提示「检测到报告但未自动填入」。
     判断依据是 `fromClip` 标记：自动填入的内容带标记可被下一份覆盖，
     用户一旦手动编辑（`input` 事件）标记即清除，此后受保护。

### 新增 (Added)
- **复制后自动切到质控页并置前窗口**：此前质控在后台跑完，窗口在后面，医生看不见，
  等于白省事。现按设置切页 + `show_app()` 置前。
- **「复制后自动置前」开关**（`clip_watch_focus`，默认开）：批量复制时每次抢 PACS
  焦点很烦，可在设置页关掉；关闭后既不切页也不抢焦点，结果在后台生成。
- 监听开关与置前开关均**勾选即保存**（不必再点「保存设置」），与彼此行为一致。
- 启动恢复监听状态时传 `immediate=false`——不把开机前就躺在剪贴板里的旧报告
  当成新复制内容跑一遍质控（用户主动勾选时仍是立即处理手上这份）。

### 测试 (Tests)
- 新增 `tests/test_clipboard_watch.py`（17 条）：报告识别（短但结构完整→收、
  长但标题在行首→弃）、手打内容保护、闸门顺序、`fromClip` 双向设置/清除、
  后端默认键存在、`deps.py` 无第二份 `_DEFAULT_SETTINGS`、桥方法名必须是
  `show_app`（驼峰会静默失效）、启动恢复参数、浏览器模式不落库、
  一键采纳修正不得解除覆盖保护。
- 11 项反向验证（改回旧行为）均能让测试变红。
- 实机验证（ego-browser + 本地服务）：两开关存在/标签/`onchange` 已挂 window、
  闸门行为在真实运行时全部正确、明暗主题对比度 4.59:1 / 6.35:1 均达 WCAG AA。
- 全量 **703 通过 / 11 跳过**；`ruff` 全绿；bundle 与 sprite 同步。

### 文档 (Docs)
- `RELEASE_CHECKLIST.md` 与实际流程对齐：本仓发布走「合并 main → CI 自动重建固定
  tag `latest`」，不再手工 `gh release create`；回滚段改为通用写法并修正
  `push origin`（真远端是 `github`，`origin` 只是本地 file:// 镜像）；
  顺带修掉一处 tag 名与 push 目标不一致的既存笔误。

---

## v4.5.0 (2026-12-20)

> UI 全面升级：emoji 图标换成自绘 SVG 图标系统，修复全站对比度与可读性。
> **无后端逻辑变更、无数据库 schema 变更**，可直接覆盖升级。
> 纯前端改动（`web/static/`），接口与数据完全兼容。

### 变更 (Changed)
- **图标系统：137 处 emoji 换成自绘 SVG**（`web/static/icons/sprite.html`）：
  侧边栏 9 个导航项、顶栏按钮、卡片标题、按钮、空态、状态徽章原本用 emoji
  （📋📥📊🔗📦👥📜🧩⚙🗑✨📤 等 60 余种），在不同 Windows 医院终端上渲染不一致、
  可能缺字或变黑白轮廓，且无法跟随主题色。现统一为 63 个手绘 SVG symbol
  （24×24 视图、1.75 描边、`currentColor` 跟随明暗主题），内联 sprite + `<use>` 引用。
  图标名与用途一一对应（`i-qc` / `i-queue` / `i-dashboard` …），新增 `ico(name, cls)`
  前端助手供 `innerHTML` 拼接。
- **`DESIGN.md` 建立**：固化现有设计系统（医用配色、状态色语义、圆角/阴影/间距、
  无障碍基线、技术约束），供后续 UI 改动遵循。

### 修复 (Fixed)
- **对比度不达 WCAG AA**（实测 DOM，非估计）：`--text-muted` 原 `#b2bec3` 在白底仅
  **1.90:1**（字数统计、空态提示、「0 条」几乎不可读）→ 改 `#5f6b71`（5.49:1）。
  状态色文字新增专用深色变体 `--success-text #14804f`（4.96:1）、`--warning-text #9a5a06`
  （5.47:1）、`--danger-text #c4302f`（5.51:1），原色保留给背景用途（进度条/LED）；
  徽章、标签、评分、统计数字、toast 底色一并改用深色变体。修复前 8 类违规 → 修复后 0 类。
- **数字未等宽**：统计值、评分、表格数字补 `font-variant-numeric: tabular-nums`，
  数字跳动时不再左右晃。
- **占位符与滚动条**：`::placeholder` 由浏览器默认灰（约 2.5:1）提到 4.5:1；
  补定制滚动条（暗环境下系统滚动条过亮）。
- **状态徽章圆点**：`● 系统正常` 的写死字符换成 CSS `::before` 圆点，随徽章颜色。

### 修复（v4.5.0 代码审核后补）
- **暗色主题对比度回归（本轮最重）**：`--success-text` 等只在 `:root` 定义，暗色未覆盖 →
  暗卡片上仅 3.13~3.47:1，**比修复前（旧原色 4.40~7.12）更差**。初版审计只在亮色下量，
  漏了暗色。现暗色块单独定义浅色变体（`#3fb950`/`#d29922`/`#ff7b72`，6.2~6.8:1），
  并把暗色 `--text-muted` 提到 `#8b949e`（3.75→5.60）、暗色主色提到 `#58a6ff`。
- **「全量换」实际漏了 14 处**：初版替换正则只覆盖 emoji 码段（U+1F300+、U+2600-27BF），
  `▶(25B6) ◀(25C0) ↺(21BA) ↩(21A9) ↑(2191) ⏰(23F0) ⏳(23F3) ℹ(2139)` 全在码段外 →
  脚本没扫到，而我当时的「清零」自验与守卫测试用的是**同一套码段**，所以自己验不出来。
  现全部换成 SVG，并把守卫正则扩到箭头块/技术符号块/几何图形块，逐类反向验证过。
- **`▶ 运行质控` 的加载态从未生效**（`qc.js:67`）：JS 找 `btnRunQcLabel`，但 HTML 里
  根本没有这个元素 → 「质控运行中…」永远不显示（AGENTS.md §14.0 类死代码）。
  现补 `<span id="btnRunQcLabel">`，并去掉 `settings.js` 里「找不到 label 就覆盖整个按钮」
  的兜底（会把图标一起冲掉）。
- **主题按钮图标是死代码**：`_renderThemeIcon` 找 `.btn-theme-moon/.btn-theme-sun`，
  这两个类不存在 → 切到暗色后图标永远是月亮。现改为更新 `#themeToggle`，
  并把 `settings.js` 的第二套实现合并过来。
- **`<option>` 里塞 `<svg>`**：HTML 解析在 option 内忽略该标签 → 反馈类型四个图标
  静默不显示。现改回纯文字。
- **sprite 双副本无同步**（AGENTS.md §7「写了但不生效的第二套实现」）：index.html 内联块
  与 `icons/sprite.html` 内容相同但无构建保证，旧守卫只比较 symbol **名字**、不比内容 →
  改 path/描边会静默失效。现新增 `tools/sync_icons.py`（sprite.html 为唯一源，
  内联块由它生成），`--check` 已接进 `check_all.sh` 与 pytest。
- **死图标/未导出**：删掉零引用的 `i-copy`/`i-brain`/`i-bug`/`i-download-into`；
  `ico()` 补进 `core.js` 的 `export`。

### 验证
- `pytest` 686 passed / 11 skipped（含 9 条 UI 守卫）、`ruff check .` 全绿、
  `rebuild_bundle.py --check` 与 `sync_icons.py --check` 同步。
- 反向验证：暗色回归、sprite 不同步、emoji 残留（▶↺⏰⏳ℹ◀ 逐类）都会让测试变红。
- 实机验证（ego-browser）：明暗双主题、142 个图标引用 0 缺失、运行按钮加载态生效、
  主题图标随点击在日/月之间正确切换。

---

## v4.4.2 (2026-12-18)

> 审计与日志链路补漏、规则热更新修复。
> **无数据库 schema 变更**，可直接覆盖升级。两处**行为变更**：
> ① `audit_days < 180` 的保留期清理请求现在返回 400；
> ② 规则变更、备份、恢复操作开始写审计日志。

### 修复 (Fixed)
- **审计日志可被保留期清理删到只剩 1 天** (`server/routes/route_admin.py`)：`_RETENTION_MIN_DAYS`
  对样本与审计共用，`audit_days=1` 能通过校验并真的 `DELETE FROM audit_log` —— 登录失败、
  改密、停用账号、导出记录全部消失，与《网络安全法》「网络日志留存不少于六个月」直接冲突；
  UI 与 `VERSION_LIFECYCLE.md` 都没有任何提示。现 `audit_days` 单独设下限 **180 天**，
  后端 400（错误信息写明法律依据）、前端 `min="180"` + 执行前拦截、preview 回传 `audit_min_days`。
  `0` 仍表示「本次不清理审计日志」。
- **保留期清理「删了一半才报错」**（同上）：天数校验原先写在各自分支里，
  `{"samples_days": 30, "audit_days": 1}` 会**先删样本**再在审计分支抛 400 ——
  调用方收到「参数错误」，数据却已经没了。现两个天数在动任何删除之前先全部校验。
- **备份/恢复不写审计** (`/api/v1/admin/backup/run|restore`)：`restore_backup` 用 SQLite
  在线 API 整库写回 `qc.db`，而 `audit_log` 就在同一个库里 —— 从旧备份恢复会把这期间的
  审计记录一起回滚，且不留任何痕迹，等于给了一条「连审计链都能抹掉」的无痕通道。
  现分别写 `backup_run` / `backup_restored`，后者**写在整库写回之后**（写之前会被覆盖），
  写之前 `engine.dispose()` 释放连接池，避免读到旧库页缓存。
- **规则保存后本次运行不生效** (`server/routes/route_qc.py`)：8 个端点会落盘规则配置，
  其中 6 个（`config/reset`、`learn-typo`、`typos`、`typos/toggle`、`typos/delete`、
  `typos/batch-import`）**没有** `_reload_engine_rules()`。引擎是进程级单例、不重读配置 →
  管理员停用/删除/批量导入纠错词、恢复默认规则库，界面提示成功，**质控结果纹丝不动**，
  要重启才生效。现全部补齐，并同时写审计（`rules_updated` / `rules_config_reset` / `typo_*`）。
  新增 `tests/test_rules_reload.py`（AST + 行为两层守卫）。
- **错误日志的 traceback 不脱敏** (`src/logger.py`)：擦洗逻辑原先只住在 `error_reporter`，
  而 `log_error()` 把 `traceback.format_exception()` 整段塞进 `app.log`、`_context()`
  还自动带上 `sys.exc_info()` 的消息——两条都不擦。异常消息含患者姓名是常态
  （`ValueError: 患者姓名 张三 解析失败`），于是同一次崩溃「结构化报告脱敏了、隔壁
  app.log 却是原文」。现抽出 `src/scrub.py`，`error_reporter` 与 `logger` 共用一份实现，
  并在 `_context()` 出口统一擦（数字/布尔原样保留；备份文件名与 ISO 时间戳受保护，
  不会被当成检查号抹掉）。
- **`scripts/check_all.sh` 的引擎评测步骤在干净克隆上必然失败**：评测集
  `data/qc_sft_eval.jsonl` 被 `.gitignore` 忽略、不在仓库里 → `run_eval.py` 抛
  `FileNotFoundError`，门禁永久红。与 AGENTS.md §14.0「测试依赖不在 git 里的目录」
  同类：红了没人管，真下降时也看不见。现无评测集时明确跳过。
- **17 处告警提示是隐形的** (`web/static/css/style.css`)：JS 里 17 处
  `toast(msg, 'warn')` 调用，而 CSS 只定义了 `.toast.success/.error/.info` ——
  toast 基础样式是 `color:#fff` 且无 `background`，于是「质控正在运行，请稍候」
  「请先输入报告内容」这类提示全是**白字白底**，等于没提示。现补 `.toast.warn`
  规则，并加守卫断言「JS 用到的变体在 CSS 里都有定义」。

### 变更 (Changed)
- **打包脚本合并为一份实现** (`tools/`)：`build_bundle.py` 与 `rebuild_bundle.py`
  各有一份独立实现，对空行处理不同 → 产物逐字节不同。而 AGENTS.md §1/§14 与
  `scripts/check_all.sh` 让人跑前者，CI 与测试跑后者 —— **照文档做反而生成 CI 拒绝的产物**，
  本机还全绿。现 `rebuild_bundle.py` 是唯一实现，`build_bundle.py` 退化为转发壳，
  旧命令仍可用且产出即 CI 要的那份。新增用例断言两个入口判定一致。

### 文档 (Docs)
- `docs/COMPLIANCE.md` §1.2 补审计下限与「先校验后删除」约束，并写明
  `retention_cleanup` 留痕本身也在 `audit_log` 表里、会随下次清理到期；
  §5.2 把备份/恢复列入留痕清单；§6 增「恢复留痕」行。
- `VERSION_LIFECYCLE.md` §6.2 补 180 天下限与留痕寿命。
- `docs/COMPLIANCE_GAP_ANALYSIS.md` G2-4 更新：留存策略已落地，剩余缺口改为
  「防篡改 / 集中收集 / 库外留痕」（因为整库恢复会把证据一起回滚）。
- `AGENTS.md` §7 补三条：模块内顶层重名、前端只跑 `rebuild_bundle.py`、
  改规则必须 `_reload_engine_rules()`。

---

## v4.4.1 (2026-12-17)

> 合规文档更正 + `.env` 解析修复 + 死代码清理。**无 API/数据格式变更**，
> 可直接覆盖升级。

### 修复 (Fixed)
- **`.env` 行内注释未剥离** (`src/llm_engine.py`)：`_load_env()` 按 `=` 切分后整串取值，
  `QC_LLM_TIMEOUT=30   # 超时` 会连注释一起当成值，四个整型变量全部 `int()` 失败，
  `QC_API_SECRET` 也把注释尾巴当成密钥。仓库自带的 `.env.example` 每一行都长这样，
  医院照抄即中。现按「`#` 前有空白才视为注释」剥离，无空白的 `#`（密码/URL fragment）保留。
  解析逻辑抽成 `parse_env_text()` 以便测试。
- **`/api/v1/qc/llm`、`/api/v1/qc/full` 无限流**：这两个端点会真的调 LLM（云端模式产生费用、
  且外发报告正文），却比 `/qc/check`、`/qc/batch` 少了限流。现与它们一致走 `_qc_rate_ok`。

### 移除 (Removed)
- **`server/deps.py` 里的死 RIS 轮询实现**（`_poll_path` / `_poll_config` /
  `_save_poll_config` / `_ris_poll_once` / `datetime_now_iso`，约 100 行）：没有任何调用者，
  真正在跑的是 `server/ris_runtime.py::ris_poll_once`。被删的副本少了互斥锁（并发轮询会重复
  入库）、`dept_id` 归属、入库失败留痕——典型「改错地方 = 改了不生效」。
  新增 `tests/test_single_implementation.py::test_ris_poll_defined_in_one_place` 守卫。
- `mcp_server/qc_mcp_server.py` 未使用的 `contextlib` 导入（`ruff check .` 本地门禁因此长期是红的；
  CI 只扫 `src/ server/`，所以一直没暴露）。

### 文档 (Docs)
- **`docs/COMPLIANCE.md` 外联声明二次更正**：初版写「无任何外联网通道」是错的（已改）；
  随后核查又发现云端 LLM 有**两套独立配置栈**——初版只写了环境变量那一套，
  漏了 `src/llm_config.json` + `/api/v1/qc/llm`、`/qc/full` 两个端点。现分栈列全，
  并补充：`_build_user_prompt()` 连患者姓名/性别/年龄一起发、`.env` 能改写 Key 与 Base URL
  （但不能改 `QC_ENGINE`，`deps.py` 在 import 时就定死了）、外发无审计。
- **`.env.example` 重写**：去掉行内注释与重复的 `QC_LLM_BASE_URL`/`QC_LLM_MODEL`
  （`setdefault` 只认第一次出现，本地 ollama 那段实为死配置），`QC_API_SECRET` 不再给
  `change-me-in-prod` 这类可猜默认值。
- **`docs/RELEASE_TEMPLATE.md` 两处失真**：「完全离线运行…不上传任何网络」改为列出两条真实
  网络行为；许可「MIT License」改为 PolyForm Noncommercial 1.0.0。
- **README / 接口文档**：去掉同口径的「不联网」绝对表述，改为指向 `COMPLIANCE.md` §4.1。

---

---

## v4.4.0 (2026-12-15)

> 距上一版 3 个月，覆盖 9-13 以来在等保合规、自动更新、CI 稳定性上的一批修复与增强。

### 新增 (Added)
- **无操作自动锁定** (`auth.js`)：可配置分钟数，挂全局活动信号计时，超时最小化窗口并弹解锁模态（走 `unlock:true` 登录，解锁不计入失败次数）；`visibilitychange` 兜底，切后台也能锁
- **数据保留期清理** (`/api/v1/admin/retention/preview|cleanup`)：按样本/审计日志保留天数预览待删行数，只删早于截止日期的行，天数限 1~3650，拒绝两项都为 0，清理操作自身写入审计
- **报告医师归属「责任到人」** (`src/accounts.py::resolve_emp_id` + RIS/PACS 入库)：工号精确匹配 → 姓名唯一匹配 → 否则空串；客户端不能自定归属，服务端解析；同名两人不猜，宁可回落
- **R18 复查/对比片豁免**：复查报告不再误报「必查要素缺失」
- **无障碍增强**：模态 `role="dialog"`/`aria-label`、Esc 关闭任意模态、焦点陷阱与焦点归还

### 变更 (Changed)
- **自动更新全链路打通**：发布流水线产出 `.sha256`/`.sig`（Ed25519 验签，修复 fail-closed 堵死自动更新）；下载/验签/安装闭环接入后端 API 与 SPA；启动时 + 每 24h 自动检查；检查失败改 1h 退避不再每次重试；离线/空包缺口补齐
- **健康检查 DB 探测修复**：`/health` 此前把 `get_db()`（yield 型依赖生成器）当上下文管理器用，必抛 TypeError，`db` 永远报 `error`；改为 `SessionLocal()` + try/finally，实测 `db:"connected"`
- **订单/导出端点修复**：6 个端点调用不存在的 `db.get_session()`（改 `SessionLocal()`），`/export/data` 的 `_json` NameError（改用模块级 `json`）——此前零测试覆盖，一调即 500
- **版本号**：`4.3.6` → `4.4.0`

### 修复 (Fixed)
- **R19 反馈闭环整体失效**：`RuleEngine.run_with_feedback()` 负责把 R19 告警沉淀进待审核队列，但 server 两条质控通路（`qc_runtime._run_qc` / `deps._run_qc`）都只调 `eng.run()` —— 反馈管道从未真正跑过，审核页长期是空壳。现统一走 `engine.run_engine()`。**此前本地测试因 `data/feedback/` 有历史残留而假绿，干净 checkout 才会暴露**
- **前端确认框静默失效**：补回缺失的 `#confirmModal` 结构，修复全站 confirm 弹窗不弹出
- **SPA 白屏 / 启动闸门丢失**：bundle 真解析门禁 + `6c12dfc` 修复
- **R19 危急值误报**：跨白名单词边界豁免
- **OCR 变化检测容差**：0.002 → 0.001，覆盖跨字体单字段下限

### 测试 (Test)
- **E2E 真正进 CI**：新增 `e2e` job（Playwright + chromium + 真起 uvicorn，Cookie 登录让 Set-Cookie 落进浏览器 context），`build` 改 `needs: [unit-tests, e2e]`；补 `qc.spec.js` / `samples.spec.js`
- 测试规模：497 个 test 函数（较 4.3.6 的 399 显著扩充）

### 基础设施 (CI/构建)
- **跨平台打包**：macOS/Linux CI 构建签名流水线
- **OCR onnx 移出 Git LFS**：CI 拿到指针文本导致全线 INVALID_PROTOBUF，改为非 LFS 分发
- **ubuntu CJK 字体**：OCR 渲染测试补字体链并装 `fonts-noto-cjk`
- **Windows 构建闸**：重绑释放旧引擎、`_fresh_db` 删 WAL 退化清表、`PYTHONUTF8` 统一 UTF-8
- **`.coveragerc` 修复**：`exclude_lines` 正则括号未转义导致覆盖率报告生成失败
- **PR 上可跑打包/装机测试**：`build-windows.yml` 原先只有 `push:main` 触发，PR 阶段跑不到 `build` / `launch-test`（打包问题只能合并后才发现）。补 `pull_request:main`，并把 `publish`（会删线上 latest release）/ `test-update` 用 `if: github.event_name != 'pull_request'` 挡在 PR 之外

---

## v4.3.7 (2026-09-30)

> 本轮为**审计后的缺陷修复**（以代码为准逐条核实），不新增功能。
> 修复了 4 个此前会静默损坏数据/交付物的问题 + 1 类「两套实现」隐患。

### 许可 (License)
- **许可由 MIT 变更为 PolyForm Noncommercial License 1.0.0**（D2 决策，见
  `docs/OPEN_DECISIONS.md`）：**非商业用途免费**（科研、教学、个人学习与试验、
  非营利与公共机构），**商业用途需取得商业许可**（年费订阅即商业许可）。
  动机：仓库为 public 的 MIT 明文允许"修改、再分发、**销售**"，与服务条款的
  年费订阅 + 激活码 + 禁止修改分发**正面冲突**，且 MIT 对已发布版本**不可撤销**
  （当时 0 fork / 0 star / 1 次下载，是修正成本最低的窗口）。
  事实与选项留档见 `docs/LICENSE_OPTIONS.md`。
- **旧授权留档**：`LICENSE-MIT` 保存原 MIT 文本；`LICENSE-HISTORY.md` 记录分界点
  （≤ `a535f27` 及此前已发布产物为 MIT，**永久有效**；之后为 PolyForm）。
- **随副本传递（许可的硬性义务）**：新增 `NOTICE.md`（含 `Required Notice:` 行与
  第三方组件清单）；CI 打包新增**阻断式**步骤，把 `LICENSE`/`NOTICE.md`/`免责声明.md`
  复制进 `dist/报告质控软件/`，因此**绿色版 zip 与安装包都会带许可与免责声明**。
- **对外口径同步**：`README.md`、`docs/DISCLAIMER.md`、`TERMS_OF_SERVICE.md`、
  `docs/index.html`（落地页）已从"MIT 免费、可自由再分发"改为
  "非商业免费 / 商业需授权"；ToS 中与新许可冲突的"禁止修改或分发"条款改为
  按许可范围分述（非商业依 `LICENSE`，商业许可范围内限机构内部使用、不得再分发转售）。
- **仍待律师**：商业许可（订购协议）正式条款文本。

### 修复 (Fixed)
- **前端 bundle 语法错误导致整个界面失效**（**本轮最严重**）：`index.html` 以
  **经典脚本**方式加载 `js/app.bundle.js`（要兼容 file:// 与 http:// 两条路径），
  但 v4.3.6 的 `d73e2b9` 重新生成 bundle 时忘了剥掉顶层 `import/export` →
  浏览器直接 `SyntaxError: Unexpected token 'export'`，**SPA 的 JS 一行都不执行**
  （登录闸门/按钮/渲染全废），而 HTTP 仍 200、pytest 全绿、无人察觉。
  修复：新增 `tools/build_bundle.py`（剥 import/export 后按依赖顺序拼接）并重新生成；
  `tests/test_frontend_bundle.py` 守着「无顶层 import/export + 与 modules/ 同步 +
  `node --check` 可解析」。已用 Chromium 实测：修复前 `pageerror: SyntaxError`
  且 `window.APP_SETTINGS` 等全部缺失；修复后零错误、界面正常渲染。
- **PACS 推送的报告在队列里看不到**（功能缺陷）：`route_push.py` 从 `server/deps.py`
  导入的 `_queue_add_text` 把队列写进 `qc_queue.json`，而队列端点
  `GET /api/v1/queue` 读的是 qc.db 的 `QueueItem` 表 → 推送入队的报告永远看不到
  （RIS 轮询那条路径当时已改用 ORM，只有推送踩坑）。修复：入队收敛到
  `core.queue_add_text()`，main / deps / route_push 全部转调；新增
  `tests/test_queue_ingest_paths.py` 从 HTTP 入口验证「推送 → 队列端点可见」。
- **app 数据目录两套解析**：`core._appdata_dir()`（非 Windows 落 `~/.medical_report_qc`）
  与 `deps._appdata_dir()`（用户数据目录）不一致 → 同一个 `qc_queue.json` /
  `web_settings.json` 被写在两个地方、读写互相看不见。修复：统一为
  `paths.user_data_dir()`（并使其平台正确：macOS → Application Support、
  Windows → `%APPDATA%`、Linux → XDG），三方一致性由测试断言。
- **`server/deps.py` 里的第二套（更弱的）鉴权栈**：`SECRET/TOKEN_TTL/make_token/
  verify_token/_emp_from_auth/require_emp/require_emp_local/require_admin`。
  三处实证危害：① 缺省密钥是字面量 `change-me-in-prod`（security.py 用随机持久化
  密钥）→ 可伪造 token 且两套互不通用；② `require_emp` 的工号存在性校验写成
  `import src.accounts`，而 src 不是包 → ImportError 被吞、校验是死代码
  （任意填 X-Emp-Id 即可冒充）；③ 本地来源不校验账号。三者当前无人引用，但
  `ARCHITECTURE.md` 恰把 deps.py 描述为「依赖注入（require_emp/require_admin…）」。
  修复：deps.py 只从 security.py **再导出**，并加同一性守卫测试。
- **试用期可"删文件重置"**：`check_trial` 在 `first_run` 缺失时直接给满 90 天，
  HMAC 只防改日期不防删文件 → `rm license.dat` 即可无限续期。修复：试用起点冗余写到
  同目录 `.license_trial_anchor`（+ Windows 注册表 + 用户数据目录），取**最早**的
  有效签名日期为准；新增 `tests/test_trial_anchor.py`。
- **自动更新的完整性校验形同虚设**：客户端取 `<下载URL>.sha256` 强制校验，但发布
  流程**从不生成**该文件 → 永远走「无校验文件：跳过（宽容）」分支。修复：发布流程为
  每个产物生成同名 `.sha256` 一并发布，并加测试把「客户端要校验」与「流水线会产出」钉死。
- **诊断包里的 `feedback.db` 从来没进去**：该写入落在 `with ZipFile(...)` **块外**
  （归档已关闭 → 必然抛 ValueError 又被吞）。修复：移入块内，并改为默认**不含**
  患者正文（显式 `--include-patient-data` 才纳入），包内附 `README_诊断包.txt` 说明。
- **错误日志脱敏口径不一致（隐私）**：`report_exception` 只按 key 名剔除
  `patient/report_text`，`report_info` **一个都不剔**；而 `/api/v1/user-feedback`
  把用户反馈正文写进 `report_info` → 患者内容可能落盘。修复：两入口共用
  「白名单键 + 去标识擦洗」（未知键一律丢弃），并如实标注 `QC_ERROR_REPORT_URL`
  **未实现**（此前文档把它说成可用的上传地址）。
- **规则配置路径在 POSIX 打包态落到野路径**：`engine/config_store._rules_config_path()`
  硬编码 `%APPDATA%` 且缺 `os.path.isabs()` 守卫 → 得到相对路径
  `%APPDATA%/MedicalReportQC/`（在启动目录建目录），而 `backup` 用
  `paths.rules_config_path()` 备份/恢复 → 用户错别字表既进不了备份也恢复不回去。
  修复：委托 `paths.rules_config_path()`（单一来源、带守卫）。
- **Windows 安装包的 OCR 模型是 LFS 指针**（发布级）：`assets/ocr_models/*.onnx`
  自 `8fd4e75` 起以 Git LFS 指针入库，而所有 workflow 都没开 `lfs:`，
  `actions/checkout` 只取到 131~133 字节的指针文本 → PyInstaller 把指针当模型
  打进 exe，装机后「屏幕区域 OCR」直接失效。修复：build job 显式
  `git lfs pull --include="assets/ocr_models/*.onnx"`（只拉 13MB，不拉 319MB 的
  adapters）；打包校验改为**按字节数**核对（`2432880 / 10690752 / 585532`），
  并把该校验从「非阻断告警」改为**阻断**（坏包不许发 Release）。
- **数据层源码态库位置分裂**：`server/db.py` 默认库算成 `<root>/qc.db`（漏了
  `assets/` 段），而 `paths.qc_db_path()`/`samplelib.db_path()`/本文件注释都说应是
  `<root>/assets/qc.db` → 源码运行时账号/科室一个库、样本另一个库，多用户归属
  无法靠同库约束保证（打包态恰好同目录，故长期未暴露）。修复：默认库统一为
  `assets/qc.db`，并新增一次性幂等迁移把误落在 `<root>/qc.db` 的表并回统一库
  （目标表非空则跳过，旧文件保留不删；仅在未被覆盖的默认库上执行）。
- **备份/恢复整条链路从未可用**：`src/backup.py` 一直
  `from server.db import get_db_path`，而该函数**从未存在**，且该 import 未被
  try 包住 → `run_backup()` 直接抛 ImportError：
  `POST /api/v1/admin/backup/run` 返回 500、每日自动备份被调度器静默吞掉。
  另：备份只扫 `<assets>/`、恢复也只写回 `<assets>/`，打包态真实位置在用户
  可写目录 → 「恢复成功」却不生效。修复：补 `server.db.get_db_path()`；新增
  `_resolve_known()` 作为备份与恢复**共用**的唯一路径解析入口；备份列表按绝对
  路径去重（统一库后不再备份两份）。
- **反馈闭环「误报→补白名单」在生产引擎上空转**：闭环写入的
  `assets/lexicons/user_whitelist.json` 只有已删除的旧引擎栈会读，活引擎
  `src/engine/` 的 R19 抑制集只认内置 `R19_SAFE_WORDS` 与 `r19_safe_words`。
  修复：`load_rules_config` 并入 `r19_user_whitelist`（派生键，不落盘），
  R19 按长度分别并入「安全词」与「覆盖区间」。同时收紧
  `tests/test_r19_sensitivity.py` 的 `or` 联合断言（正是它掩盖了该缺陷）。
- **跨机合并/导入丢失科室归属**：`_import_rows` 的 INSERT 漏了 `dept_id` 列。
- **医生反馈（badcase 回流）整条链路从未可用**：`badcase_store` 的 `feedback`
  表只在显式调用 `init_db()` 时创建，而启动流程**从未调用**它 → 生产环境
  `POST /api/v1/feedback` 必然 `no such table: feedback`，被端点吞成
  ok=False「反馈暂存失败」并返回 HTTP 200 → 医生点的每一次「误报/漏报」静默丢失。
  （`tests/test_badcase_store.py` 没抓到是因为它自己先调了 `init_db()`，
  即由测试代劳了生产没做的前置条件。）修复：`badcase_store` 改为「用前自愈」
  （record/stats/list_recent 自动确保建表），启动流程再显式建一次。
- **`/api/v1/health` 的 DB 探针永远失败**：实现写的是
  `with _db_mod.get_db() as _sess:`，但 `get_db()` 是 FastAPI 的**生成器依赖**
  （yield 会话），不是上下文管理器 → 每次抛 TypeError 被吞成
  `db="error: TypeError"`。后果：探活永远"绿"，真正的连库/缺表故障查不出来
  （CI 的 launch-test 与桌面壳就绪判断都看这个接口）。修复：显式取
  `SessionLocal`，并额外探一次 `samples` 表（能发现"库在但表缺失"）。
- **LLM 模型部署指南被整体覆盖**：v4.3.6 的 `d73e2b9` 把 `DEPLOYMENT.md`
  （LLM 质控模型部署指南，155 行）替换成了「科室多机部署手册」，原内容只剩在
  git 历史里——「应用怎么部署」与「模型怎么部署」是两件事，不该互相覆盖。
  修复：从 `723531b` 恢复为独立文档 `docs/LLM_MODEL_DEPLOYMENT.md`
  （并在 `prompt_mode` 行补入实测对照），README 文档导航补一行。

### 性能 (Performance)
- **R19（同音/近音/形近错字）提速 8–28 倍，行为逐条不变**：它此前对**每个 2~4 字滑窗**
  遍历同长度分桶里的**全部拼音键**逐个算编辑距离（527 字报告 ≈10 万次 `_edit_distance`，
  实测 **977ms**；RIS 一次拉 200 份长报告约 **195s**，批量质控事实上不可用）。
  改用「删一字签名」反查表做**数学等价裁剪**（等长编辑距离≤1 ⇔ 汉明≤1 ⇔ 删同一位后相同），
  形近字同理用「掩码签名」反查。结果：527 字报告 977ms → **34.5ms（28x）**，
  短报告 121.8ms → **15.1ms（8x）**，`_edit_distance` 调用约 10 万 → **146 次**；
  200 份长报告 195s → **6.9s**。等价性用 2 万余探针逐条比对旧实现（集合/顺序/评分/类型全一致），
  且评测基线保持 100%/100%。守卫：`tests/test_r19_performance.py`
  （含**结构指标**——编辑距离调用次数，不受机器性能影响，退回全桶扫描立刻爆掉）。

### 重构 (Refactor)
- **路由拆分 S6b（最后一片）**：15 个 `/api/v1/admin/*` 端点（审计日志/授权管理/订单/
  错误报告/备份恢复）拆至 `server/routes/route_admin.py`；main.py 1377 → **1065 行**。
  **拆分全部完成**：起点 2567 行 → 1065 行（-58%），63 个端点迁入 10 个路由模块，
  3 个共享运行时抽为 `server/{ocr,ris,qc}_runtime.py`。
- **修复订单管理整块失效**（商业化功能，此前无任何测试覆盖）：5 个订单端点
  （list/create/confirm/cancel/export）都调用 `db.get_session()`，而 `server/db.py`
  没有该函数（只有 `SessionLocal`/`get_db`）→ 每个请求 AttributeError。
  已统一改为 `SessionLocal()`（与本仓其余代码一致）；新增
  `tests/test_endpoint_smoke_admin_orders.py`（3 例）为其补冒烟：订单四件套、
  `/api/v1/export/data`、管理端只读端点。
- **本轮拆分的真正价值（记入 docs/ROUTES_SPLIT_PLAN.md）**：机械搬迁过程中，
  把长期藏在 2567 行巨文件里、**无人测试**的端点逐一过手，暴露并修复了 4 个
  长期缺陷 —— poll-now 的 NameError、export/data 的三处缺陷、订单管理整块失效、
  health 的跨域引用。共性：**端点无测试覆盖 + 失败被包装成业务响应**，
  所以"500+ 例全绿"并不代表可用。
- **路由拆分 S6a**：`accounts`(7) 与 `feedback`(3) 端点拆至
  `server/routes/route_accounts.py`、`route_feedback.py`；main.py 1519 → **1377 行**
  （自 S1 起累计 2567 → 1377）。
- **悬空引用守卫第二次抓到跨域回归**：移除 accounts 段后，`GET /api/v1/health` 仍引用
  `_LOGIN_FAIL`（登录失败限流表，原先定义在 accounts 段内，实为 `server/deps.py` 的同名对象）
  → 守卫标出 `GET /api/v1/health (health): ['_LOGIN_FAIL']`，已改为从 deps 显式导入。
  两次事故（S5 `_run_qc`、S6a `_LOGIN_FAIL`）共性：**被拆域的状态被另一个域以模块级全局名
  隐式依赖**，只测被改域无法发现。
- **路由拆分 S5**（最核心一片）：抽出 `server/qc_runtime.py`（进程级 RuleEngine 单例、
  规则刷新、`_run_qc`、按 IP 限流），16 个 `/api/v1/qc/*` 端点拆至
  `server/routes/route_qc.py`；main.py 1872 → **1519 行**（自 S1 起累计 2567 → 1519）。
  · **引擎单例必须只有一份**：多份会各自持有 rules_config 副本 → "改了规则只有部分端点生效"。
  · qc 与 feedback 端点原先**交错排列**，拆分按精确端点边界切（整段搬会误含 feedback）。
- **S4 新增的"悬空引用"守卫当场抓到本片引入的回归**：`_run_qc` 迁出后，
  main.py 中另一域（`POST /api/v1/samples` 入库即质控）仍引用它 → `NameError`；
  守卫立即标出 `POST /api/v1/samples (sample_create): ['_run_qc']`。
  已由 main.py 从 qc_runtime 再导出修复。这类**跨域**悬空引用，靠"只测被改域"的
  行为测试很难覆盖（test_api_guard 只覆盖了其中一条路径）。
- 静默吞异常 168 → **167**（随拆分收敛）。
- **路由拆分 S4**：抽出 `server/ris_runtime.py`（轮询配置/`RIS_POLL_LOCK`/轮询引擎/守护线程），
  8 个 `/api/v1/ris/*` 端点拆至 `server/routes/route_ris.py`；
  main.py 2171 → **1872 行**（自 S1 起累计 2567 → 1872）。
- **修复 S3 引入的回归：`/api/v1/ris/poll-now` 返回 NameError**。
  S3 用"标记区间"搬代码时连带删掉了 `_RIS_POLL_LOCK` 的定义，而该端点仍引用它；
  更值得警惕的是 **514 个测试 + e2e 全绿都没发现**（异常被包装成业务响应，
  且无测试打该端点）。除随 S4 归位该锁外，新增
  `tests/test_no_dangling_endpoint_names.py`：用 `dis` 的 `LOAD_GLOBAL` 检查**每个已注册端点**
  引用的全局名是否都存在（`co_names` 不可用——含属性名与局部 import，误报爆炸），
  并附 poll-now 回归用例。这类"没人调的端点"是既有测试的盲区。
- **修复 `/api/v1/export/data` 100% 不可用**（此前无测试覆盖）：`db.get_session()` 不存在
  （应为 `SessionLocal()`）、`_json` 仅在别处函数内局部导入、`datetime` 缺少局部导入，
  三处独立缺陷叠加。现已修复并冒烟通过。
- RIS 两模块补降级留痕（单份报告入库/入队失败继续处理但留痕；拉取与手动轮询失败服务端留痕），
  静默吞异常总数 169 → **168**。
- **路由拆分 S3**（screen + ocr，唯一需要真重构的一片）：新增
  `server/ocr_runtime.py` 承载共享运行时（推理锁 `OCR_LOCK`、整屏缓存 `SHOT`、
  识别缓存 `OCR_CACHE`、上传上限、`grab_fullscreen()`、`ocr_config_path()`），
  端点拆至 `server/routes/route_screen.py`（4）与 `route_ocr.py`（3）。
  **必须先抽状态再拆端点**：screen 与 ocr 共用同一把推理锁（RapidOCR 单次峰值约 610MB，
  并发会让低配桌面 OOM），若各模块自持一份锁/缓存，会出现锁不互斥、缓存命中率归零。
  main.py 2428 → **2171 行**。
- **修复"Web 与桌面读写不同 OCR 配置文件"**（回归缺陷）：main.py 里另有一份
  `_ocr_config_path()`（`%APPDATA%/MedicalReportQC` 或 `~/.config/MedicalReportQC`），
  与已统一的 `paths.ocr_config_path()`（`user_data_dir()`）**指向不同文件**，
  但其 docstring 却写着"实现桌面/Web 区域配置互通"。现统一委托 paths（单一来源）。
  副作用：原先因写 `~/.config` 被沙箱拒绝而失败的 `TestRegionsValidation`（3 例）现已通过。
- **抓屏/OCR 失败补服务端留痕**：原 `except Exception: return JSONResponse(503, …)`
  只把错误名返给前端，服务端无日志可查（医生只会说"识别不了"）。
  静默吞异常总数 171 → **169**。
- **路由拆分 S2**：`/api/v1/license/*`（5 端点）迁出至 `server/routes/route_license.py`
  （公开端点——登录/激活本身是闸门流程，要求先登录会死锁）。main.py 2568 → 2428 行。
  顺带把 `license_status_get` 里合并扩展信息的 `except Exception: pass` 改为
  `log_quiet`（按"降级必须留痕"规约）。验证：5 端点冒烟全 200（无效激活码返回
  `ok=false` 而非 500）、全量 pytest 绿、e2e 2/2、OpenAPI 78 路径无重复。
- **修正"静默吞异常"门禁自身的口径缺陷**：新增文件规则原先把 `log_quiet` 也判为回归，
  而 `log_quiet` 恰是本仓文档**推荐**的留痕方式（"新增 except 必须留痕：logger.warning
  或 log_quiet"）→ 按规矩写的新文件反而过不了门禁（拆 S2 时实际踩到）。
  现新增文件规则只看**真静默**（pass/直接 return），与回归判定口径一致，并加反证测试。
- **S2 的取舍（记录在案）**：原计划把 `screen` 一起拆，动手前查依赖发现
  `_OCR_LOCK` 被 `/api/v1/screen/ocr` 与 `/api/v1/ocr/base64` **共用**（防并发推理 OOM），
  且 screen 依赖模块级截图/缓存状态 → 只搬 screen 会制造新的跨文件耦合。
  故调整为 **S3 = screen + ocr**，并抽出 `server/ocr_runtime.py` 存放共享锁与状态。
- **路由拆分 S1**（`docs/ROUTES_SPLIT_PLAN.md` 第一片）：把 7 个端点从 2567 行的
  `server/main.py` 拆到 `server/routes/route_queue.py`（4）与 `route_stats.py`（3），
  并先下沉两个跨域助手：`_scope_user_id` → `server/core.py`、
  `require_license_active` → `server/security.py`（否则路由模块只能反向 import main，
  形成循环依赖）。main.py 保留二者的再导出，既有引用不变。
  验证：全量 pytest 绿、引擎基线 100%/100% 持平、Playwright e2e 2/2、
  OpenAPI 78 条路径无重复。
- **顺带修好"重复路由守卫"本身失效**（门禁空跑）：该守卫原只遍历 `app.routes`，
  但本仓 FastAPI 版本 `include_router()` **不摊平子路由**，而是插入 `_IncludedRouter`
  包装对象（无 `.path`/`.routes`，仅 `original_router`）→ 对"拆分到 routes/ 的端点被重复
  注册"这一**正是它要防的场景完全失明**（实测 8 个端点不可见）。
  修复：递归跟进 `routes` 与 `original_router`；新增**反证测试**确保收集器真能看到
  `include_router` 注册的端点；反向验证（故意重复注册 stats/trend）确认守卫会报错。

### 工程 (Engineering)
- **数据库迁移框架**（`server/migrations.py`）：`schema_migrations` 表 + 编号迁移 +
  **迁移前自动快照** + 失败留痕且不写版本号（下次重试）。此前 schema 变更散落在
  `db.init_db()` 里无条件重跑、**没有任何版本记录**，医院就地升级出问题无法判断库升到第几版。
- **静默吞异常治理**：AST 审计脚本 `scripts/audit_silent_except.py` + 基线
  `scripts/silent_except_baseline.json` + "不得新增"守卫（`tests/test_silent_exceptions.py`），
  支持 `# silent-except-ok: <原因>` 显式豁免（刻意不用 `# noqa:` 前缀以免与 ruff 指令冲突）。
  同时**降级日志自动带异常类型/消息/调用位置**（`src/logger.py::_context`）——
  全仓 71 个降级调用点无需改动即获得可诊断信息。
- **前端 e2e 接入 CI**（`.github/workflows/web-e2e.yml`）：真实拉起 uvicorn + Chromium 点界面。
  此前 Playwright 用例与配置都在仓库里却**从未接进任何 workflow**，这正是本轮 P0 白屏
  能一路合进 main 且全绿的原因；`tests/test_repo_hygiene.py` 现在断言"必须有 workflow 跑
  `playwright test`"。
- **统一自检入口** `scripts/check_all.sh`（pytest + ruff + bundle 同步性 + node 解析 +
  引擎基线；可选 `WITH_E2E=1` / `WITH_COVERAGE=1`）。
- **覆盖率门禁**（`scripts/coverage_gate.py`，基线 60.1%，只判"不得下降"）。
  顺带修掉 `.coveragerc` 里**未闭合的排除正则**——它会让 coverage 直接抛 ConfigError，
  所以 `--cov` 从来没有真正跑起来过。
- **测试隔离**：`tests/conftest.py` 新增全局"库绑定快照/还原"自动夹具与 `temp_db()` 工具，
  并归一化 `QC_DB_OVERRIDE` 与当前 engine 的一致性。此前多个测试模块在 import 时各自改绑
  **全局** engine/环境变量 → 一个模块的改绑会连锁搞挂另外 6 个毫不相干的用例
  （实测 `data_layer_unified`/`health_endpoint`/`queue_ingest_paths`）。
- **语义评测集工具链** `tools/semantic_eval.py`（`template`/`validate`/`score`）：
  把"医生反馈 → 待标注模板 → 校验 → 打分"固化，**拒收银标**（`label_source` 必须为 `human`），
  且研究 A（规则效能）与研究 B（LLM 增量 Δrecall/ΔFP）**分开输出、禁止合并**；
  配套 `docs/EVAL_SET_GUIDE.md`。
- **仓库卫生守卫**（`tests/test_repo_hygiene.py`）：版本号单一来源（`version.py` 与 CHANGELOG/
  RELEASE_CHECKLIST 一致、安装包版本由 CI 注入）、审查报告不得堆在根目录（归档 `docs/reviews/`）、
  `check_all.sh` 语法可用、CI 必须有前端 e2e 闸。
- **交付与准入文档**（本阶段新增）：`docs/COMPLIANCE_GAP_ANALYSIS.md`（法规清单/定性判定/
  等保逐控制点现状/PHI 分级与红线/里程碑/待问询清单）、`docs/CLINICAL_VALIDATION_PLAN.md`
  （回顾性双人盲法 + 仲裁、样本量公式与示例、统计方法、图表清单）、
  `docs/DELIVERY_HARDENING.md` + `deploy/`（nginx/WinSW/systemd/备份脚本模板、上线清单、回滚预案）、
  `docs/PRICING_AND_PACKAGING.md`（分层打包/价格带/报价单模板/红线话术）、
  `docs/ROUTES_SPLIT_PLAN.md`（main.py 89 端点分阶段拆分计划）、
  `docs/OPEN_DECISIONS.md`（**需要人/律师/临床拍板的 10 项待决清单**）。

### 变更 (Changed)
- **samplelib 并轨 ORM**：`src/samplelib.py` 不再自建裸 `sqlite3` 连接与手写
  `CREATE TABLE/ALTER`，统一走 `server/db.SessionLocal` + `models.Sample` ——
  schema 只剩一个真相源，连接池/`BEGIN IMMEDIATE`/`busy_timeout`/WAL 只有一处
  配置；`path=` 显式指定临时库的能力保留（多机合并/导入/测试隔离）。
  `db_path()` 改为直接取 ORM engine 的文件路径，与账号库**必然同库**。
  （保留 sqlite3 的唯一场景：只读外部遗留库文件，如旧 `samples.db`。）
- **删除两套「写了但从不生效」的并行实现**（共 23 个文件，约 3900 行，均可从
  git 历史取回）：① 第二套引擎 `src/engine.py` 门面 + `engine_types/helpers/
  config/ner/meta.py` + `src/rules_*.py`（被「包优先于同名模块」静默架空，
  v4.3.6 却在同时改两份 `rules_typo.py`）；② `server/routes/` 下 10 个从未
  `include_router` 的路由模块 + `server/static_spa.py`（实测 49 处「路径+方法」
  重复注册，后注册者永不生效）。
- **版本号**：`4.3.6` → `4.3.7`
- **OCR 模型移出 Git LFS**：`assets/ocr_models/*.onnx`（约 13MB）改为普通文件
  入库，从根上消灭「没有 git-lfs 的克隆/CI/Docker 构建拿到 131~133 字节指针、
  再把指针打进 exe」这一整类故障。训练权重 `*.safetensors` 仍走 LFS。
  已验证：把 LFS 过滤器替换为 `cat` 后浅克隆，三个模型字节数完全正确。

### 新增 (Added)
- **回归守卫测试**（+67 用例，均为此前完全没有覆盖的路径）：
  - `tests/test_single_implementation.py`：引擎必须命中包、旧模块不得复活、
    `server/routes/` 每个模块必须真被注册、同一路径+方法不得注册两次。
  - `tests/test_data_layer_unified.py`：样本库与 ORM 必须同库、schema 只有一个
    声明、`path=` 往返、统计口径、导入保留 `dept_id`、备份→恢复往返与目标路径。
  - `tests/test_feedback_whitelist_loop.py`：写入学习词后同一报告不再报；
    派生键不落盘；词表缺失可容忍。
  - `tests/test_llm_degrade.py`：LLM 不可用/报错时规则结果照常返回、
    两个端点的契约键恒在（此前 `run_full_qc` 零测试覆盖，而「模型未部署」
    正是默认状态）。
  - `tests/test_feedback_endpoint.py`：从 HTTP 入口提交反馈必须真落库、可导出、
    统计可读；store 在全新库上「用前自愈」。
  - `tests/test_health_endpoint.py`：health 必须报 `db=connected`，且在
    `samples` 表缺失时**必须**报错（证明探针真的在查库）。
- `benchmarks/README.md`：评测口径说明、**首次记录 LLM 基线**，并给出读法与
  下一步。实测（微调 Qwen3-4B LoRA / MLX / `prompt_mode=ft`，200 例）：

  | 链路 | recall | specificity | 耗时 |
  |---|---|---|---|
  | rules | 100.0% | 100.0% | 20s |
  | llm | 9.9% | 100.0% | 479s |

  同 20 例的 `prompt_mode` 对照：`ft` → 18.2% / **100%**；`full` → 0% / **0%**
  （对每份报告都报，含正常报告）——实测证实"必须用 ft、full 会诱导幻觉"。
  9.9% 的解读已写入该文档：本集标签是**规则注入**的确定性错误，测不出 LLM 的
  目标价值（语义级漏报），只反映"与规则的重合度"；下一步应补语义错误标注集。
- `AGENTS.md` 新增 4 节：单一实现约定、数据层约定（含两处刻意保留的裸 sqlite3）、
  Git LFS 约定（onnx 不再进 LFS）、测试隔离。

### 文档 (Docs)
- `ARCHITECTURE.md`：修正引擎/服务端目录树（删掉已删模块）、数据层章节
  （单一 `qc.db`、单一 schema 真相源）、模块职责表中的行数与表名（`audit_log`）。
- `src/llm_config.example.json`：改为**微调产物**的推荐配置
  （`provider=ollama, model=qc-qwen3, prompt_mode=ft`），原先示例指向未微调的
  `qwen2.5:3b` 且缺 `prompt_mode`，照抄会诱导幻觉。

### 测试 (Test)
- 全量 **494 passed / 7 skipped**（本轮累计新增 104 个守卫用例零回归）；ruff 致命规则全绿。
  （受限沙箱下另有 2 项因被禁止写用户目录而失败，属环境限制非缺陷。）

---

## v4.3.6 (2026-09-12)

### 新增 (Added)
- **订单管理** (`server/models.py` + `server/main.py`)：Order SQLAlchemy 模型，支持订单创建/确认/取消/退款，CSV/JSON 导出
- **授权生命周期**：授权取消（`/admin/license/deactivate`）、试用延期（`/admin/license/extend`）、试用告警（7/3/1 天阈值）
- **错误报告系统** (`src/error_reporter.py`)：匿名本地 JSONL 日志，数据脱敏（去除患者标识），管理端查看/导出
- **用户反馈** (`/api/v1/user-feedback`)：应用内反馈提交（问题/建议/咨询），写入本地日志
- **全量数据导出** (`/api/v1/export/data`)：样本+队列+设置 JSON 导出，供数据迁移
- **版本信息 API** (`/api/v1/version`)：返回当前版本号和软件名称
- **变更日志 API** (`/api/v1/changelog`)：服务端解析 CHANGELOG.md，按版本返回条目
- **前端反馈模态**：顶部栏 💬 按钮，反馈类型选择 + 详细描述 + 联系方式
- **前端版本/变更日志展示**：设置页版本信息区域，动态加载当前版本变更日志
- **授权续费提示**：设置页授权区域新增续费联系方式和试用告警显示
- **法律文书**：隐私政策、服务条款、数据安全白皮书、用户指南、版本生命周期策略

### 变更 (Changed)
- **授权状态 API**：`/api/v1/license/status` 合并扩展信息（试用告警、到期日期、授权类型、座位数）
- **版本号**：`4.3.5` → `4.3.6`
- **侧边栏版本显示**：静态 v1.0 → 动态加载当前版本号

### 环境变量新增
- `QC_ERROR_REPORT_ENABLED`：本地错误报告开关（仅写本地 JSONL，未实现远程上传）
- `QC_ERROR_REPORT_URL`：保留读取但**从未实现上传**；设置了也不会发数据，
  `get_stats()` 会如实返回 `remote_upload: not_implemented`

### 测试 (Test)
- 全项目 399 收集 / 389 通过 / 10 跳过，ruff 致命规则全绿

---

## v4.3.5 (2026-09-12)

### 新增 (Added)
- **结构化日志模块** (`src/logger.py`)：替代全项目 log_quiet 静默模式，以 WARNING 级别输出结构化 JSON 上下文，70+ 调用点自动升级
- **数据库自动备份** (`src/backup.py`)：SQLite VACUUM INTO 在线备份 + 7/30/90 天轮转 + 后台调度器 + API 端点（status/run/restore）
- **离线更新通道**：`QC_UPDATE_LOCAL_DIR` 环境变量支持从共享盘/U盘读取更新包，跳过 GitHub 下载
- **浮动授权模型** (`src/license_utils.py`)：科室多机部署，按座位数计费，心跳共享目录控制并发
- **运维手册** (`DEPLOYMENT.md`)：多机部署、浮动授权、离线更新、备份恢复、集中审计、健康监控全流程指南
- **审计日志批量导出**：`/api/v1/admin/audit-logs/export` 支持 JSON/CSV 格式，多机合并归档
- **授权状态 API**：`/api/v1/admin/license/status` 查询单机/浮动授权、座位数使用详情

### 变更 (Changed)
- **健康检查增强**：`/api/v1/health` 新增 DB 连通性、磁盘空间、会话数、授权状态、初始化告警
- **log_quiet 静默升级**：DEBUG → WARNING 级别，结构化 JSON 上下文（where/ts/platform/python/frozen）
- **激活码验证**：浮动模式下签名对象从机器指纹改为部门标识

### 环境变量新增
- `QC_BACKUP_ENABLED` / `QC_BACKUP_INTERVAL_DAYS` / `QC_BACKUP_KEEP_DAYS` / `QC_BACKUP_DIR`
- `QC_UPDATE_LOCAL_DIR`
- `QC_FLOATING_LICENSE` / `QC_FLOATING_SEATS` / `QC_FLOATING_DEPT_ID` / `QC_FLOATING_HEARTBEAT_DIR`

### 测试 (Test)
- 全项目 399 收集 / 389 通过 / 10 跳过，ruff 致命规则全绿

---

## v4.3.4 (2026-09-10)

### 修复 (Fixed)
- **前端加载修复**：ES 模块 → 经典脚本 bundle（app.bundle.js），消除 file:// 模式下 CORS 拦截导致闸门函数无法加载的问题
- **file:// 双协议兼容**：index.html 资源路径改为相对路径（css/style.css、js/app.bundle.js），
  直接双击 HTML 或经 HTTP 服务器访问均正常；server/main.py SPA 兜底路由增加根级静态文件解析（防路径穿越）
- **非本机监听安全强化**：`0.0.0.0` 等非本机地址未设 `QC_API_SECRET` 时阻止启动（`SystemExit`），本机回环保持桌面端零配置兼容

### 变更 (Changed)
- **鉴权模块抽离**：`server/security.py` 独立模块（`_load_or_create_secret` / `make_token` / `verify_token` / `require_emp` / `_require_secret_for_network_host` 等），`server/main.py` 精简 152 行
- **全项目无用导入清理**（ruff F401 / F821 全绿）：`main.py` / `deps.py` / `engine.py` / `llm_engine.py` / `static_spa.py` / `test_ocr_fix.py` / 全部 `route_*` 统一瘦身
- **密码策略强化**：最少 8 位 + 字母数字组合 + 弱密码黑名单（zxcvbn 校验）
- **登录锁定机制**：IP 维度 → 工号维度锁定，失败次数过多返回明确错误信息
- **审计日志页**：新增管理员可见的操作审计页面，支持按操作类型/工号/时间筛选
- **患者信息栏**：所有框统一大小排成一行（CSS grid repeat(6, 1fr)）
- **README 环境变量说明更新**：明确非本机部署必须显式配置 `QC_API_SECRET`

### 测试 (Test)
- **新增 `TestNetworkHostSecretPolicy`**：3 用例覆盖本机允许 / 非本机拒绝 / 非本机允许

## v4.3.3 (2026-09-09)

### 修复 (Fixed)
- **前端模块化拆分**：3410 行单文件 app.js → 10 个 ES 模块 + 入口，消除重复定义，解决跨模块状态共享（ACTIVE_QUEUE_ID / LICENSE_STATUS / APP_SETTINGS）
- **安全增强**：登录限流（IP 维度 5 次/5 分钟 → 15 分钟锁定）、审计日志（21 个敏感端点全覆盖，SQLite 持久化）、CORS 白名单（禁通配）、推送 API Key 恒定时间比较
- **引擎拆分**：单文件 2784 行 → 5 Mixin + 4 基础设施模块（types/helpers/NER/config），对外 API 完全兼容
- **反馈闭环**：R19 误报/漏报 → 人工审核 → whitelist_delta 词表闭环
- **CI 阻断闸**：pythonnet PE 头验证 / SQLAlchemy 打包检查 / exe 真实启动探测 health 端点 / 自动更新 E2E 测试
- **Ruff + pip-audit**：致命规则（F821/F401/F811/F822）接入 CI，pip-audit 依赖 CVE 扫描
- **词表外部化**：5 个 JSON 词表文件 + rules_config.json，规则变更不改代码
- **路径统一**：src/paths.py 统一资源解析（frozen 双模式：_MEIPASS / exe 目录）
- **登录闸门**：自助注册（强制 doctor 角色）/ 登录页改密 / 授权激活（Ed25519 离线）
- **PACS 推送**：JSON/XML 双格式 + X-API-Key 鉴权 + 字段化推送对接
- **UI 对齐**：Be.Healthy 医疗 SaaS 风格，暗色模式，键盘快捷键（全局 pynput + 应用内可重绑）
- **依赖锁定**：constraints.txt 锁定核心栈版本，杜绝 CI 漂移

---

## v4.3.0 (2026-08-18)

### 新增 (Added)
- Node 24 迁移：所有 GitHub Actions 升级到 Node 24 版本
- LLM 语义质控子系统：Qwen 系列 / 通义千问 API 兼容 + 本地 ollama / llama.cpp
- LLM v2 prompt 鲁棒性数据集 + FT prompt 模式 + 本地 LoRA v2 adapter
- R24/R25 规则增强
- Windows 打包路径修复、快捷键降级统一

### 修复 (Fixed)
- Git LFS 管理模型权重（*.safetensors）
- httpx 依赖声明修复（starlette 新版本 TestClient 导致 pytest 收集失败）
- CI pytest 失败输出转为 error annotations + 日志 artifact 上传

---

## v4.2.0 (2026-08-01)

### 新增 (Added)
- 回归评测基准固化
- 川蓉德政策补贴地图入库
- LLM 模型部署文档 DEPLOYMENT.md

### 修复 (Fixed)
- 锁定核心依赖版本（constraints.txt）

---

## v4.1.0 (2026-07-15)

### 新增 (Added)
- CI 门禁：pytest 全量阻断 + build + launch-test + test-update
- OCR 测试字体跨平台回退链（修复 Windows runner 缺 macOS 字体）

### 修复 (Fixed)
- CI 单字段变化检测测试改用高对比渲染

---

## v4.0.0 (2026-07-01)

### 重大变更 (Changed)
- **引擎重构**：单文件 2784 行 → 包结构（engine_types / engine_helpers / engine_ner / engine_config / engine_meta / rules_meta / rules_typo / rules_template / rules_region / rules_lesion）
- **可观测性改造**：samplelib 导出拆分 + SQL 白名单注释
- **反馈闭环 P1-4**：医生反馈回流 → 本机库 → 增量精调
- **schemas 修复**：__all__ 补 FeedbackReq，修复 star 导入下 CI 收集失败
- **engine 子模块静态导入链**：诊断包纳入 feedback.db

---

## v3.0.0 (2026-06-01)

### 重大变更 (Changed)
- **Web 化**：从 Tkinter 桌面版迁移到 FastAPI + SPA（web/static/）+ pywebview 桌面壳
- **多用户**：SQLAlchemy 多用户/科室自托管（users / departments / samples / queue / settings）
- **RIS/PACS 集成**：推送接收 + 轮询 + 数据库直连三种模式
- **OCR**：离线中文 OCR（RapidOCR + ONNX，模型内嵌 assets）
- **自动更新**：macOS 源码 tarball + Windows 便携 exe 双平台

---

## v2.0.0 (2026-05-01)

### 新增 (Added)
- 反馈审核系统（pending → reviewed → whitelist_delta）
- 样本导出多格式（PDF / Word / CSV / JSON）
- 评分系统（四维评分：准确性 / 完整性 / 规范性 / 及时性）

---

## v1.0.0 (2026-04-01)

### 初始版本
- 规则引擎基础框架（R1-R7）
- Tkinter 桌面界面
- SQLite 样本库
- 离线运行（零外部依赖）

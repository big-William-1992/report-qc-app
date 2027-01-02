# 星衍放射质控软件

> 面向放射科医生的影像报告智能质控助手：粘贴即查、复制即控、后台快捷键一键质控、离线 OCR 自动回填、按错误严重度红/橙/蓝高亮、样本沉淀、科室报表、责任到人。

> ⚠️ **定位与免责（2026-09-30）**：本软件为**实验性质**的报告质量**辅助核查**工具，
> 用于技术验证/科研/教学；**非医疗器械，不提供诊断结论、不替代医师判断、不得用于临床诊断**。
> 若要在真实临床工作流中正式使用，必须**重新评估监管定性**并完成相应注册/测评
> （见 [docs/DISCLAIMER.md](docs/DISCLAIMER.md) 与 [docs/OPEN_DECISIONS.md](docs/OPEN_DECISIONS.md) D1）。
> 默认配置下报告数据**仅存本机 / 院内内网**；联网行为（RIS/PACS 直连、浮动授权心跳、
> 自动更新、可选的云端 LLM）已在免责声明中逐条列明。
>
> 📄 **许可**：非商业用途（科研/教学/个人/非营利与公共机构）按
> [PolyForm Noncommercial License 1.0.0](LICENSE) **免费**使用；
> **商业用途（含医院/企业诊疗或经营活动）需取得商业许可**（年费订阅即商业许可）。
> 2026-09-30 及更早版本为 MIT（存档 [LICENSE-MIT](LICENSE-MIT)，对已发布版本永久有效），
> 变更记录见 [LICENSE-HISTORY.md](LICENSE-HISTORY.md)。

---

## 文档导航

| 文档 | 说明 |
|------|------|
| [PRD.md](PRD.md) | 产品需求文档——功能规格、用户故事、验收标准 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 系统架构设计——组件设计、API 设计、部署架构 |
| [DEVELOPMENT_GUIDE.md](DEVELOPMENT_GUIDE.md) | 开发指南——环境搭建、编码规范、Git 工作流 |
| [TESTING_STRATEGY.md](TESTING_STRATEGY.md) | 测试策略——测试分层、CI 门禁、覆盖范围 |
| [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) | 发布清单——发布流程、验证步骤、回滚方案 |
| [USER_GUIDE.md](USER_GUIDE.md) | 用户指南——面向放射科医生的操作手册 |
| [CHANGELOG.md](CHANGELOG.md) | 变更日志——版本历史 |
| [LICENSE](LICENSE) / [NOTICE.md](NOTICE.md) | 许可条款（PolyForm Noncommercial 1.0.0）与 Required Notice、第三方组件清单 |
| [LICENSE-HISTORY.md](LICENSE-HISTORY.md) / [LICENSE-MIT](LICENSE-MIT) | 许可变更分界与旧 MIT 文本存档 |
| [DEPLOYMENT.md](DEPLOYMENT.md) | 部署指南——多机部署、浮动授权、离线更新 |
| [docs/LLM_MODEL_DEPLOYMENT.md](docs/LLM_MODEL_DEPLOYMENT.md) | LLM 语义质控模型部署——Ollama/MLX/云端三形态、`prompt_mode` 参数 |
| [DATA_SECURITY.md](DATA_SECURITY.md) | 数据安全白皮书——架构安全、加密、备份 |
| [PRIVACY_POLICY.md](PRIVACY_POLICY.md) | 隐私政策——PIPL 合规 |
| [TERMS_OF_SERVICE.md](TERMS_OF_SERVICE.md) | 服务条款——¥59/年定价、退款政策 |
| [VERSION_LIFECYCLE.md](VERSION_LIFECYCLE.md) | 版本生命周期——支持策略 |
| [docs/接口文档_HTTP_REST.md](docs/接口文档_HTTP_REST.md) | HTTP REST 接口规范 |
| [docs/接口文档_程序化API.md](docs/接口文档_程序化API.md) | 程序化 API 调用规范 |
| [docs/INSTALL.md](docs/INSTALL.md) | 安装与权限配置 |
| [docs/ACTIVATION.md](docs/ACTIVATION.md) | 授权、试用期与激活码流程 |
| [AGENTS.md](AGENTS.md) | **给 AI/新人的硬约定**（前端经典脚本、单一实现、数据层、迁移、测试隔离、门禁） |
| [docs/OPEN_DECISIONS.md](docs/OPEN_DECISIONS.md) | **待决策清单**（D1 已定实验性质；许可模式/定价/等保/备份加密等 9 项待定） |
| [docs/LICENSE_OPTIONS.md](docs/LICENSE_OPTIONS.md) | **许可模式选择（D2）**：MIT 与订阅制的冲突事实、后果、4 个选项与建议 |
| [docs/DISCLAIMER.md](docs/DISCLAIMER.md) | 免责声明与合规说明（与 README 口径一致） |
| [docs/COMPLIANCE_GAP_ANALYSIS.md](docs/COMPLIANCE_GAP_ANALYSIS.md) | 合规差距分析——法规清单、定性判定、等保逐控制点、PHI 分级、里程碑 |
| [docs/COMPLIANCE.md](docs/COMPLIANCE.md) | **等保与合规说明（交给院方安全科）**——保留期清理、自动锁定、责任到人、数据不出口、审计、备份、签名更新的逐条口径 |
| [docs/CLINICAL_VALIDATION_PLAN.md](docs/CLINICAL_VALIDATION_PLAN.md) | 临床验证方案——双人盲法+仲裁、样本量、统计方法、图表清单 |
| [docs/EVAL_SET_GUIDE.md](docs/EVAL_SET_GUIDE.md) | 语义评测集标注与打分指南（研究 A/B 分开，拒收银标） |
| [docs/DELIVERY_HARDENING.md](docs/DELIVERY_HARDENING.md) | 交付硬化——反代/TLS/服务化/备份灾备/离线签名/上线清单/**现场排查手册** |
| [docs/PRICING_AND_PACKAGING.md](docs/PRICING_AND_PACKAGING.md) | 定价与打包建议——分层套餐、价格带、报价单模板、红线话术 |
| [docs/SERVICE_AND_ORDER_AGREEMENT.md](docs/SERVICE_AND_ORDER_AGREEMENT.md) | **服务与订购协议（拟稿，待律师定稿）**——纯服务口径（软件免费、只卖服务）+ 待确认清单 |
| [docs/ORDER_FORM_TEMPLATE.md](docs/ORDER_FORM_TEMPLATE.md) | 服务订购单/报价单模板（附件 A 服务规格表），报价只换表不动法律文本 |
| [docs/ROUTES_SPLIT_PLAN.md](docs/ROUTES_SPLIT_PLAN.md) | `server/main.py` 拆分计划（89 端点的分阶段方案与验收条件） |
| [docs/reviews/](docs/reviews/) | 历史审查/修复报告归档（活文档见上表，历史报告放这里） |

---

## 一、系统简介

本系统基于 **中文放射报告 NER（命名实体识别）+ 解剖部位知识图谱 + 规则引擎**，对影像报告正文做自动化质量控制，覆盖 **性别矛盾、左右混淆、评分缺失、单位错误、描述-结论矛盾、部位不符、内部矛盾、同音错别字、自定义互斥冲突、模板合规、信息框-正文矛盾、前后文/上下文逻辑错误、逐部位精确比对（描述↔结论同部位正常/异常矛盾）、建议强度矛盾、时序方向矛盾、危急值提示（脑出血/气胸/主动脉夹层/肺栓塞等），以及标准规范类（程度用词/强化描述/空泛建议/对比时间/结论排序/可能性诊断数/肿瘤分期/所见段诊断术语）、指南类（增强描述/尺寸一致/格式/术后部位/RADS 分类与处置/重复文本/肺结节随访）** 等（规则族 R1–R47，每条带标准/文献「依据」）。

核心能力：

- **三步即用**：粘贴报告 → 一键质控 → 红/橙/蓝高亮定位问题
- **后台全局快捷键一键质控**：焦点在 PACS / 其他窗口时，按快捷键即可触发质控
- **本地 OCR 屏幕区域监控**：对 PACS 患者信息栏 / 报告区域截图，本地 RapidOCR 识别并回填，OCR 模型不出本机
- **按严重度高亮**：红 = 严重、橙 = 警告、蓝 = 提示，结果列表按严重度排序并附图例
- **剪贴板实时监听**：复制即质控，命中问题弹窗提醒，听写误写及时拦截
- **自动修正预览**：同音错别字逐条确认后再回填，矛盾类问题只提示不改写
- **账号系统**：工号 + 密码登录，质控责任到人
- **样本库与驾驶舱**：错误沉淀、趋势统计、一键导出科室质控报表
- **可配置规则**：错别字词典、互斥冲突、忽略名单、模板规范均可维护
- **RIS 直连（可选）**：院内内网连接 PACS/RIS，批量拉取报告质控入库
- **隐私优先**：所有数据仅存本机 SQLite，**默认不上传患者数据**（更新检查与可选云端 LLM 两条网络行为见 [docs/COMPLIANCE.md](docs/COMPLIANCE.md) §4.1）

---

## 二、快速开始

> 📦 完整安装与权限配置见 [docs/INSTALL.md](docs/INSTALL.md)；授权、试用期与激活码流程见 [docs/ACTIVATION.md](docs/ACTIVATION.md)。

### 运行环境

- Python 3.10+（macOS 建议 3.11+）
- 桌面操作系统：macOS / Windows 11

### 安装与启动

**macOS（推荐）**
```bash
cd report_qc_app
pip install -r requirements.txt
python3 desktop_app.py
```

**Windows（推荐双击启动器）**
1. 安装 Python 3.10+，勾选 "Add python.exe to PATH"
2. 双击 `启动星衍质控.bat` —— 自动创建 `.venv` 并安装依赖
3. 若窗口打不开，安装 Edge WebView2 运行时

**Windows 打包成 exe**
- 详见 `build/` 目录：双击 `build_windows.bat`
- 或通过 GitHub Actions 自动构建（`.github/workflows/build-windows.yml`）

> **macOS 权限**：首次使用剪贴板监听或后台快捷键时，请在「系统设置 → 隐私与安全性 → 辅助功能 / 自动化」中授权。

---

## 三、界面与功能

程序主界面为三页签结构：**📋 报告质控 · 📊 质控驾驶舱 · 🔗 RIS 直连**。

### 3.1 报告质控页

| 区域 | 说明 |
|------|------|
| 报告文本区 | 粘贴或导入报告 |
| 元信息栏 | 性别 / 年龄 / 检查部位 / 申请部位 / 侧别 |
| 质控结果区 | 按严重度排序，正文红/橙/蓝高亮 |
| 评分依据区 | 逐项扣分明细 |
| 监听捕获记录 | 审计面板 |

**核心操作**：
- **▶ 运行质控**：对当前文本跑完整规则
- **📋 监听剪贴板**：开启后每 1 秒轮询，复制 ≥15 字自动质控
- **⌨️ 后台快捷键**：焦点在 PACS 时也能触发（需 pynput + 系统权限）
- **🖥 OCR 屏幕监控**：框选 PACS 区域，本地 RapidOCR 识别回填
- **✏️ 自动修正**：同音错别字预览确认后再回填
- **💾 存入样本库**：将报告与质控结果存档（可选脱敏）

### 3.2 质控驾驶舱页

- 错误类型分布饼图 + 每日趋势折线图
- 样本库列表：双击查看完整报告与质控结果
- 导出质控报表：CSV（UTF-8-BOM，Excel 中文不乱码）
- 入库时脱敏（去除患者姓名）

### 3.3 RIS 直连页

- 配置数据库连接（SQL Server / Oracle / MySQL / PostgreSQL）
- 填写拉取 SQL（须返回 `report_text` 列）
- 批量拉取报告质控入库
- 配置保存在本机 `assets/ris_config.json`

### 3.4 账号系统

- 工号 + 密码登录（PBKDF2 600k 迭代）
- 首次启动引导创建管理员
- 添加用户：用户管理页「添加用户」（工号/姓名/角色/科室/初始密码默认 `12345`），创建后可逐人改角色、调科室、重置密码、停用/启用
- 密码策略：最少 8 位 + 字母数字组合 + 弱密码黑名单；**默认密码 `12345`**（新建/重置/改密可直接使用，正式使用前请到「用户管理」改掉）
- 登录锁定：失败 5 次锁定 15 分钟
- 审计日志：21 个敏感端点全覆盖

---

## 四、规则引擎详解

| 规则 | 名称 | 严重度 | 严重度权重 |
|------|------|--------|-----------|
| **R1** | 性别矛盾 | 高 | −30 |
| **R2** | 左右侧混淆 | 高 | −30 |
| **R3** | 评分标准缺失 | 中 | −15 |
| **R4** | 计量单位问题（含单位混用/小数位/疑似误写） | 低 | −5 |
| **R5** | 描述-结论矛盾 | 中 | −15 |
| **R6** | 登记部位不符 | 高 | −30 |
| **R8** | 同音错别字 | 中 | −15 |
| **R9** | 自定义互斥冲突 | 中 | −15 |
| **R10** | 模板合规 | 低 | −5 |
| **R12** | 句子前后文 | 高/中 | −30/−15 |
| **R14** | 前后文（跨段） | 高/中 | −30/−15 |
| **R15** | 上下文（段内） | 高/中 | −30/−15 |
| **R16** | 随访时限缺失（可选，默认关） | 低 | −5 |
| **R17** | 逐部位精确比对 | 高 | −30 |
| **R18** | 检查完整性 | 中 | −15 |
| **R19** | 形近字/读音候选 | 低 | −5 |
| **R21** | 性别-检查部位联动 | 高 | −30 |
| **R22** | 术语/尺寸/单位一致性（缺尺寸/单径并入 R22-SIZE-MISSING，默认关） | 中/低 | −15/−5 |
| **R23** | 繁体字检测 | 低 | −5 |
| **R24** | 建议强度矛盾 | 高 | −30 |
| **R25** | 时序方向矛盾 | 中 | −15 |
| **R26** | 危急值提示（脑出血/气胸/夹层/肺栓塞等） | 高 | −30 |
| **R27** | 密度/信号描述不规范（五档分度；缺参照，默认关子开关） | 低 | −5 |
| **R28** | 强化描述不规范（模糊强化词 / 增强缺强化描述，含原 R35） | 低 | −5 |
| **R29** | 建议空泛（「建议结合临床」） | 低 | −5 |
| **R30** | 对比时间缺失（提及较前/既往未写日期） | 低 | −5 |
| **R31** | 结论排序不当（阴性条目排在阳性结论之前） | 低 | −5 |
| **R32** | 可能性诊断过多（同一病灶 > 3 个） | 低 | −5 |
| **R33** | 肿瘤未分期（恶性肿瘤未给影像学分期） | 低 | −5 |
| **R34** | 所见段写诊断术语 | 低 | −5 |
| **R36** | 结论-所见尺寸不一致 | 低 | −5 |
| **R38** | 文本格式（重复标点/括号/重复句段，含原 R46） | 低 | −5 |
| **R39** | 术后改变未写部位 | 低 | −5 |
| **R40** | 缺临床资料（默认关） | 低 | −5 |
| **R41** | 检查技术描述过简 | 低 | −5 |
| **R44** | RADS 规范（阳性缺分级 / 分类与处置随访不一致） | 低 | −5 |
| **R47** | 肺结节随访间隔与 Fleischner 2017 不符（默认关） | 低 | −5 |

> 2027-01-02 两轮规则合并：原 `R22-UNIT`/`R37` → `R4-UNIT`；`R35` → `R28-ENHANCEMENT`；
> `R42` → `R22-SIZE-MISSING`；`R46` → `R38-FORMAT`；`R22-QUAL` → `R22-SIZE`；
> `R27-DEGREE-WORD` + `R43` → `R27-DENSITY`；`R44-RADS-MISSING` + `R45-RADS-ACTION` → `R44-RADS`。
> 合并后共 40 条规则号（R1–R47 区间）。

> 详细规则逻辑见 [PRD.md](PRD.md) §5 规则引擎规格；R27–R47 与全部规则的依据/来源见
> [docs/质控规则来源与证据.md](docs/质控规则来源与证据.md)。
> 每条发现都带「依据」字段（如 `DB11/T 2505—2025 7.5.4(c)`），在质控结果卡片、规则维护页
> 与 Word/PDF 报告单中显示。R27–R47 可用 `rules_config.json` 的 `enable_standard_rules`
> 总开关关闭，词表在 `standard_terms` 中可增删（默认来源：北京市地标 DB11/T 2505—2025、
> 国家卫健委 2024 质控指标、RCR 2025、Sci Rep 2026、ACR RADS 词典、Lung-RADS v2022、
> Fleischner 2017）。默认关的单条开关：`enable_r40_clinical_info`、`enable_r42_single_diameter`
> （原 R42 单径，输出 R22-SIZE-MISSING）、`enable_r43_density_ref`（原 R43 缺参照，输出 R27-DENSITY）、
> `enable_r47_fleischner`。

**严重度权重**：高 = −30，中 = −15，低 = −5。UI 配色：红 = 严重 / 橙 = 警告 / 蓝 = 提示。

**否定语境防误报**：阳性征匹配对「未见 / 未见明显 / 无 / 不伴…」等否定前缀后的词不计入异常。

---

## 五、评分说明

四个维度：**准确性 / 完整性 / 规范性 / 及时性**。

- **准确性**：100 − Σ(严重度权重)，最低 0
- **完整性**：缺 R3 评分标准 → 80，否则 100
- **规范性**：存在问题 → 90，否则 100
- **及时性**：固定 100（预留维度）

---

## 六、配置文件

| 文件 | 说明 |
|------|------|
| `assets/rules_config.json` | 用户可维护规则（错别字/互斥/忽略/模板/规范词表 `standard_terms`、`enable_standard_rules`） |
| `assets/ris_config.json` | RIS 连接配置 |
| `assets/accounts.db` | 账号库（工号 + 密码哈希） |
| `assets/ocr_models/` | RapidOCR 模型权重 |
| `assets/lexicons/` | 词表 JSON（5 个外部化词表） |

---

## 七、数据安全与隐私

- 所有报告、样本、配置、账号**仅存于本机**，**不发起任何网络上传**
- 「入库时脱敏」可去除患者姓名后再入库
- RIS 直连仅连接院内内网数据库，凭据存本机
- OCR 为本地推理，**截图不出本机**
- 错误报告自动脱敏（去除患者标识）
- 审计日志记录 21 个敏感端点操作

详见 [DATA_SECURITY.md](DATA_SECURITY.md) 和 [PRIVACY_POLICY.md](PRIVACY_POLICY.md)。

---

## 八、接口文档

仓库 `docs/` 提供两类接口规范：

- **[docs/接口文档_程序化API.md](docs/接口文档_程序化API.md)**：核心模块程序化调用
- **[docs/接口文档_HTTP_REST.md](docs/接口文档_HTTP_REST.md)**：HTTP / REST 接口规范

完整 API 设计见 [ARCHITECTURE.md](ARCHITECTURE.md) §3。

---

## 九、常见问题

**Q1：监听功能好像没启动？**
- 检查状态栏是否显示「● 监听中」
- macOS 需在系统设置允许终端/Python 访问剪贴板
- 确保复制内容 ≥15 字

**Q2：后台快捷键在 PACS 里按了没反应？**
- Windows：已用系统级热键，焦点在 PACS 也能触发
- macOS/Linux：需 `pip install pynput` + 系统辅助功能授权
- 检查左侧导航「快捷键设置」页是否已配置：点「重绑」后按下新组合键（Esc 取消），点「保存快捷键」后即时生效，后台热键同步更新
- macOS 未授权时，「快捷键设置」页顶部会显示黄色提示条给出授权路径：到「系统设置 → 隐私与安全性 → 辅助功能 / 输入监控」勾选启动本软件的「终端」（或 Python），然后重启软件。窗口聚焦时的快捷键不受影响

**Q3：OCR 屏幕监控识别不准？**
- 确认已 `pip install -r requirements.txt`
- 框选区域需包含清晰文字
- 内置变化检测：区域内容未变会跳过

**Q4：自动修正把对的词改错了？**
- 自动修正只改 R8 同音错别字，且**先预览确认**
- 矛盾类绝不自动改
- 点弹窗「忽略」或「写入永久忽略规则」固化

**Q5：导出的报表中文乱码？**
- 报表为 UTF-8-BOM 编码，用 Excel 直接打开正常

**Q6：忘记账号密码？**
- 重置本地 `assets/accounts.db`，首次启动重新创建管理员

---

## 十、技术架构

> 完整架构设计见 [ARCHITECTURE.md](ARCHITECTURE.md)。

```
┌─────────────────────────────────────────────────────────┐
│  SPA 前端 (web/static/)                                 │
│  index.html + app.bundle.js + style.css                  │
├─────────────────────────────────────────────────────────┤
│  FastAPI 后端 (server/main.py)                           │
│  /api/v1/* REST 接口 + 静态文件托管                       │
├─────────────────────────────────────────────────────────┤
│  核心引擎 (src/)                                         │
│  NER + 知识图谱 + 规则引擎 + 评分                          │
├─────────────────────────────────────────────────────────┤
│  数据层 (SQLAlchemy + SQLite)                            │
│  users / departments / samples / queue / settings / order│
└─────────────────────────────────────────────────────────┘
         ↕ pywebview 桌面壳 (desktop_app.py)
```

### 环境变量

| 变量 | 默认 | 说明 |
|------|------|------|
| `QC_API_SECRET` | 本机自动生成 | HMAC 密钥；非本机监听必须设置 |
| `QC_PORT` | 8000 | 服务端口 |
| `QC_HOST` | 127.0.0.1 | 监听地址 |
| `QC_APPDATA` | 平台默认 | 数据目录覆盖 |
| `DATABASE_URL` | sqlite://assets/qc.db | SQLAlchemy 连接串 |
| `QC_BACKUP_ENABLED` | true | 自动备份 |
| `QC_UPDATE_LOCAL_DIR` | 空 | 离线更新目录 |
| `QC_FLOATING_LICENSE` | false | 浮动授权模式 |
| `QC_ERROR_REPORT_ENABLED` | true | 错误报告 |

完整列表见 [ARCHITECTURE.md](ARCHITECTURE.md) §4.3。

---

## 十一、版本与更新

- **当前版本**：v4.7.0（2027-01-02）
- **变更日志**：详见 [CHANGELOG.md](CHANGELOG.md)
- **版本支持**：详见 [VERSION_LIFECYCLE.md](VERSION_LIFECYCLE.md)

### 发布流程

> 完整发布清单见 [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md)。

```
准备 → 验证 → 打包 → 分发 → 验证 → 归档
```

---

## 十二、开发

> 完整开发指南见 [DEVELOPMENT_GUIDE.md](DEVELOPMENT_GUIDE.md)。

### 快速开发

```bash
# 安装依赖
pip install -r requirements.txt -c constraints.txt

# 启动开发服务
uvicorn server.main:app --port 8000 --reload

# 运行测试
python -m pytest -q

# 代码检查
ruff check --select E9,F63,F7,F821,F822,F811,F401,F702,B018 src/ server/
```

### 测试策略

> 完整测试策略见 [TESTING_STRATEGY.md](TESTING_STRATEGY.md)。

- 单元测试：645 通过 / 11 跳过（pytest）
- E2E 测试：Playwright
- CI 门禁：pytest 全量 + ruff 致命规则

# 等保与合规说明 · v4.6.0

> **用途**：交付医院（信息科 / 安全科 / 医务科）审阅。
> 版本：v4.6.0 · 更新日期：2026-12-27
> 所有条目均以代码为准（含文件路径），可逐条核对。
>
> 配套文档：`DELIVERY_HARDENING.md`（部署/备份/回滚）、`ACTIVATION.md`（发卡）、
> `PRIVACY_POLICY.md` / `TERMS_OF_SERVICE.md`（法务）。

---

## 0. 一句话结论

本软件为**单机部署的桌面应用 + 本地 HTTP 服务**（FastAPI + pywebview 同进程），
数据默认全部落本院磁盘。**默认配置下（`QC_ENGINE=rule`）不发送任何患者数据到院外。**

**出公网的通道共 2 条，均可关闭**，且**没有一条是默认开启的患者数据传输**
（另有 3 条只在院内网络内的通信，见 §4.1.2）：

| # | 通道 | 默认 | 发出去的内容 | 关闭方式 |
|---|---|---|---|---|
| 1 | 更新检查（`api.github.com`） | **开启** | 仅 User-Agent 与仓库路径；**不含任何患者数据** | 设 `QC_UPDATE_LOCAL_DIR` 走离线更新，或断网（失败静默） |
| 2 | 云端 LLM（默认 `dashscope.aliyuncs.com`） | **关闭** | ⚠️ **患者姓名/性别/年龄 + 完整报告正文** | 两套栈要分别确认关闭：栈 A 不设 `QC_ENGINE=api`；栈 B 不放 `src/llm_config.json`（详见 §4.1.1） |

> ⚠️ **本节初版（2026-12-15 上午）曾写「无任何外联网通道」，那是错的。**
> 实际存在上述两类通道，其中云端 LLM 会把报告正文连同患者姓名发往院外。
> 已按代码事实更正 —— 这类声明必须能被 `grep` 验证，不能凭印象写。
>
> 同日后续核查又发现：云端 LLM 有**两套互相独立的配置栈**（环境变量 / `llm_config.json`），
> 初版只写了前者。只查 `QC_ENGINE` 会漏掉 `/qc/llm`、`/qc/full` 两个端点。

**部署到医院的硬性要求**：

| 项 | 要求 | 验收方式 |
|---|---|---|
| `QC_ENGINE` | 必须保持 `rule`（默认）或 `local`（院内 ollama）。云端 LLM 涉及患者数据出境，须单独过伦理与安全审批。 | 环境变量中 `QC_ENGINE` 为 `rule`/`local`，且 `QC_LLM_API_KEY` 为空 |
| `.env` 文件 | **不应存在**。它改不动 `QC_ENGINE`（`deps.py` 在 import 时就定死了），但能改写 `QC_LLM_API_KEY` / `QC_LLM_BASE_URL` —— 一旦云端模式已开，就能把数据改道到任意服务器（§4.1.1）。 | 安装目录与启动工作目录均无 `.env` |
| `src/llm_config.json` | 必须**不存在**（这是另一套 LLM 栈的配置入口，见 §4.1.1 栈 B）。 | 安装目录 `src/` 下无此文件；它会被打进 exe，所以**构建机上也不能有** |
| 更新检查 | 默认开启，但**不含患者数据**。若院方要求零外联，须设 `QC_UPDATE_LOCAL_DIR`（离线目录）或防火墙阻断 `api.github.com`。 | 断网启动软件，确认质控/保存/查询功能不受影响 |
| RIS 轮询 | 默认 `enabled=False`。若开启，必须同时确认 `QC_ENGINE` 为 `rule`/`local` —— 两者同时开启即构成报告正文自动外发（见 §4.1.1）。 | 查 `<用户数据目录>/ris_poll.json` 的 `enabled` 与 `auto_qc` |
| PACS 推送 | 由 PACS 侧主动 POST，频率由 PACS 决定。同样受 `QC_ENGINE` 约束。 | 同上，确认引擎为规则模式 |

**现场验收清单**（信息科 / 安全科逐项打勾；账号/网络/数据等完整排查见 `DELIVERY_HARDENING.md` §0.8）：

- [ ] `QC_ENGINE` 未设为 `api`，`QC_LLM_API_KEY` 为空
- [ ] 安装目录与启动目录均无 `.env`；安装目录 `src/` 下无 `llm_config.json`
- [ ] `ris_poll.json` 的 `enabled` 为 `false`（或 `auto_qc` 为 `false`）
- [ ] 确认更新策略：接受默认检查，或已设 `QC_UPDATE_LOCAL_DIR`
- [ ] 登录失败锁定与接口限流参数已按院方要求复核

本轮新增三项合规能力（自动锁定、保留期清理、责任到人），均已上线并带自动化回归。

---

## 1. 数据留存与可清理（等保：数据保留期）

### 1.1 功能

| 端点 | 说明 |
|---|---|
| `GET /api/v1/admin/retention/preview` | **只读**预览：给定保留天数，返回待删样本条数与审计条数。不删任何数据。 |
| `POST /api/v1/admin/retention/cleanup` | 按保留天数删除，返回实际删除行数。 |

### 1.2 约束（防误删）

- **样本库天数范围** `1 ~ 3650`（`_RETENTION_MIN_DAYS` / `_RETENTION_MAX_DAYS`），越界返回 400。
- **审计日志单独设下限 `180 天`**（`_AUDIT_RETENTION_MIN_DAYS`）：cleanup 会真的
  `DELETE FROM audit_log`，而《网络安全法》第二十一条要求网络日志留存**不少于六个月**。
  此前两类数据共用 `1 ~ 3650`，管理员填 1 天就能把登录失败、改密、导出等记录删到
  只剩今天，UI 与文档都没有提示。现在后端 400 拒绝（错误信息写明法律依据）、
  前端输入框 `min="180"` 且执行前再拦一次、预览接口回传 `audit_min_days` 供提示。
  `0` 仍表示「本次不清理审计日志」，不受下限影响。
- **参数校验先于任何删除**：`{"samples_days": 30, "audit_days": 1}` 这类"一项合法、
  一项越界"的请求，必须整体 400 且**一行都不删**（此前校验写在各自分支里，
  会先删样本再报错）。
- **两项都为 0 时拒绝**：`0 表示不清理该项`，所以空参数 `{}` 会被 400 挡掉，不能"清空数据库"。
- **只删早于截止日期的行**：`samples.ts < cutoff` / `AuditLog.ts < cutoff`，绝不按条数或随机删。
- **清理动作自身留痕**：cleanup 会写一条 `retention_cleanup` 审计日志，记录操作人工号、
  参数与实际删除数 —— 谁在什么时候清了多少，事后可查。

> ⚠️ **这条留痕有寿命**：`retention_cleanup` 就写在 `audit_log` 表里，下次清理超过保留期的
> 行时会连同它一起被删掉。要长期留存，需另存导出件（`/api/v1/admin/audit-logs/export`）。

### 1.3 操作路径

设置页 → 保留期清理区。先填天数点「预览」看到真实数字，确认后才会删。

### 1.4 验收证据

- `tests/test_session_lock_retention.py`：覆盖预览只读、天数边界、空参数拒绝、删除计数准确、
  清理自身写审计。
- `tests/test_orders_and_export.py`：`test_export_data_does_not_leak_other_users_samples` 等
  越权与隔离回归。

---

## 2. 会话无操作自动锁定（等保：身份鉴别 / 访问控制）

### 2.1 行为

- 可配置分钟数（设置页 → 无操作自动锁定）。默认关闭（`0` = 不锁），由院方按需启用。
- 挂全局活动信号：`mousemove / mousedown / keydown / wheel / touchstart`，有操作即重新计时。
- 超时后：最小化窗口 + 弹解锁模态，会话立即失效。
- 切后台兜底：`visibilitychange` 监听，标签页切走也会锁 —— 医生临时离开不会被绕过。

### 2.2 解锁语义（重要的安全设计）

解锁走 `unlock: true` 登录。**解锁时密码错误不计入登录失败次数。**

理由：普通登录的失败次数累计是防暴力破解的（连续 5 次锁定 15 分钟）。但自动锁定
后医生重回工位，很可能手滑一次——如果和真实暴力破解共用一套锁号，等于**攻击者可以靠
「制造无操作 + 等待」来触发医生的账号锁定**（可用性攻击）。

所以两条通道分开：
- **普通登录**：累计失败次数，到阈值锁定。防暴力破解。
- **解锁登录**：只提示，不累计。防上面说的可用性攻击。

### 2.3 解锁模态本身不暴露注册/改密入口

解锁模态独立于登录页，只有「工号 + 密码」。即使医生忘记密码被锁在外面，
也**不能**通过这个模态绕过注册/改密流程。

### 2.4 验收证据

`tests/test_session_lock_retention.py`：解锁成功重新下发 Cookie、解锁失败**不**计失败次数、
普通登录仍累计（对照用例）。另有前端契约测试：模态 `role="dialog"` / `aria-label` /
Esc 关闭 / 焦点陷阱与归还。

---

## 3. 责任到人（报告医师归属）

### 3.1 问题

早期实现里，样本归属（`user_id`）来自客户端提交的 `user_id` 字段。
**远程部署时，任意客户端可以伪造这个字段，把报告挂到别人名下** ——
既污染统计，也违反等保的「操作可追溯」。

### 3.2 现状

`src/accounts.py::resolve_emp_id(value)`：
1. 工号精确匹配 → 直接用
2. 姓名**唯一**匹配 → 转成工号
3. 否则返回空串

**同名两人不猜**：返回空串，宁可归属回落，也不随便挂到一个错的人头上。

入库路径（`POST /api/v1/samples`）：
- **远程**：强制用鉴权工号，`user_id` 字段被忽略。
- **本机**（127.0.0.1）：保留客户端 `user_id` 兜底（离线单机场景仍要能用）。
- **带 `report_doctor` 时**：由**服务端**解析成工号，客户端不能借此指定任意归属。

PACS 推送同样走服务端解析（`server/routes/route_push.py`）。

### 3.3 验收证据

`tests/test_ris_doctor_ownership.py`：工号匹配、姓名唯一匹配、重名返回空串、
RIS 缺列容错、入库归属防篡改。

---

## 4. 数据不出口（等保：数据传输 / 数据脱敏）

### 4.1 外联通道清单（全量，可 `grep` 核对）

**先说结论：错误上报/使用统计没有任何网络通道；但软件整体不是"零外联"。**

**出公网的通道共 2 条**（都列在下面）；另有 3 条**只在院内网络内**的通信，见 §4.1.2。

| # | 通道 | 代码位置 | 默认 | 发出去的内容 | 关闭方式 |
|---|---|---|---|---|---|
| 1 | 更新检查 | `src/update_check.py`<br>`src/auto_updater.py` | **开** | GitHub API 请求：User-Agent `xingyan-qc-update`（固定串，不是机器标识）+ 仓库路径。**不含任何患者数据、不含工号、不含机器指纹**。⚠️ 任何联网请求都会让 GitHub 看到本院**公网出口 IP**，这是网络层固有的，代码无法消除 | 设 `QC_UPDATE_LOCAL_DIR`（`/api/v1/update/check` 会先判该开关，走离线目录，不发起请求）；或直接断网（失败静默，不影响任何功能） |
| 2 | 云端 LLM | `src/llm_engine.py`<br>`src/llm_client.py` | **关**（`QC_ENGINE` 默认 `rule`） | ⚠️ **完整报告正文 + 患者元数据**（栈 A：姓名/性别/年龄/检查方式/部位；栈 B：**整个 meta 字典**原样 JSON 序列化） | **两套栈要分别确认**，详见 §4.1.1：栈 A 不设 `QC_ENGINE=api`/`QC_LLM_API_KEY`；栈 B 不放 `src/llm_config.json`。院内可用 `QC_ENGINE=local` 走本地 ollama（`localhost:11434`） |

**核对命令**（安全科可自行执行，两条都要跑）：

```bash
# ① HTTP 客户端（公网通道）
grep -rnE 'urllib\.request|httpx\.(post|get)|requests\.(post|get)' src server | grep -v test
# 应只命中：auto_updater.py / update_check.py / llm_engine.py / llm_client.py
# —— 即「更新检查」与「云端 LLM」两条，没有第三个

# ② 数据库驱动（院内通道 —— 只跑 ① 会漏掉 RIS 直连）
grep -rnE 'import (pyodbc|pymysql|psycopg2|psycopg)\b' src server | grep -v test
# 应只命中：src/ris.py （RIS 直连，见 §4.1.2）
```

> 步骤 ② 是有意加的：RIS 直连走的是数据库驱动而非 HTTP，只查 `urllib/httpx/requests`
> 会得出"没有任何网络访问"的错误结论。

**错误上报确实不联网**：

- 错误报告**只写本地 JSONL**（`src/error_reporter.py`，249 行，无 `urllib`/`httpx`/`requests` 导入）。
- `QC_ERROR_REPORT_URL` 仍会被读取（向后兼容），但设置了也**不会**发数据。
- `get_stats()` 如实返回 `remote_upload: "not_implemented"`。
- `tests/test_error_reporter_privacy.py::test_reporter_never_uploads` 断言模块内不存在网络请求代码。

> 历史问题：文档曾把 `QC_ERROR_REPORT_URL` 描述为可用的上传地址，与实际不符（2026-09-30 已更正）。

### 4.1.1 ⚠️ 云端 LLM 的合规红线

本软件有**两套互相独立的 LLM 栈**，都会把报告原文发出去。院方核对时必须两套都查。

#### 栈 A：`LLMEngine`（`src/llm_engine.py`）—— 只认环境变量

由 `QC_ENGINE=api|local` 切换。`_build_user_prompt()` 拼进去的不只是正文：

```python
parts = [f"患者信息：{meta.get('patient','未知')}，{meta.get('gender','未知')}，{meta.get('age','未知')}岁"]
parts.append(f"检查方式：{meta.get('modality','未知')}")
parts.append(f"检查部位：{meta.get('applied_site','未知')}")
parts.append("报告正文：")
parts.append(report)        # ← 原文，未脱敏
```

**患者姓名、性别、年龄、检查部位 + 完整报告正文**，全部明文进 prompt。
而 `QC_LLM_BASE_URL` 的**默认值**就是 `https://dashscope.aliyuncs.com/compatible-mode/v1`
—— 不需要额外配 URL，默认指向阿里云。

⚠️ 该模块在 import 时执行 `_load_env()`，会**静默读取 `.env`**
（`os.environ.setdefault`，不覆盖已有变量），查找顺序是
`<llm_engine.py 所在目录的上级>/.env`，再是 `<当前工作目录>/.env`，
**只加载第一个存在的文件**。两种形态下第一个位置都落在「安装目录 / 项目根」：

| 形态 | `__file__` | 第一个查找位置 | 第二个 |
|---|---|---|---|
| 源码运行 | `<项目>/src/llm_engine.py` | `<项目>/.env` | 启动时的工作目录 |
| 打包后（onedir） | `<安装目录>/_internal/llm_engine.py` | `<安装目录>/.env` | 启动时的工作目录 |

> 打包态这一行是实测的（PyInstaller 6.22 onedir 最小样例）：模块从 PYZ 导入时
> `__file__` 是 `_internal/<模块名>.py`，所以 `parent.parent` 正好是安装目录根 ——
> 与源码态的「项目根」对齐。**不是** `_internal/.env`（那里的 `src/llm_engine.py`
> 只是 datas 副本，不会被 import）。

所以现场要查两个地方：**安装目录根**，以及双击启动时的**当前工作目录**。

实测（2026-12-17）它的影响边界比直觉窄，但也有真实风险：

- **`.env` 里的 `QC_ENGINE=api` 不会让服务端切到云端。** `server/deps.py` 在 import 时
  就从真实环境变量读定 `QC_ENGINE`（`server/deps.py:12`），而 `llm_engine` 只在该值不是 `rule`
  时才会被 import —— `.env` 加载得太晚，改不动这个开关。
- **但 `.env` 能改写 `QC_LLM_API_KEY` / `QC_LLM_BASE_URL`。** 一旦运维用真实环境变量
  开了 `QC_ENGINE=api`，`llm_engine` 加载时 `.env` 会补上（真实环境未设的）Key 与地址。
  也就是说：**报告发往哪个服务器，`.env` 说得上话** —— 可以把它改道到任意第三方。
- 对直接 `import llm_engine` 的工具脚本（`tools/` 下的评测脚本），`.env` 里的
  `QC_ENGINE` 是生效的。

所以交付时确认“没有 `.env`”，防的不是开关被打开，而是**已打开的云端数据流被改道**。

（打包配置 `build/report_qc.spec` 的 datas 只收 `src/`、`server/`、`web/`、`assets/` 白名单，
不含根目录 `.env`；但现场手工放进 `.env` 的机器不会被任何提示拦住。）

#### 栈 B：`llm_client` / `llm_qc`（`src/llm_client.py`）—— 读 `src/llm_config.json`

由 `POST /api/v1/qc/llm` 与 `POST /api/v1/qc/full` 触发（`server/routes/route_qc.py`）。
配置优先级：函数入参 > `src/llm_config.json` > 环境变量 `LLM_PROVIDER`/`LLM_API_BASE`/`LLM_API_KEY`。
`provider` 默认 `ollama`（`localhost:11434`），但 `provider` 可配成 `cloud`/`openai`/`vllm`
指向任意 `api_base`。prompt 里不只有正文：`build_qc_prompt()` 会把整个 `meta` 字典
原样 `json.dumps` 进去（【患者/登记信息】段），比栈 A 的字段白名单发得更多。

当前前端没有调用这两个端点（全仓 `grep -rn 'qc/llm\|qc/full' web/` 无命中），
但**接口是注册且可用的**（`server/main.py:915` `app.include_router(_router_qc)`），且只需登录鉴权，
任何院内客户端都能调。不要因为"界面上看不到入口"就认为它不存在。

（2026-12-17 起这两个端点与 `/qc/check` 一样受 `QC_RATE_PER_MIN` 限流——此前它们没有，
而它们恰恰是最费钱、最会外发数据的端点。）

#### 三条会自动外发的后台通路

| 通路 | 触发方式 | 走哪套 LLM | 频率 |
|---|---|---|---|
| RIS 轮询 | `ris_poll.json` 的 `enabled`（**默认 `False`**） | 栈 A（`deps._run_qc` 按 `QC_ENGINE`） | 每 `interval_min`（默认 30 分钟）一轮，每轮最多 `limit`（默认 50）条 |
| PACS 推送 | PACS 侧主动 `POST /api/v1/push/report` | 栈 A（同上） | 由 PACS 决定 |
| `/qc/llm`、`/qc/full` | 任意已登录客户端调用 | 栈 B（读 `llm_config.json`） | 由调用方决定 |

**最危险的组合（必须避免）**：

```
QC_ENGINE=api   +   RIS 轮询已开启（enabled=True）
  →  server/deps.py::_run_qc 走 LLMEngine
  →  每 30 分钟拉最多 50 份报告，报告正文 + 患者姓名/性别/年龄
     逐条发往 dashscope.aliyuncs.com
  →  没有数量上限之外的闸门、没有二次确认、没有外发审计
```

**这个组合需要两个人为动作才会成立，不是默认状态**，请按实际配置核对：

| 前提 | 默认值 | 谁打开 | 位置 |
|---|---|---|---|
| `QC_ENGINE=api` + `QC_LLM_API_KEY` | `rule` / 空 | 运维改**真实环境变量**（`.env` 改不动这个开关，但能改 Key 与地址，见上） | 部署配置 |
| RIS 轮询 `enabled` | **`False`** | 管理员在界面里开 | `<用户数据目录>/ris_poll.json` |
| RIS 轮询 `auto_qc`（开轮询后是否顺带质控） | `True` | 默认跟随轮询开启 | 同上 |
| `src/llm_config.json` 存在且 `provider` 为 `cloud` | 文件不存在 | 手工放入 | 安装目录 `src/` |

只要 `QC_ENGINE` 保持默认 `rule`、且没有 `llm_config.json`，上述通路跑的都是本地规则引擎，
**不发数据出去**。风险出现在"为了用大模型改质控引擎，顺手把 RIS 轮询也开了"这个场景。

#### 唯一不受影响的是界面质控按钮

`/api/v1/qc/check`（`qc_runtime._run_qc`）**硬编码走规则引擎**、不看 `QC_ENGINE`。
所以即使误配 `api`，医师在界面上点"立即质控"也不会外发 —— 但不要把这当成安全边界，
后台通路照样会发。

**给院方的硬性要求**：

- 除非完成「患者数据出境」的伦理与安全审批，**`QC_ENGINE` 必须保持 `rule`（默认）或 `local`**。
- 交付时确认安装目录下**不存在** `src/llm_config.json`，也**不存在** `.env`
  （前者会被打进 exe —— `build/report_qc.spec` 整目录收 `src/`，所以**构建机上也不能有**；
  CI 从 git 干净检出，天然没有，本地打包前请自己查一眼）。
- 若院方要求零外联，还要同时设置 `QC_UPDATE_LOCAL_DIR` 走离线更新，
  或在防火墙阻断 `api.github.com` 与 `dashscope.aliyuncs.com`（前者静默失败不影响功能）。
- 打包配置 `deploy/winsw-report-qc.xml` 与 `deploy/systemd-report-qc.service` 已显式
  `QC_ENGINE=rule`，这是正确做法，不要改。

**给研发的待办（尚未实现）**：

- [ ] `QC_ENGINE=api` 与 RIS/PACS 自动质控同时启用时，应该**拒绝启动或显著告警**，
  而不是默默发数据。当前没有任何守卫（`grep -rn 'PHI' src/llm_engine.py` 为空）。
- [ ] 云端 LLM 模式应有独立的二次确认开关（如 `QC_LLM_CLOUD_CONSENT=1`），
  且默认关闭，不能只靠"没人去设 `QC_LLM_API_KEY`"。
- [ ] `_load_env()` 静默读 `.env` 应改为只在显式开发模式下生效，或启动时打印实际生效的配置来源。
- [ ] `/qc/llm`、`/qc/full` 走的是另一套配置来源，应有与栈 A 一致的守卫。
- [ ] 外发动作（无论哪套栈）应**写审计日志**（当前零记录，事后无法回答"发过多少份"）。

### 4.1.2 院内网络通信（不出院，但会建连接）

这三条**不经过公网**，但也不是"完全没有任何网络行为"，院方做防火墙/流量审计时需要知道：

| # | 通信 | 默认 | 目标 | 数据 |
|---|---|---|---|---|
| 1 | RIS 直连 | **关闭** | 院内 RIS 数据库（SQL Server / MySQL / PostgreSQL，`src/ris.py::_connect`） | 只读查询拉取报告；凭据存在 `ris_config.json` |
| 2 | PACS 推送 | 无（被动） | 本机监听地址 | 由 PACS 侧 `POST /api/v1/push/report` 推入，软件不发请求 |
| 3 | 浮动授权心跳 | **关闭**（`QC_FLOATING_LICENSE` 默认 `false`） | `QC_FLOATING_HEARTBEAT_DIR` 指向的共享目录（NFS/SMB/共享盘） | 只写一个 `seat_<机器标识>.json`，内容为时间戳与 PID，**无患者数据、无工号** |

第 3 条容易被漏掉：它是文件写入，不做任何网络请求，但共享目录本身是网络路径
（`src/license_utils.py::_write_heartbeat`）。单机部署不配 `QC_FLOATING_HEARTBEAT_DIR`
就完全不会发生。

### 4.2 写入前的脱敏（双保险）

| 层 | 机制 |
|---|---|
| **键白名单** | `context` 只允许已知键（`where / emp_id / category / rule_id / model / stage` 等），未知键**一律丢弃** |
| **值去标识** | `_scrub_text()`：结构化正则（姓名/年龄/检查号/报告段落）+ 标签截断 + `\d{6,}` 抹除 |

白名单的意义：**黑名单漏一个键就漏一次 PHI；白名单默认拒绝。**

### 4.3 边界（诚实声明）

正则识别不了完整的报告正文。所以代码里明确写着"这是降低风险，而非保证无 PHI"，
**调用方不要往 context 塞报告正文**——这条约束在 docstring 里给后来者看。

### 4.4 验收证据

`tests/test_error_reporter_privacy.py`：白名单外键被丢弃、正则脱敏生效、
`remote_upload` 如实标注、`test_reporter_never_uploads` 断言**模块内不存在任何网络请求代码**。

### 4.5 剪贴板监听（本地读取，不出院）· v4.5.1 新增

「复制即质控」让医生在 PACS 里写完报告按 Ctrl+C，本软件自动分栏并质控，全程不用切窗口。
该功能会读取**系统剪贴板**，因此必须如实声明边界。

| 项目 | 事实 |
|---|---|
| 读取范围 | 系统剪贴板**纯文本**（macOS `pbpaste`；Windows `CF_UNICODETEXT`；Linux `xclip`/`wl-paste`）。不读图片、不读文件、不记录剪贴板历史 |
| 读取时机 | **仅当用户在设置页主动开启后**，后台线程每 1 秒轮询一次；关闭即停止 |
| 默认状态 | **关闭**（`_CLIP_WATCH = False`，`clip_watch` 默认 `False`）。等保检查时可证明「由用户主动开启」 |
| 数据流向 | **完全本地**。读到的文本只进入本进程内的分栏与质控引擎，**不写日志、不写审计、不联网、不出院** |
| 落盘内容 | 无。剪贴板原文不落任何文件；`clip_watch` 开关状态本身写入 `web_settings.json`（只有 true/false） |
| 过滤 | 仅接管「描述 + 诊断」结构的报告（诊断标题不在行首）。复制姓名/链接/密码等普通文本一律忽略，不填入、不质控 |
| meta 回填（v4.5.2） | 报告被接管后，正文中的性别/年龄/检查方式/部位/侧别/姓名会**同步回填到质控页的 meta 输入框**，抽不到的字段显式清空。回填只发生在同一进程内存与页面表单里，不改变上述「不落盘、不联网」的边界 |
| 覆盖保护 | 报告框若有用户手打且尚未质控的内容，**不覆盖**，只提示；用户手动编辑过的内容受保护 |
| 关闭方式 | 设置页关闭开关即时生效（无需重启），状态持久化 |

**残余风险（诚实声明）**：开启期间，软件确实会「看到」医生复制的任何文本（包括 HIS 里的
病人信息、口令等），即使它随后判定「不是报告」而丢弃。轮询间隔 1 秒、
内容仅存在于内存中的局部变量，处理完即弃；但**该项仍应在验收时向院方说明**，
并由院方决定是否开启。默认关闭即为此设计。

浏览器版（非桌面壳）无原生桥，该开关点击后给出提示且**不落库**——
避免存下 `clip_watch=true` 导致下次桌面版启动时自行开启。

### 4.6 验收证据（剪贴板）

`tests/test_clipboard_watch.py`（17 条）钉住：非报告文本不触发、手打内容不被覆盖、
`fromClip` 标记随手动编辑清除、`clip_watch`/`clip_watch_focus` 进后端默认设置、
`deps.py` 不得有第二份 `_DEFAULT_SETTINGS`、桥方法名必须 `show_app`、
启动恢复传 `immediate=false`（不重跑开机前的旧剪贴板）、浏览器模式不落库。
11 项反向验证（改回旧行为）均能让测试变红。

---

## 5. 访问控制与审计

### 5.1 鉴权

- 令牌走 **httpOnly Cookie**（JS 读不到 → XSS 无法窃取会话），`SameSite=Strict` 阻断跨站携带，
  24h TTL。
- Bearer 头仍保留：测试、脚本、PACS 推送客户端继续用。
- **本机免令牌通道**需同时满足「非禁用 + 回环地址 + 无代理转发头」
  （`local_trust_allowed()`，`server/security.py`）。
  - 背景：应用绑 127.0.0.1、反向代理与它同机部署时，**所有内网用户的
    `request.client.host` 都是 127.0.0.1** —— 任何人只要带 `X-Emp-Id` 就能免令牌冒充他人。
  - 加固：本机通道额外要求不带 `X-Forwarded-For / X-Real-IP / Forwarded`。单调保守：
    代理头只会**关闭**该通道，永不开启。

### 5.2 审计

- 操作审计写 `AuditLog` 表（操作类型 / 工号 / 目标 / 客户端 IP / 时间）。
- 管理端可查、可按操作类型/工号/时间范围筛选、分页导出。
- 敏感操作（登录成功/失败、锁定、改密、停用账号、保留期清理、反馈审核、
  **规则变更**、**备份与恢复**）**全部**写审计。
  - `rules_updated` / `rules_config_updated` / `rules_config_reset` / `typo_added` /
    `typo_toggled` / `typo_deleted` / `typo_learned` / `typos_batch_imported`：
    规则库是质控结果的真值来源，改它等于改全院判定口径。此前这些端点一行都不记
    （本文档却一直写着「规则变更进审计」）。
  - `backup_run`：谁手动触发了一次备份、产出了几个文件、是否有错。
  - `backup_restored`：谁恢复了哪份备份、成功与否。**这条写在整库写回之后**——
    `qc.db` 恢复会把 `audit_log` 一起回滚到备份时点，写在恢复之前的那条会被
    旧数据覆盖，等于没记。此前 `/backup/restore` 完全不写审计，构成一条
    「连审计链都能一起抹掉」的无痕通道。
- **管理端审计页对普通医生不可见**（403），非管理员查不了。

### 5.3 数据隔离

- 样本 / 队列 / 统计：普通医生**只看自己**的数据；admin 看全部。
- 过滤在 SQL 层做（`Sample.user_id == scope`），避免全表载入后再过滤。
- 反馈导出按 `_scope_user_id` 隔离 —— admin 可全量，普通医生仅本人。
- **PHI 跨用户越权**曾是一个真实缺陷（`/export/data` 不过滤），已由 2026-09-30 修复并带回归。

---

## 6. 备份与恢复

| 项 | 现状 |
|---|---|
| 方式 | SQLite `VACUUM INTO` 在线备份（不锁库） |
| 频率 | 默认每日 1 天，可配 `QC_BACKUP_INTERVAL_DAYS` |
| 轮转 | 保留份数可配 `QC_BACKUP_KEEP_DAYS` |
| 权限 | 库文件（含 WAL/SHM）收紧到 **0600** —— 同机其他账号读不到（`_restrict_db_permissions`） |
| 恢复 | `_restore_target` + `_resolve_known` 双入口，**位置解析与备份侧共用同一函数** |
| 路径穿越防护 | `_safe_backup_path()` 用 `realpath` + 前缀比对，**必须是备份目录的直接子项** |
| 防误恢复 | 恢复前校验文件真实位置；识别不了的拒绝，不猜 |
| **恢复留痕** | `backup_restored` 写在**整库写回之后**（写之前会被旧数据覆盖）；写之前 `engine.dispose()` 释放连接池，避免读到旧库页缓存 |
| 调度器 | 后台线程，可 `stop_scheduler()`；进程退出干净关闭 |

### 验收证据

- `tests/test_backup_upgrade_drill.py`：备份 → 模拟"装了新版后从备份恢复"→ 可恢复且数据完整。
- `tests/test_data_isolation_and_path_safety.py`：越界恢复被拒、真实备份仍能恢复（两条都要断言，
  只断言辅助函数会假通过）。
- `tests/test_data_layer_unified.py`：`_resolve_known` 与运行时位置一致。

---

## 7. 自动更新（交付完整性）

| 环节 | 实现 |
|---|---|
| 签名 | GitHub Actions 产出 `.sha256` + `.sig`（**Ed25519**），私钥存仓库 secret，绝不入库 |
| 下载 | fail-closed：缺 `.sig` / 校验不过 / 内容无效 → **删包并置 error**，不会出现"坏包静默变 ready" |
| 安装 | 独立安装进程，等主程序退出后替换文件并重启（Windows 下 exe 被自身占用，必须先退出） |
| 离线通道 | `QC_UPDATE_LOCAL_DIR` 支持共享盘/U盘，跳过 GitHub |
| 空包 | 安装器收尾在 Linux 上必炸的问题已修（xattr 加 darwin 守卫） |
| 失败退避 | 检查失败改 1h 退避，不再每次启动都重试 |

> **诚实声明**：`QC_UPDATE_ALLOW_UNSIGNED=1` 会回到「宽容」兜底（GitHub 动态 tarball
> 那条通道已改走带签名的 release 资产，宽容就只剩降级路径）。**默认 fail-closed。**

### 验收证据

`tests/test_updater_verification.py` / `tests/test_update_api.py` / `tests/test_update_signature.py` /
`tests/test_update_install_e2e.py`（真实子进程安装，不 monkeypatch `install_and_relaunch`）。

---

## 8. 漏洞与补丁管理

- 错误报告系统（`src/error_reporter.py`）：本地 JSONL，数据脱敏，管理端可查看/导出。
  注：`QC_ERROR_REPORT_ENABLED` 只控制写不写，不涉及远程传输。
- 反馈闭环（badcase 回流）：医生标误报 → 补白名单 → 不再报。
  审核（`y/n/s`）收紧到**管理员**，因为改词表影响全院质控结果。
- 已知限制写进代码注释与 CHANGELOG，不藏着：
  - 微调模型 `confidence` 几乎恒为 1.0，融合层的置信度分级对 LLM 来源不生效
    （`src/llm_qc.py` 顶部注释）。
  - R26 危急值提示的语义校验依赖 LLM，本地 Ollama/vLLM 未启动会优雅降级（`available=False`），
    不影响 `/qc/check` 主流程。

---

## 9. 给院方验收的核对建议

| 验收点 | 让研发做什么 |
|---|---|
| **数据不出院** | 拔掉网线启动，功能应全部正常；查 `src/error_reporter.py` 无任何网络请求 |
| **无操作锁定** | 设置 1 分钟，等 1 分钟，看是否锁定；连错 5 次普通密码看是否锁定；解锁模式连错不锁定 |
| **保留期清理** | 先 preview 看数字，再 cleanup；验证空参数被拒 |
| **责任到人** | 导入带 `report_doctor` 的 RIS 报告，查库里 `user_id` 是否为解析后的工号 |
| **数据隔离** | 两个医生账号，互相看不到对方的样本/反馈 |
| **备份恢复** | 手动跑一次备份，删库，从备份恢复，验证数据完整 |

---

## 10. 变更记录（本文件）

| 日期 | 版本 | 说明 |
|---|---|---|
| 2026-12-15 | v4.4.0 | 初版。补齐等保项（自动锁定/保留期清理）、责任到人、数据不出口、访问控制、备份恢复、自动更新、漏洞管理。 |
| 2026-12-17 | v4.4.1 | **外联声明两次更正**：① 初版「无任何外联网通道」是错的，改为 2 条公网通道；② 又发现云端 LLM 有**两套独立配置栈**（环境变量 / `llm_config.json`），初版只写了前者。同时补 §4.1.2 院内网络通信（RIS 直连 / 浮动授权心跳）与第 ② 条核对命令（数据库驱动），`_build_user_prompt` 的外发字段按实测写全（含患者姓名/性别/年龄）。另修 `.env` 行内注释解析 bug（照抄模板即得到坏值）。 |
| 2026-12-18 | v4.4.2 | **审计留痕补漏**：① §1.2 原把「天数范围 1~3650」当作防误删措施正面陈述，实际 `audit_days=1` 能把 `audit_log` 删到只剩今天，与网安法「不少于六个月」冲突 —— 现单独设下限 180 天；② 天数校验原先在删除之后，`{samples:30, audit:1}` 会先删样本再报 400，改为先校验后删除；③ 备份/恢复原先不写审计，`restore` 会连审计链一起回滚且无痕，现写 `backup_run`/`backup_restored`（后者在整库写回之后）；④ §5.2 补齐规则变更与备份恢复的留痕说明，§6 增「恢复留痕」行。另如实标注：`retention_cleanup` 留痕本身也在 `audit_log` 里，会随下次清理到期。 |
| 2026-12-21 | v4.5.1 | **剪贴板监听修复，新增合规声明 §4.5/§4.6**：该功能原为「默认关 + 不持久化 + 零过滤」——开关勾了重启就丢，且复制任何文本都会冲掉报告框（含 HIS 病人信息被误当报告）。现：默认仍关闭、开关持久化、仅接管「描述+诊断」结构报告、手打内容受保护、剪贴板原文不落盘不联网。残余风险如实写入 §4.5。无数据库 schema、无外联行为变更。 |
| 2026-12-22 | v4.5.2 | **剪贴板 meta 陈旧污染修复（无新增合规面）**：剪贴板链路原先只换描述/结论、不碰 meta，现填正文时同步回填性别/年龄/检查方式/部位/侧别/姓名，抽不到的字段显式清空。回填仅作用于同进程页面表单，§4.5 声明的「不落盘、不联网」边界不变；§4.5 表格增「meta 回填」行。另：CI 发布由固定 `latest` 覆盖改为版本 tag + 兼容镜像，更新链路 API 查询顺序调整（先 `releases/latest` 再 `tags/latest`）——均为发布/分发机制，不涉及运行时数据流向。无数据库 schema、无新增外联。 |
| 2026-12-27 | v4.6.0 | **纯前端 UI 升级（磨玻璃 + 点击抖动）无合规面变更**：质控页按 Revanto 风格重构，全站卡片/面板/顶栏改为半透明磨砂玻璃（backdrop-filter），背景加三团装饰光晕；按钮点击加 240ms 微位移抖动（`prefers-reduced-motion` 时关闭）。对比度统一提到 WCAG AA（修复磨玻璃底上 6 类低对比 + 2 条彩色光晕）。无后端逻辑、无数据库 schema、无外联行为变更，数据仍全部留在本机。 |
| 2026-12-20 | v4.5.0 | **纯前端 UI 升级，合规相关变更**：全站图标由 emoji 换为自绘 SVG（消除 Windows 医院终端 emoji 渲染不一致/缺字风险）；文字对比度统一提到 WCAG AA 4.5:1（原 `--text-muted` 仅 1.90:1），低视力医师可读性达标；新增 `DESIGN.md` 设计系统。无后端逻辑、无数据库 schema、无外联行为变更。 |

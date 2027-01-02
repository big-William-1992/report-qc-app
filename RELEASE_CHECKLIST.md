# 星衍放射质控软件 · 发布清单

> MetaGPT SOP · Phase 5 — Engineer
> 版本：v4.7.0 · 更新日期：2027-01-02
> 状态：现行流程

---

## 1. 发布流程总览

```
准备 → 验证 → 打包 → 分发 → 验证 → 归档
 │       │       │       │       │       │
 │       │       │       │       │       └── git tag + CHANGELOG 归档
 │       │       │       │       └── 部署后验证（health check + 功能抽查）
 │       │       │       └── GitHub Releases + 官网下载页
 │       │       └── PyInstaller 打包 + 签名
 │       └── pytest + ruff + 手动验收
 └── 版本号 + CHANGELOG + 文档
```

---

## 2. 准备阶段

### 2.1 版本号

**单一事实来源**：`src/version.py`

```python
APP_VERSION = "4.7.0"
```

**版本号规范**：
- MAJOR.MINOR.PATCH
- MAJOR：不兼容 API 变更
- MINOR：新功能（向后兼容）
- PATCH：Bug 修复

### 2.2 CHANGELOG

**文件**：`CHANGELOG.md`

**格式**：[Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)

**必须包含**：
- [ ] 新增 (Added)：新功能列表
- [ ] 变更 (Changed)：行为变更
- [ ] 修复 (Fixed)：Bug 修复
- [ ] 环境变量新增：如有
- [ ] 测试：测试数量和结果

### 2.3 文档更新

- [ ] `README.md`：项目概览（如有架构变更）
- [ ] `PRD.md`：产品需求（如有功能变更）
- [ ] `ARCHITECTURE.md`：系统架构（如有架构变更）
- [ ] `USER_GUIDE.md`：用户指南（如有 UI/功能变更）
- [ ] `DEPLOYMENT.md`：部署指南（如有部署变更）

---

## 3. 验证阶段

### 3.1 自动化验证

```bash
# 1. 单元测试（必须 100% 通过）
python -m pytest -q

# 2. Ruff 致命规则（必须全绿）
ruff check --select E9,F63,F7,F821,F822,F811,F401,F702,B018 src/ server/

# 2.1 前端 bundle 必须与 modules/*.js 同步（阻断）
# 手工拼接漏剥 import/export 会让经典脚本直接 SyntaxError，整个界面打不开。
python tools/rebuild_bundle.py --check

# 3. 依赖安全扫描
pip-audit -r requirements.txt

# 4. 引擎自检
python -c "from src.engine import RuleEngine; e = RuleEngine(); print('Engine OK')"

# 5. OCR 自检
python -c "import sys; sys.path.insert(0,'src'); import ocr_provider; print(ocr_provider.availability())"
```

### 3.2 手动验收清单

#### 核心功能
- [ ] 粘贴报告 → 运行质控 → 结果正确显示
- [ ] 红/橙/蓝高亮标记正确
- [ ] 评分依据展示扣分原因
- [ ] 剪贴板监听开启 → 复制报告 → 自动弹窗
- [ ] 后台快捷键（焦点在 PACS 时）→ 触发质控
- [ ] OCR 屏幕区域 → 框选 → 识别回填

#### 账号与授权
- [ ] 首次启动 → 创建管理员 → 登录成功
- [ ] 非管理员账号 → 仅见自己数据
- [ ] 管理员 → 见全部数据
- [ ] 试用到期前 7/3/1 天 → 告警显示
- [ ] 激活码激活 → 授权状态更新

#### 数据管理
- [ ] 存入样本库 → 样本列表可见
- [ ] 导出质控报表 → CSV 中文不乱码
- [ ] 样本脱敏 → 患者姓名被去除
- [ ] 全量数据导出 → JSON 完整
- [ ] 保留期「预览清理规模」→ 只显示数量，不删任何数据
- [ ] 保留期「执行清理」→ 只删早于截止日期的行，审计日志留下 retention_cleanup 记录

#### 设置与维护
- [ ] 规则维护 → 增删错别字 → 即时生效
- [ ] 变更日志 → 显示当前版本变更
- [ ] 检查更新 → 显示最新版本
- [ ] 用户反馈 → 提交成功

#### 更新闭环验收（每次发布必过，2026-12-15 新增）

> 背景：更新链路曾长期「代码在、产物缺」——发布流水线死于 workflow 校验
> 两个月无人察觉，线上 tag `latest` 缺 `latest.tar.gz`/`.sig`，自动更新全挂。
> 本节把端到端验收固化成可勾选步骤。CI 兜底：`tests/test_update_api.py`、
> `tests/test_update_install_e2e.py`、`tests/test_workflow_lint.py`。

- [ ] **产物齐全**：tag `latest` 上 `latest.tar.gz`/`.sha256`/`.sig` 与
      `report-qc-portable.zip`/`.sha256`/`.sig` 六件套都在
      （`gh release view latest --repo big-William-1992/report-qc-app`）
- [ ] **在线通道**：应用内「检查更新」→ 下载 → 显示「签名校验通过」→
      「安装并重启」后版本替换成功，样本库/账号/规则配置/OCR 模型不丢
- [ ] **缺 .sig 必拒**：把 `.sig` 移走后再走一遍下载 → 必须被 fail-closed
      拒绝，应用树不被改动
- [ ] **篡改必拒**：改动归档任意 1 字节 → `.sha256`/`.sig` 校验失败，
      坏包被删除
- [ ] **离线通道**：`QC_UPDATE_LOCAL_DIR` 指向含全套旁挂文件的目录 →
      检查更新 → 下载 → 验签通过（医院内网无 GitHub 的机器走这条）
- [ ] **空包/坏包必拒**：0 字节或只有空目录的更新包 → 拒绝安装、应用树
      原封不动（`_INSTALLER_SRC` 空包守卫，e2e 已覆盖，真机抽查一次）
- [ ] **本地复核签名**（可选）：
      `python tools/sign_update.py --verify-only <归档>` 与客户端公钥一致

### 3.3 安全验证

- [ ] 非本机监听（0.0.0.0）未设 QC_API_SECRET → 阻止启动
- [ ] 登录失败 5 次 → 锁定 15 分钟
- [ ] 无操作 10 分钟（可在设置调整）→ 自动锁定，解锁需重新输入密码
- [ ] 解锁时密码错误 → 不计入登录失败次数（对照：普通登录错误会累计）
- [ ] 弱密码 → 拒绝注册
- [ ] doctor 角色 → 无法访问 admin 接口
- [ ] 审计日志 → 敏感操作有记录
- [ ] 数据导出 → 仅限 admin + 有审计记录
- [ ] 更新包旁挂 `.sha256` + `.sig` → 客户端验签通过；删掉 `.sig` 后自动更新必须被拒绝
      （签名由 CI 用 secret `UPDATE_SIGNING_KEY` 生成，本地可用 `tools/sign_update.py` 复核）

---

## 4. 打包阶段

### 4.1 Windows 打包

```bash
# Windows 系统上运行
cd build
build_windows.bat
```

**产物**：
- `dist/report_qc/`：单目录 exe
- `dist/setup.exe`：Inno Setup 安装包

**打包检查**：
- [ ] exe 能正常启动
- [ ] health 端点可达（http://127.0.0.1:8000/api/v1/health）
- [ ] 所有依赖已包含（无 ModuleNotFoundError）
- [ ] OCR 模型已包含
- [ ] 资源路径正确（%APPDATA%/MedicalReportQC/）

### 4.2 macOS 打包

```bash
# macOS 系统上运行
cd build
./build_macos.sh
```

**产物**：
- `dist/`：源码 tarball

### 4.3 打包后验证

```bash
# 启动 exe 后验证
curl http://127.0.0.1:8000/api/v1/health

# 验证返回：
# {
#   "success": true,
#   "data": {
#     "status": "ok",
#     "db": "connected",
#     "disk_free": "100GB",
#     "sessions": 0,
#     "license": "trial"
#   }
# }
```

---

## 5. 分发阶段

### 5.1 GitHub Releases（自动化，勿手工发）

**本仓不手工创建 Release**。合并到 `main` 即触发 `build-windows.yml`，
其 `publish` job 自动重建固定 tag **`latest`** 的 Release：

```bash
# 1. 推分支 → 开 PR → CI 全绿 → 合并 main
git push github <branch>
gh pr create --base main --head <branch>
gh pr checks <n> --repo big-William-1992/report-qc-app   # 等全绿
gh pr merge <n> --merge --delete-branch

# 2. 合并后自动发生（无需人工）：
#    unit-tests / e2e → build → launch-test → publish（先删旧 latest 再重建）
#    publish 产出：report-qc-portable.zip + ReportQcSetup.exe + latest.tar.gz
#    以及各自的 .sha256 / .sig（客户端 fail-closed 验签，缺了自动更新会被拒）

# 3. 验收（发布后核对，不是构建后）
gh release view latest --repo big-William-1992/report-qc-app \
  --json tagName,publishedAt,assets
```

> ⚠️ `tag latest` 是**移动**的：每次发版都先 `gh release delete latest` 再重建。
> 因此「版本号」以 `src/version.py::APP_VERSION` 与 CHANGELOG 为准，
> 不以 tag 名为准。回滚见 8.2（跳号重发，不复用旧号）。

### 5.2 官网下载页

- [ ] 更新官网最新版本号
- [ ] 更新下载链接（GitHub Releases）
- [ ] 上传安装包到服务器（如需）
- [ ] 更新版本信息 API（/api/v1/version）

### 5.3 通知渠道

- [ ] GitHub Release 发布
- [ ] 用户反馈渠道通知（如有）
- [ ] 应用内变更日志更新

---

## 6. 发布后验证

### 6.1 部署验证

```bash
# 1. 安装最新版
# 2. 启动应用
# 3. 验证核心功能
python -m pytest tests/test_desktop_singleton.py -q

# 4. 验证 health 端点
curl http://127.0.0.1:8000/api/v1/health

# 5. 验证版本号
curl http://127.0.0.1:8000/api/v1/version
```

### 6.2 回归验证

- [ ] 安装后首次启动正常
- [ ] 旧版本升级后数据不丢失
- [ ] 激活码在旧版本上仍可激活
- [ ] 样本库数据迁移正常

### 6.3 监控

- [ ] GitHub Issues 无新报告
- [ ] 错误报告系统无异常
- [ ] 用户反馈无负面反馈

---

## 7. 归档

### 7.1 Git 标签

```bash
git tag -a v4.7.0 -m "Release v4.7.0 (2027-01-02)"
git push github v4.7.0
```

### 7.2 版本生命周期

| 状态 | 期限 | 内容 |
|------|------|------|
| 活跃支持 | 6 个月 | 新功能 + Bug 修复 |
| 安全支持 | 6 个月 | 仅安全修复 |
| 归档 | 之后 | 不再更新 |

**参考**：`VERSION_LIFECYCLE.md`

### 7.3 发布记录

```
v4.7.0 - 2027-01-02
  新增：规则集两轮合并 48→40 条 + 每条质控发现带「依据」字段；R27–R34 标准规范规则 + R35–R47 指南规则
  新增：快捷键设置独立页 + 管理员添加用户界面 + 白底磨玻璃主题 + 默认密码重置流程
  新增：OCR 来源/置信度门槛 + 取消无条件自动入库 + 多屏/窗口截屏 + 长图分块识别
  修复：本机信任边界加固（X-Emp-Id 本机兜底不再被反代绕过）+ 审核中危项收敛

v4.6.0 - 2026-12-27
  新增：磨玻璃（Glassmorphism）视觉体系——卡片/指标卡/渐变面板/顶栏磨砂玻璃 + 双主题 token
  新增：点击抖动微交互（motion.js 单一委托，prefers-reduced-motion 自动关闭）
  修复：磨玻璃底上 6 类对比度告警 + 2 条彩色光晕（impeccable 检测器零告警）

v4.5.2 - 2026-12-22
  修复：剪贴板回填时 meta 陈旧污染——剪贴板只换描述/结论、从不碰 meta，导致
        meta 空时 R1/R3/R6/R18/R21 五条规则静默退出（该报的没报），或 meta 留
        上一位病人值时干净报告被判 3 条 high 误报；现回填正文时同步回填 meta，
        抽不到的字段显式清空
  修复：抽取器把泛称词当姓名（「患者，男，52岁」→ 姓名『患者』），「患者/病人/
        受检者/就诊人/病员」并入噪声表
  变更：CI 发布从固定 latest 覆盖改为版本 tag vX.Y.Z（make_latest）+ latest 兼容镜像
        （镜像不能砍，v4.5.1 及更早客户端写死了 releases/download/latest/）；
        更新链路 API 查询改为先 releases/latest 再 tags/latest，下载 URL 从 assets 解析
  新增：装机实测清单 docs/INSTALL_SMOKE_TEST.md（SmartScreen/防火墙/杀软/AppData/
        域环境/内网限制外联/自动更新/回退 + 「看起来像 bug 其实不是」对照表）
  测试：715 通过 / 11 跳过；新增 tests/test_meta_staleness_and_release.py（12 条），
        6 项反向验证均能变红

v4.5.1 - 2026-12-21
  修复：「复制即质控」形同虚设——剪贴板监听开关默认关且不持久化（_CLIP_WATCH 是
        进程内变量，saveSettings 的 payload 里没这个键），每次重启都要重新勾选
  修复：剪贴板监听零过滤——复制病人姓名/链接/密码都会冲掉描述与结论框并跑质控；
        现加两道闸门：仅「描述+诊断」结构且非行首标题的报告才接管，报告框里有
        手打未质控内容时不覆盖并提示
  新增：复制后自动切到质控页并置前窗口（可在设置页关闭，关闭后不打断当前操作）
  新增：监听开关与置前选项均「勾选即保存」，重启后自动恢复（启动恢复不重跑旧剪贴板内容）
  测试：701 通过 / 11 跳过；新增 tests/test_clipboard_watch.py（15 条），
        8 项反向验证均能变红

v4.5.0 - 2026-12-20
  变更：UI 图标系统全量重构——137 处 emoji 换成 63 个自绘 SVG symbol
        （web/static/icons/sprite.html，24×24 / 1.75 描边 / currentColor 跟随主题）
        新增 DESIGN.md 设计系统文档（impeccable init，供后续改动遵循）
  修复：全站对比度不达 WCAG AA（--text-muted #b2bec3 仅 1.90:1 → #5f6b71 5.49:1；
        状态色文字新增 -text 深色变体，原色保留给背景用途；8 类违规 → 0 类）
        数字补 tabular-nums（统计/评分/表格跳动不再左右晃）
        ::placeholder 提到 4.5:1、补定制滚动条、状态圆点改 CSS ::before
  变更：版本 4.4.2 → 4.5.0（UI 显著变更，按语义化版本升 MINOR）
  测试：677 通过 / 11 跳过；实机验证四页 + 明暗双主题，132 个 use 引用 0 缺失

v4.4.2 - 2026-12-18
  修复：审计日志可被保留期清理删到 1 天（改为下限 180 天，依法要求留存六个月）
        保留期清理「删了一半才报错」（天数校验移到删除之前）
        备份/恢复不写审计（补 backup_run / backup_restored，后者在整库写回之后）
        规则保存后本次运行不生效（8 个落盘端点里 6 个漏 _reload_engine_rules）
        错误日志 traceback 不脱敏（抽出 src/scrub.py 与 error_reporter 共用）
        打包脚本两套实现且产物不同（合并为 rebuild_bundle.py 一份）
        toast(...,'warn') 17 处调用但 CSS 无 .toast.warn（白字无背景，补样式）
        check_all.sh 引擎评测在干净克隆必然失败（无评测集时改为跳过）
  变更：版本 4.4.1 → 4.4.2（4.4.1 已发布到 latest，改代码必须升版本）
  测试：677 通过 / 11 跳过；每条修复均做过反向验证

v4.4.1 - 2026-12-17
  修复：.env 行内注释未剥离（照抄 .env.example 即得到坏值）、/qc/llm 与 /qc/full 无限流
  变更：删除 deps.py 里死掉的 RIS 轮询副本（真实现只在 ris_runtime.py）
  文档：合规文档二次更正（两套 LLM 栈 / 院内网络通信 / .env 查找路径实测）
  测试：657 通过 / 11 跳过

v4.3.7 - 2026-09-30
  修复：OCR 模型 LFS 指针进包（装机后 OCR 失效）、数据层源码态库位置分裂、
        备份/恢复链路整体失效、反馈闭环「误报→白名单」空转、导入丢失 dept_id
  变更：samplelib 并轨 ORM（单一 schema 真相源）、删除两套并行死实现、版本号 4.3.6 → 4.3.7
  测试：496 收集 / 494 通过 / 7 跳过
```

---

## 8. 紧急回滚

### 8.1 回滚触发条件

- [ ] 严重 Bug（数据丢失/崩溃/安全漏洞）
- [ ] 功能不可用（核心功能失效）
- [ ] 用户反馈负面（≥3 个相同问题）

### 8.2 回滚流程

```bash
# 以下以「撤回 vX.Y.Z」为例，替换成实际问题版本

# 1. 撤回 GitHub Release
gh release delete vX.Y.Z --yes

# 2. 删除标签（远端真名是 github，origin 是本地镜像，推它不发布）
git tag -d vX.Y.Z
git push github :refs/tags/vX.Y.Z

# 3. 更新 CHANGELOG.md 标记为撤回

# 4. 发布修复版本：PATCH 号**往上跳**，绝不回退复用旧号
#    src/version.py: APP_VERSION = "X.Y.(Z+1)"
```

### 8.3 回滚验证

- [ ] 用户可安装上一版本
- [ ] 数据不丢失
- [ ] 激活码仍有效

---

## 9. 发布检查清单（快速版）

```
□ 版本号已更新（src/version.py）
□ CHANGELOG.md 已更新
□ USER_GUIDE.md 已更新（如影响用户）
□ 测试全绿（python -m pytest -q）
□ Ruff 全绿（ruff check --select E9,F63,F7,F821,F822,F811,F401,F702,B018）
□ 前端 bundle 与 modules 同步（python tools/rebuild_bundle.py --check）
□ 分发物不含 assets/qc.db、license.dat、ris_config.json、db_dump.txt（打包白名单见 build/report_qc.spec）
□ 发布资产附带 .sha256 与 .sig（客户端更新为 fail-closed，缺失会被拒绝）
□ 更新闭环验收通过（§3.2「更新闭环验收」七项：产物齐全/在线/缺 sig/篡改/离线/空包）
□ 手动验收通过（核心功能 + 安全）
□ Windows 打包通过
□ macOS 打包通过
□ Git 标签已推送
□ GitHub Release 已发布
□ 官网下载页已更新
□ 发布后验证通过
```

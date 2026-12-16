# 医学影像报告质控系统 vX.Y.Z

> 发布说明模板：每次发版复制本模板，替换 X.Y.Z 与更新内容后，粘贴到 GitHub Release 描述。

## 更新内容
- （填写本次新增 / 修复的功能，例如：新增 R10 模板合规校验、监听命中即弹窗提醒）

## 下载
- **Windows**：`report_qc_setup_vX.Y.Z.exe`
- **macOS**：`ReportQcApp_vX.Y.Z.app`（Mac 未公证，见下方打开说明）

> 下载地址：https://github.com/你的用户名/report_qc_app/releases/tag/vX.Y.Z

## 安装与打开

### Windows
1. 双击 `report_qc_setup_vX.Y.Z.exe` 安装。
2. 首次运行若被 SmartScreen 拦截，点击「更多信息 → 仍运行」即可（软件免费开源、无签名，属正常提示）。

### macOS（未公证，需手动放行）
下载 `.app` 后若提示「无法验证开发者，无法打开」：
- **方式一**：右键点击 App → 「打开」→ 在弹窗中确认打开；
- **方式二**：终端执行 `xattr -cr /Applications/ReportQcApp.app` 后正常打开。

### 数据说明
- 软件**默认本地运行**，报告与样本仅存本机，**默认不上传患者数据**。
- 仍有两处网络行为，使用者须知情（详见 `docs/COMPLIANCE.md` §4.1）：
  - 启动后检查更新（访问 `api.github.com`，只带版本号与仓库路径，不含患者数据）；
    可用 `QC_UPDATE_LOCAL_DIR` 改为离线更新，或直接断网。
  - 若由管理员显式配置云端 LLM（`QC_ENGINE=api` + API Key），报告正文会发往该服务商。
    **院内部署不得开启**，除非已过伦理与安全审批。
- 样本库位于：`%APPDATA%/MedicalReportQC/`（Windows）或用户目录（macOS）。

## 免责声明
本软件为科研 / 教学辅助工具，**非医疗器械**，不替代执业医师诊断。使用风险由使用者自行承担。
许可为 **PolyForm Noncommercial License 1.0.0**（非商业免费；商业使用需另行授权，
见 `LICENSE` 与 `NOTICE.md`）。

## 反馈
误报、建议、问题请提交 GitHub Issues。

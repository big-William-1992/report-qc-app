"""
auto_updater.py — 自动下载并更新（零依赖，纯标准库）

分发模型与策略：
  macOS：源码 + .command 启动脚本。
    1) 下载 GitHub 源码 tarball（含最新发布源码）到本地缓存。
    2) 主程序退出后，由**独立进程**的安装脚本替换应用目录里的
       src/ assets/ 等文件（删除旧文件再写入新文件）。
    3) 保留用户私有数据：assets/license.dat（激活码）、logs/（日志）。
    4) 清除 macOS 隔离属性，避免无签名源码被拦截。
    5) 通过「启动星衍质控软件.command」重新启动。

  Windows：PyInstaller 打包的便携 exe（报告质控软件.exe + _internal/）。
    1) 下载 Releases 里的 report-qc-portable.zip 到本地缓存。
    2) 主程序退出后，由**独立的 PowerShell 安装器**解包并替换
       exe 与 _internal/（删除不在新包里的旧文件，清理残留）。
    3) 保留用户私有数据：assets/license.dat、logs/。
    4) 通过 报告质控软件.exe 重新启动。
    之所以用独立 PowerShell 进程（而非让 exe 自己替换自己），是为了避免
    Windows 文件锁：主 exe 退出后安装器才能安全覆盖 exe 本体。

为什么这样设计：macOS 分发绕开 Gatekeeper 对 .app 的签名/公证要求；
Windows 便携版无需安装即可替换，安装版（ReportQcSetup.exe）作为人工
兜底入口保留。两套逻辑均通过 AU_NO_LAUNCH=1 跳过重启，便于自动化测试。
"""
import datetime
import json
import os
import re
import sys
import subprocess
import threading
import hashlib
import base64
import urllib.request
from typing import Optional

APP_NAME = "星衍放射质控软件"

IS_WINDOWS = sys.platform.startswith("win")

# macOS/Linux：Releases 里的源码归档（与 Windows 便携 zip 同挂在 tag `latest`，
# 由发布流水线 git archive 产出并签名）。此前用 api.github.com 的动态 tarball
# （.../tarball/latest）——动态接口无法附带 .sha256/.sig 旁挂文件，客户端改为
# fail-closed 后该通道永远装不上，故改为可签名的 release 资产。
TARBALL_URL = ("https://github.com/big-William-1992/report-qc-app/"
               "releases/download/latest/latest.tar.gz")
# Windows：Releases 里的便携 zip（解压即得 报告质控软件.exe + _internal/）
PORTABLE_ZIP_URL = ("https://github.com/big-William-1992/report-qc-app/"
                    "releases/download/latest/report-qc-portable.zip")
RELEASE_PAGE = "https://github.com/big-William-1992/report-qc-app/releases/latest"

# ── 离线更新通道（P0 改造，2026-09-12）─────────────────────────────
# 设置 QC_UPDATE_LOCAL_DIR 为本地目录（共享盘/U盘/FTP挂载点）后，
# 程序跳过 GitHub 下载，直接从该目录读取更新包。
# 期望目录结构：
#   $QC_UPDATE_LOCAL_DIR/latest.tar.gz   (macOS / Linux)
#   $QC_UPDATE_LOCAL_DIR/latest.zip       (Windows)
#   $QC_UPDATE_LOCAL_DIR/latest.tar.gz.sha256 / .sig （必需，缺失即拒绝安装）
#   $QC_UPDATE_LOCAL_DIR/latest.zip.sha256 / .sig    （必需）
# 旁挂文件可用 tools/sign_update.py 生成（与发布流水线同一套工具）。
_UPDATE_LOCAL_DIR = os.environ.get("QC_UPDATE_LOCAL_DIR", "").strip()


def is_offline_update_mode() -> bool:
    """是否启用离线更新模式。"""
    return bool(_UPDATE_LOCAL_DIR)


def local_archive_path() -> Optional[str]:
    """离线模式下返回本地更新包路径；不存在则返回 None。"""
    if not _UPDATE_LOCAL_DIR:
        return None
    fname = "latest.zip" if IS_WINDOWS else "latest.tar.gz"
    p = os.path.join(_UPDATE_LOCAL_DIR, fname)
    return p if os.path.isfile(p) else None


def local_archive_version() -> str:
    """离线模式下返回版本号标签（用于 UI 展示）。"""
    p = local_archive_path()
    if not p:
        return "本地更新包不存在"
    try:
        mtime = os.path.getmtime(p)
        return f"{datetime.datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M')} | {os.path.getsize(p)/1e6:.0f}MB"
    except OSError:
        return "不可读"


# 更新包最大字节数（防 tar/zip 炸弹占满磁盘，2026-08-18 H4）
_MAX_ARCHIVE_BYTES = 800 * 1024 * 1024

# ── 更新包完整性/签名策略（2026-10 安全审查修复）────────────────────
# 原实现「没有 .sha256 / .sig 就跳过」= fail-open：攻击者控制更新源时，
# 最简单的绕过就是不提供签名文件；而发布流水线恰好从不产出它们，等于生产
# 环境零校验。现在改为 fail-closed：缺失即拒绝安装。
# 仅开发/内测机可显式设 QC_UPDATE_ALLOW_UNSIGNED=1 放行（默认禁止）。
# 2026-12：发布流水线已补齐旁挂文件（tools/sign_update.py 产出 .sha256/.sig，
# 私钥取自仓库 secret UPDATE_SIGNING_KEY），macOS/Linux 源码归档也改为挂在
# tag `latest` 的 release 资产上，两条在线通道均可正常验签更新。
_REQUIRE_SIGNED_UPDATE = os.environ.get(
    "QC_UPDATE_ALLOW_UNSIGNED", "0").lower() not in ("1", "true", "yes")

# 更新包验签公钥（Ed25519，2026-08-18 H4）：发布时用私钥对归档 SHA-256 摘要签名
# （base64 写入 <下载URL>.sig），客户端验签通过才允许解包执行。
# 私钥存开发机用户数据目录 ~/.medical_report_qc/update_signing_key.pem，绝不进仓库/分发物。
_UPDATE_PUBLIC_KEY_PEM = b"""-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEAtOAuNx0gjxomw2d7huXN/4eFOS9k18XDo2P8dZpoxjM=
-----END PUBLIC KEY-----
"""


def app_dir():
    """应用根目录。

    - 冻结（PyInstaller）时：exe 所在目录（报告质控软件.exe + _internal/）。
    - 源码运行时：src/auto_updater.py 的上两级。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def update_cache_dir():
    d = os.path.join(app_dir(), "update")
    os.makedirs(d, exist_ok=True)
    return d


def default_archive_name():
    """下载产物的缓存文件名（平台相关）。"""
    return "latest.zip" if IS_WINDOWS else "latest.tar.gz"


# ---- macOS 安装器（独立 Python 进程）---------------------------------------
_INSTALLER_SRC = r'''import os, sys, shutil, tarfile, subprocess, time, json

APP_DIR = sys.argv[1]
TAR = sys.argv[2]
PUBLISHED_AT = sys.argv[3] if len(sys.argv) > 3 else ""
time.sleep(3)  # 等待主程序完全退出

TMP = os.path.join(APP_DIR, "update", "_extract")
shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(TMP, exist_ok=True)
with tarfile.open(TAR) as tf:
    # 解包总大小上限（2026-08-18 H4：防 tar 炸弹占满磁盘）
    _total = sum(m.size for m in tf.getmembers() if m.isfile())
    if _total > 800 * 1024 * 1024:
        raise RuntimeError("更新包过大，已拒绝解包")
    # filter="data" 需 Python 3.12+；macOS 系统 Python（3.9）不支持会 TypeError。
    # 低版本退化为手动路径穿越防护（2026-08-18 加固）：拒绝绝对路径与 .. 逃逸。
    try:
        tf.extractall(TMP, filter="data")
    except TypeError:
        for _m in tf.getmembers():
            _n = _m.name
            if _n.startswith("/") or _n.split("/", 1)[0] in ("..", ".") or ".." in _n.split("/"):
                raise RuntimeError("不安全的更新包路径: " + _n)
        tf.extractall(TMP)
roots = [d for d in os.listdir(TMP) if os.path.isdir(os.path.join(TMP, d))]
SRC = os.path.join(TMP, roots[0]) if roots else TMP

# 空包守卫（2026-12-15 e2e 实测发现）：SRC 里一个文件都没有就直接拒绝。
# 没有它，下面的流程会把旧应用树删光、又无新文件可装，等于清空应用
# （备份 _old 也会在收尾清理时被删掉，无法回滚）。
if not any(os.path.isfile(os.path.join(dp, fn))
           for dp, _dn, fns in os.walk(SRC) for fn in fns):
    raise RuntimeError("更新包内容为空，已拒绝安装")

# 备份用户私有数据
BAK = os.path.join(APP_DIR, "update", "_bak")
shutil.rmtree(BAK, ignore_errors=True)
os.makedirs(BAK, exist_ok=True)
lic = os.path.join(APP_DIR, "assets", "license.dat")
if os.path.isfile(lic):
    shutil.copy(lic, os.path.join(BAK, "license.dat"))
# 备份用户数据库（样本库/账号库）——tarball 不含 *.db，不恢复即丢失
for _db in ("samples.db", "qc.db", "accounts.db"):
    _src_db = os.path.join(APP_DIR, "assets", _db)
    if os.path.isfile(_src_db):
        shutil.copy(_src_db, os.path.join(BAK, _db))
logs_src = os.path.join(APP_DIR, "logs")
if os.path.isdir(logs_src):
    shutil.copytree(logs_src, os.path.join(BAK, "logs"))
# 备份用户自定义规则配置（避免更新被 tarball 覆盖丢失）
rc_src = os.path.join(APP_DIR, "assets", "rules_config.json")
if os.path.isfile(rc_src):
    shutil.copy(rc_src, os.path.join(BAK, "rules_config.json"))
# 备份 RIS 直连配置（含医院库连接信息；2026-08-18 M5：安装器整删 assets，此前会丢失）
rc2_src = os.path.join(APP_DIR, "assets", "ris_config.json")
if os.path.isfile(rc2_src):
    shutil.copy(rc2_src, os.path.join(BAK, "ris_config.json"))
# 备份本地 OCR 模型（可能被用户替换为医院自训模型，或新 tarball 漏带时兜底）
ocr_src = os.path.join(APP_DIR, "assets", "ocr_models")
if os.path.isdir(ocr_src):
    shutil.copytree(ocr_src, os.path.join(BAK, "ocr_models"))

# 完整备份旧应用树（2026-08-18 M5 回滚：删除/写入任一步失败即从 _old 恢复，
# 避免更新中断后应用不可用；排除 update 防递归）
OLD = os.path.join(APP_DIR, "update", "_old")
shutil.rmtree(OLD, ignore_errors=True)
os.makedirs(OLD, exist_ok=True)
# update 防递归；adapters/saves 是训练产物（.gitattributes 已 export-ignore，
# 更新包不携带）——不排除的话安装器会把用户本地 LoRA 检查点整个删掉
EXCLUDE = {".git", ".workbuddy", "keys", "update", "adapters", "saves"}
for name in os.listdir(APP_DIR):
    if name in EXCLUDE:
        continue
    _s = os.path.join(APP_DIR, name)
    _d = os.path.join(OLD, name)
    try:
        if os.path.isdir(_s) and not os.path.islink(_s):
            shutil.copytree(_s, _d)
        else:
            shutil.copy2(_s, _d)
    except Exception:
        pass  # 日志 best-effort：独立安装器进程导不进 log_utils，绝不能反杀安装

# 删除旧文件 → 写入新文件；异常则回滚并终止安装
try:
    for name in os.listdir(APP_DIR):
        if name in EXCLUDE:
            continue
        p = os.path.join(APP_DIR, name)
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
        except Exception:
            pass  # 日志 best-effort：独立安装器进程导不进 log_utils，绝不能反杀安装
    for name in os.listdir(SRC):
        s = os.path.join(SRC, name)
        d = os.path.join(APP_DIR, name)
        try:
            if os.path.isdir(s):
                shutil.copytree(s, d)
            else:
                shutil.copy2(s, d)
        except Exception:
            pass  # 日志 best-effort：独立安装器进程导不进 log_utils，绝不能反杀安装
except Exception:
    for name in os.listdir(OLD):
        s = os.path.join(OLD, name)
        d = os.path.join(APP_DIR, name)
        try:
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            else:
                shutil.copy2(s, d)
        except Exception:
            pass  # 日志 best-effort：独立安装器进程导不进 log_utils，绝不能反杀安装
    raise

# 恢复用户私有数据
lic_bak = os.path.join(BAK, "license.dat")
if os.path.isfile(lic_bak):
    os.makedirs(os.path.join(APP_DIR, "assets"), exist_ok=True)
    shutil.copy(lic_bak, os.path.join(APP_DIR, "assets", "license.dat"))
# 恢复用户数据库（样本库/账号库）
for _db in ("samples.db", "qc.db", "accounts.db"):
    _bak_db = os.path.join(BAK, _db)
    if os.path.isfile(_bak_db):
        os.makedirs(os.path.join(APP_DIR, "assets"), exist_ok=True)
        shutil.copy(_bak_db, os.path.join(APP_DIR, "assets", _db))
logs_bak = os.path.join(BAK, "logs")
if os.path.isdir(logs_bak):
    dest = os.path.join(APP_DIR, "logs")
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(logs_bak, dest)
# 恢复用户自定义规则配置（用户版本优先，避免更新被 tarball 覆盖丢失）
rc_bak = os.path.join(BAK, "rules_config.json")
if os.path.isfile(rc_bak):
    os.makedirs(os.path.join(APP_DIR, "assets"), exist_ok=True)
    shutil.copy(rc_bak, os.path.join(APP_DIR, "assets", "rules_config.json"))
# 恢复 RIS 直连配置（2026-08-18 M5）
rc2_bak = os.path.join(BAK, "ris_config.json")
if os.path.isfile(rc2_bak):
    os.makedirs(os.path.join(APP_DIR, "assets"), exist_ok=True)
    shutil.copy(rc2_bak, os.path.join(APP_DIR, "assets", "ris_config.json"))
# 恢复 OCR 模型：仅当新版 tarball 未携带该目录时补齐（新版有则跟随新模型，不覆盖）
ocr_bak = os.path.join(BAK, "ocr_models")
ocr_dst = os.path.join(APP_DIR, "assets", "ocr_models")
if os.path.isdir(ocr_bak) and not os.path.isdir(ocr_dst):
    os.makedirs(os.path.join(APP_DIR, "assets"), exist_ok=True)
    shutil.copytree(ocr_bak, ocr_dst)

# 清除隔离属性（macOS 专属：quarantine 是 macOS 概念；Linux 无 xattr 二进制，
# 2026-12-15 CI 实测缺二进制会把安装收尾炸掉——文件其实已替换完成）
if sys.platform == "darwin":
    try:
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", APP_DIR],
                       capture_output=True, timeout=30)
    except Exception:
        pass  # 日志 best-effort：独立安装器进程导不进 log_utils，绝不能反杀安装

# 写入本地 build_info.json，记录本次更新到的发布时间，形成比对闭环
if PUBLISHED_AT:
    try:
        os.makedirs(os.path.join(APP_DIR, "assets"), exist_ok=True)
        with open(os.path.join(APP_DIR, "assets", "build_info.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"build_time": PUBLISHED_AT, "commit": "from-release"}, f)
    except Exception:
        pass  # 日志 best-effort：独立安装器进程导不进 log_utils，绝不能反杀安装

# 重新启动（测试时可设 AU_NO_LAUNCH=1 跳过，仅验证文件替换）；
# 找不到启动脚本时不回退——旧版曾回退 src/app.py（Tk 版已退役、文件不存在），静默失败无意义
if os.environ.get("AU_NO_LAUNCH") != "1":
    cmd = os.path.join(APP_DIR, "启动星衍质控软件.command")
    if os.path.exists(cmd):
        subprocess.Popen(["open", cmd])

# 清理
shutil.rmtree(TMP, ignore_errors=True)
shutil.rmtree(BAK, ignore_errors=True)
shutil.rmtree(OLD, ignore_errors=True)
try:
    os.remove(TAR)
except Exception:
    pass  # 日志 best-effort：独立安装器进程导不进 log_utils，绝不能反杀安装
'''


# ---- Windows 安装器（独立 PowerShell 进程）--------------------------------
_INSTALLER_PS_WIN = r'''
param(
    [string]$AppDir,
    [string]$Zip,
    [string]$PublishedAt = ""
)

Start-Sleep -Seconds 3

$TMP = Join-Path (Join-Path $AppDir "update") "_extract"
$BAK = Join-Path (Join-Path $AppDir "update") "_bak"
$DBG = Join-Path (Join-Path $AppDir "update") "installer_debug.log"
function Log($m) { "$m" | Add-Content -Encoding UTF8 $DBG }

New-Item -ItemType Directory -Path (Join-Path $AppDir "update") -Force | Out-Null
"START $(Get-Date) AppDir=$AppDir Zip=$Zip" | Set-Content -Encoding UTF8 $DBG

if (Test-Path $TMP) { Remove-Item $TMP -Recurse -Force }
if (Test-Path $BAK) { Remove-Item $BAK -Recurse -Force }
New-Item -ItemType Directory -Path $TMP -Force | Out-Null
New-Item -ItemType Directory -Path $BAK -Force | Out-Null

# 解包便携 zip（顶层为 报告质控软件.exe + _internal/）
# 2026-08-18 加固：先校验成员路径，拒绝绝对路径 / .. 逃逸（与 macOS tar 分支对齐），
# 防恶意 zip 或本地被替换的 update 缓存越界写出 APP_DIR。
function Assert-ZipSafe {
    param([string]$ZipPath, [string]$Dest)
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
        foreach ($entry in $zip.Entries) {
            $n = $entry.FullName -replace '/', '\'
            if ($n.StartsWith('\') -or $n -match '^[A-Za-z]:' -or ($n -split '\\' | Where-Object { $_ -eq '..' })) {
                $zip.Dispose()
                Log "ZIP UNSAFE PATH: $n"
                exit 1
            }
        }
        $zip.Dispose()
    } catch {
        Log "ZIP CHECK FAIL: $_"
        exit 1
    }
}
Assert-ZipSafe -ZipPath $Zip -Dest $TMP
try {
    Expand-Archive -Path $Zip -DestinationPath $TMP -Force -ErrorAction Stop
    $extracted = @(Get-ChildItem $TMP)
    Log "EXPAND OK items=$($extracted.Count) names=$($extracted.Name -join ',')"
} catch {
    Log "EXPAND FAIL ($_); 回退 tar.exe"
    try {
        & tar.exe -xf $Zip -C $TMP 2>&1 | Out-Null
        $extracted = @(Get-ChildItem $TMP)
        Log "TAR OK items=$($extracted.Count) names=$($extracted.Name -join ',')"
    } catch {
        Log "TAR FAIL: $_"
        exit 1
    }
}

# 永不删除的项（用户私有 / 运行时 / 密钥 / 用户数据）
$EXCLUDE = @(".git", ".workbuddy", "keys", "update", "assets", "logs")

# 备份用户私有数据：激活码 + 日志
$lic = Join-Path (Join-Path $AppDir "assets") "license.dat"
if (Test-Path $lic) { Copy-Item $lic (Join-Path $BAK "license.dat") -Force; Log "BACKUP lic OK" }
$logsSrc = Join-Path $AppDir "logs"
if (Test-Path $logsSrc) { Copy-Item $logsSrc (Join-Path $BAK "logs") -Recurse -Force; Log "BACKUP logs OK" }

# 新包顶层条目
$newItems = Get-ChildItem $TMP | Select-Object -ExpandProperty Name

# 删除旧版中：不在排除集、且不在新包顶层中的项（清理残留旧 _internal / 旧 dll 等）
foreach ($item in Get-ChildItem $AppDir) {
    if ($EXCLUDE -contains $item.Name) { continue }
    if ($newItems -contains $item.Name) { continue }
    Remove-Item $item.FullName -Recurse -Force -ErrorAction SilentlyContinue
    Log "DEL $($item.Name)"
}

# 写入新文件（覆盖 exe 与 _internal）
foreach ($item in Get-ChildItem $TMP) {
    $dest = Join-Path $AppDir $item.Name
    try {
        if ($item.PSIsContainer) {
            if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
            Copy-Item $item.FullName $dest -Recurse -Force -ErrorAction Stop
        } else {
            Copy-Item $item.FullName $dest -Force -ErrorAction Stop
        }
        Log "COPY $($item.Name) OK"
    } catch {
        Log "COPY $($item.Name) FAIL: $_"
    }
}

# 恢复用户私有数据
$licBak = Join-Path $BAK "license.dat"
if (Test-Path $licBak) {
    New-Item -ItemType Directory -Path (Join-Path $AppDir "assets") -Force | Out-Null
    Copy-Item $licBak (Join-Path (Join-Path $AppDir "assets") "license.dat") -Force
    Log "RESTORE lic OK"
}
$logsBak = Join-Path $BAK "logs"
if (Test-Path $logsBak) {
    $logsDest = Join-Path $AppDir "logs"
    if (Test-Path $logsDest) { Remove-Item $logsDest -Recurse -Force }
    Copy-Item $logsBak $logsDest -Recurse -Force
    Log "RESTORE logs OK"
}

# 记录 build_info，形成版本比对闭环
if ($PublishedAt -ne "") {
    New-Item -ItemType Directory -Path (Join-Path $AppDir "assets") -Force | Out-Null
    @{ build_time = $PublishedAt; commit = "from-release" } | ConvertTo-Json | `
        Set-Content (Join-Path (Join-Path $AppDir "assets") "build_info.json") -Encoding UTF8
    Log "BUILD_INFO written"
}

# 重新启动（AU_NO_LAUNCH=1 时跳过，仅验证文件替换）
if ($env:AU_NO_LAUNCH -ne "1") {
    $exe = Join-Path $AppDir "报告质控软件.exe"
    if (Test-Path $exe) { Start-Process -FilePath $exe }
}

# 清理
if (Test-Path $TMP) { Remove-Item $TMP -Recurse -Force }
if (Test-Path $BAK) { Remove-Item $BAK -Recurse -Force }
if (Test-Path $Zip) { Remove-Item $Zip -Force }
Log "DONE"
'''


# 各平台要下载的资产名（release 里挂的名字）
_ASSET_NAME = "report-qc-portable.zip" if IS_WINDOWS else "latest.tar.gz"

# 本次更新流程实际使用的下载地址。
# 为什么要有这个模块级变量：check_for_update() 解析出**带版本号的**资产 URL，
# 但 download() / _verify_download_sha256() / _verify_update_signature() 是三个
# 独立入口，各自调 _download_url() 时拿不到 tag/assets。不记住就会出现
# 「包从 v4.5.2 下，校验文件去 latest 取」——版本不一致时校验必然失败，
# 而且报的是「校验不通过」，排查方向会被带偏。
# 空字符串 = 尚未解析（走 _download_url 的兜底常量）。
_RESOLVED_DOWNLOAD_URL = ""


def _set_download_url(url: str) -> None:
    global _RESOLVED_DOWNLOAD_URL
    _RESOLVED_DOWNLOAD_URL = url or ""


def _download_url(tag: str = "", assets: Optional[list] = None):
    """解析更新包下载地址。

    2026-12-22：发布改成版本化 tag（vX.Y.Z）后，写死
    `releases/download/latest/...` 就只对老版本有效——一旦去掉 latest 镜像，
    新客户端会 404。这里优先用 release API 返回的 assets 里
    `browser_download_url`（GitHub 保证它指向该 tag 下的真实资产），
    拿不到再退回按 tag 拼 URL，最后才退回旧的 `latest` 常量。

    assets 结构（GitHub API）：[{"name": "report-qc-portable.zip",
                                  "browser_download_url": "https://..."}, ...]
    """
    for a in (assets or []):
        try:
            if a.get("name") == _ASSET_NAME and a.get("browser_download_url"):
                return a["browser_download_url"]
        except AttributeError:
            continue
    if tag:
        base = f"https://github.com/big-William-1992/report-qc-app/releases/download/{tag}"
        return f"{base}/{_ASSET_NAME}"
    # 无参调用（download / 两个校验函数）→ 用本次已解析的地址，保证
    # 「下载哪个包就校验哪个包的 .sha256/.sig」，不会一个走 v4.5.2 一个走 latest。
    if _RESOLVED_DOWNLOAD_URL:
        return _RESOLVED_DOWNLOAD_URL
    # 最后兜底：老路径（v4.5.1 及更早的行为），仅当从没解析过时用到
    return PORTABLE_ZIP_URL if IS_WINDOWS else TARBALL_URL


def check_for_update() -> dict:
    """检查是否有可用更新。支持在线和离线模式。

    返回：
      {"available": bool, "version": str, "source": "online"|"offline", ...}
    """
    result: dict = {"available": False, "source": "none"}

    # 离线模式
    if is_offline_update_mode():
        p = local_archive_path()
        if p:
            result["available"] = True
            result["source"] = "offline"
            result["local_path"] = p
            result["version"] = local_archive_version()
        return result

    # 在线模式：查询 GitHub Releases。
    # 2026-12-22 起发布改为版本化 tag（vX.Y.Z），`latest` 只是兼容老客户端的镜像。
    # 优先查 `releases/latest`（GitHub 按 make_latest 标记返回**最新正式版**，
    # 现在就是最新的 vX.Y.Z），再退回 tag latest 镜像。
    # 注意顺序与 12-22 之前相反：旧顺序先查 tags/latest，会让新版本永远显示成
    # 「latest」而非「v4.5.2」，医生看不到自己装的是哪一版。
    for api_url in (
        "https://api.github.com/repos/big-William-1992/report-qc-app"
        "/releases/latest",
        "https://api.github.com/repos/big-William-1992/report-qc-app"
        "/releases/tags/latest",
    ):
        try:
            req = urllib.request.Request(
                api_url,
                headers={"User-Agent": "xingyan-qc-update",
                         "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8", "ignore"))
            tag = data.get("tag_name", "")
            published = data.get("published_at", "")
            if tag:
                # 2026-12-27：`releases/latest` 会被 macOS/Linux 的 `latest-desktop`
                # 发布抢走（它在 Windows 之后发布、同样没标 make_latest:false，
                # GitHub 以最后发布的为准）。`latest-desktop` 里只有 .dmg/.AppImage，
                # 没有本平台的更新包（report-qc-portable.zip / latest.tar.gz）——
                # 拿它去拼地址必然 404。资产清单非空且不含本平台包 → 跳过换下一个源
                # （tags/latest 镜像与 vX.Y.Z 正式版都带全套资产）。
                names = {a.get("name") for a in (data.get("assets") or [])
                         if isinstance(a, dict)}
                if names and _ASSET_NAME not in names:
                    continue
                result["available"] = True
                result["source"] = "online"
                # 版本化 tag 形如 v4.5.2；老客户端拿到 "latest" 时保持原样
                # （不能盲剥首字母——tag 可能是任何字符串）。
                result["version"] = tag[1:] if re.fullmatch(r"v\d+\.\d+\.\d+", tag) else tag
                result["published_at"] = published
                url = _download_url(tag, data.get("assets"))
                _set_download_url(url)      # 供 download()/校验函数复用同一个地址
                result["download_url"] = url
                break
        except Exception:
            continue  # 网络不可用 / tag 不存在，静默降级到下一来源
    return result


def download(dest, progress_cb=None, timeout=180):
    """流式下载更新包到 dest。progress_cb(done, total) 回调（单位字节）。

    平台自动选择：macOS 下载源码 tarball，Windows 下载便携 zip。
    离线模式（QC_UPDATE_LOCAL_DIR）：从本地目录复制更新包。
    2026-08-18 加固：下载后若发布物附带 `<url>.sha256` 校验文件则强制校验，
    不匹配抛 RuntimeError 并删除（防 GitHub 被入侵/缓存被替换后执行任意代码）。
    """
    # ── 离线模式：从本地目录复制 ──
    if is_offline_update_mode():
        src = local_archive_path()
        if not src:
            raise FileNotFoundError(
                f"本地更新包不存在: {os.path.join(_UPDATE_LOCAL_DIR, 'latest' + ('.zip' if IS_WINDOWS else '.tar.gz'))}")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        # 分块复制，支持进度回调
        file_size = os.path.getsize(src)
        with open(src, "rb") as fin, open(dest, "wb") as fout:
            done = 0
            while True:
                chunk = fin.read(65536)
                if not chunk:
                    break
                fout.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, file_size)
        # 离线模式下必须校验完整性 + 签名（fail-closed，与在线模式同口径）
        _verify_local_checksum(dest, src)
        _verify_local_signature(dest, src)
        return dest

    req = urllib.request.Request(
        _download_url(),
        headers={"User-Agent": "xingyan-qc-update",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        total = int(r.headers.get("Content-Length", "0") or "0")
        done = 0
        with open(dest, "wb") as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, total)
    # 2026-08-18 H4：下载完整性 + 大小上限
    if total and done != total:
        try:
            os.remove(dest)
        except Exception:
            try:
                from .log_utils import log_quiet
            except ImportError:
                from log_utils import log_quiet
            log_quiet(__name__)
        raise RuntimeError("更新包下载不完整（大小不符），已删除，请重试")
    try:
        if os.path.getsize(dest) > _MAX_ARCHIVE_BYTES:
            try:
                os.remove(dest)
            except Exception:
                try:
                    from .log_utils import log_quiet
                except ImportError:
                    from log_utils import log_quiet
                log_quiet(__name__)
            raise RuntimeError("更新包过大（超过 800MB），已拒绝")
    except OSError:
        try:
            from .log_utils import log_quiet
        except ImportError:
            from log_utils import log_quiet
        log_quiet(__name__)
    _verify_download_sha256(dest)
    _verify_update_signature(dest)
    return dest


def _discard(path):
    """删除校验失败的更新包（删不掉也不阻断抛出）。"""
    try:
        os.remove(path)
    except Exception:
        pass


def _verify_local_checksum(dest, src):
    """离线模式：<文件名>.sha256 必须存在且匹配（fail-closed）。"""
    sha_path = src + ".sha256"
    if not os.path.isfile(sha_path):
        if _REQUIRE_SIGNED_UPDATE:
            _discard(dest)
            raise RuntimeError("本地更新包缺少 .sha256 校验文件，已拒绝安装")
        return
    try:
        with open(sha_path, "r", encoding="utf-8") as f:
            expected = f.read().strip().split()[0].lower()  # 支持 "hash  filename" 格式
        h = hashlib.sha256()
        with open(dest, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        if h.hexdigest() != expected:
            _discard(dest)
            raise RuntimeError("本地更新包校验失败（sha256 不匹配）")
    except RuntimeError:
        raise
    except Exception:
        if _REQUIRE_SIGNED_UPDATE:
            _discard(dest)
            raise RuntimeError("本地更新包 .sha256 无法读取，已拒绝安装")


def _verify_local_signature(dest, src):
    """离线模式：<文件名>.sig 必须存在并通过 Ed25519 验签（fail-closed）。"""
    sig_path = src + ".sig"
    if not os.path.isfile(sig_path):
        if _REQUIRE_SIGNED_UPDATE:
            _discard(dest)
            raise RuntimeError("本地更新包缺少 .sig 签名文件，已拒绝安装")
        return
    try:
        with open(sig_path, "r", encoding="utf-8") as f:
            sig_b64 = f.read().strip()
    except Exception:
        _discard(dest)
        raise RuntimeError("本地更新包 .sig 无法读取，已拒绝安装")
    _verify_sig_bytes(dest, sig_b64)


def _verify_download_sha256(dest):
    """校验 <下载URL>.sha256；缺失即拒绝（fail-closed）。"""
    sha_url = _download_url() + ".sha256"
    try:
        req = urllib.request.Request(sha_url, headers={"User-Agent": "xingyan-qc-update"})
        with urllib.request.urlopen(req, timeout=15) as r:
            expected_raw = r.read(4096).decode("utf-8", "ignore").strip()
    except Exception:
        if _REQUIRE_SIGNED_UPDATE:
            _discard(dest)
            raise RuntimeError("更新包缺少 .sha256 校验文件，已拒绝安装")
        return
    import re as _re
    m = _re.match(r"([0-9a-fA-F]{64})", expected_raw)
    if not m:
        if _REQUIRE_SIGNED_UPDATE:
            _discard(dest)
            raise RuntimeError("更新包 .sha256 内容无效，已拒绝安装")
        return
    expected = m.group(1).lower()
    h = hashlib.sha256()
    with open(dest, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    if h.hexdigest() != expected:
        _discard(dest)
        raise RuntimeError("更新包校验失败（sha256 不匹配），已删除，请勿安装被篡改的文件")


def _verify_sig_bytes(dest, sig_b64):
    """用内置公钥对归档的 SHA-256 摘要做 Ed25519 验签；失败即删除并抛错。"""
    h = hashlib.sha256()
    with open(dest, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    try:
        from cryptography.hazmat.primitives import serialization
        pub = serialization.load_pem_public_key(_UPDATE_PUBLIC_KEY_PEM)
        pub.verify(base64.b64decode(sig_b64), h.digest())
    except Exception:
        _discard(dest)
        raise RuntimeError("更新包签名校验失败，已删除，请勿安装来源不明的文件")


def _verify_update_signature(dest):
    """校验 <下载URL>.sig（归档 SHA-256 摘要的 Ed25519 签名，base64）。

    fail-closed：拿不到签名文件即拒绝安装。原实现「无 .sig 就跳过」使攻击者
    只需不提供签名即可绕过全部校验。
    """
    sig_url = _download_url() + ".sig"
    try:
        req = urllib.request.Request(sig_url, headers={"User-Agent": "xingyan-qc-update"})
        with urllib.request.urlopen(req, timeout=15) as r:
            sig_b64 = r.read(4096).decode("utf-8", "ignore").strip()
    except Exception:
        if _REQUIRE_SIGNED_UPDATE:
            _discard(dest)
            raise RuntimeError("更新包缺少 .sig 签名文件，已拒绝安装")
        return
    if not sig_b64:
        if _REQUIRE_SIGNED_UPDATE:
            _discard(dest)
            raise RuntimeError("更新包 .sig 内容为空，已拒绝安装")
        return
    _verify_sig_bytes(dest, sig_b64)


def make_installer(app_dir_path, archive_path):
    """写出独立安装脚本，返回脚本路径（平台相关）。"""
    if IS_WINDOWS:
        path = os.path.join(update_cache_dir(), "win_update.ps1")
        with open(path, "w", encoding="utf-8") as f:
            f.write(_INSTALLER_PS_WIN)
    else:
        path = os.path.join(update_cache_dir(), "update_install.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(_INSTALLER_SRC)
    return path


def install_and_relaunch(archive_path, published_at=None):
    """启动独立安装进程（detached）。调用方随后应退出主程序。

    - macOS：用系统 Python 运行 update_install.py。
    - Windows：用 PowerShell 运行 win_update.ps1（独立于 exe，避免文件锁）。
    """
    appdir = app_dir()
    script = make_installer(appdir, archive_path)
    if IS_WINDOWS:
        args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", script, appdir, archive_path]
        if published_at:
            args.append(published_at)
    else:
        args = [sys.executable, script, appdir, archive_path]
        if published_at:
            args.append(published_at)
    subprocess.Popen(
        args,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def download_async(dest, progress_cb=None, done_cb=None, timeout=180):
    """后台线程下载；progress_cb(done, total) 在子线程调用，done_cb(exc_or_None, dest)。"""
    def _run():
        err = None
        try:
            # 注意：不要写成 err = download(...) —— download 成功时返回 dest 路径，
            # 会被误当成异常传给 done_cb，调用方据此把成功判成失败。
            download(dest, progress_cb=progress_cb, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            err = e
        if done_cb:
            done_cb(err, dest)

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t

"""
license_store.py — 授权文件 I/O 与试用锚点的单一事实源

背景（2026-10 审查）：
  历史上存在两套授权存储 —— `src/license_utils.py` 写 `assets/license.dat`，
  `server/license_web.py` 读 `appdata/license.json`。后果是管理端的
  「延长试用 / 吊销授权」改的是 license.dat，而真正生效的 SPA 闸门读的是
  license.json —— **管理操作对实际闸门完全无效**。

本模块把两套收敛到同一个文件（appdata/license.json），并负责：
  1. 旧文件一次性迁移（license.dat 保留作回滚，不删）；
  2. 原子写 + 0600 权限；
  3. 试用起点 first_run 的**副锚点**（主文件被删也不能白拿 90 天试用）。

设计约束：
  - 纯标准库，**不 import tkinter / server**（server 端和 Tkinter 端都要能用）；
  - 所有函数显式接收路径，调用方各自持有自己的路径变量
    （测试通过 monkeypatch `license_utils._LICENSE_FILE` 隔离，必须保持可替换）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import socket
import subprocess

TRIAL_DAYS = 90

# 试用起点副锚点文件名（与 license.json 同目录）
ANCHOR_NAME = ".trial_anchor.json"

# 旧版授权文件（相对资源根目录），仅用于一次性迁移
LEGACY_REL_PATH = os.path.join("assets", "license.dat")


# ----------------------------- 路径 -----------------------------

def license_path() -> str:
    """统一授权文件路径：用户可写数据目录下的 license.json。

    放在 appdata 而不是安装目录 assets/：安装目录在自动更新时会被整体替换，
    用户授权不应随更新丢失。
    """
    import paths
    return os.path.join(paths.user_data_dir(), "license.json")


def legacy_license_path(bundle_root: str) -> str:
    return os.path.join(bundle_root, LEGACY_REL_PATH)


def anchor_path(lic_path: str) -> str:
    return os.path.join(os.path.dirname(lic_path), ANCHOR_NAME)


# ----------------------------- I/O -----------------------------

def read_license(lic_path: str) -> dict:
    """读取授权文件；不存在/损坏返回空 dict。"""
    try:
        if os.path.isfile(lic_path):
            with open(lic_path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:  # silent-except-ok: 锚点/授权文件读取失败按「无记录」处理，由上层校验兜底
        pass
    return {}


def write_license(lic_path: str, data: dict) -> None:
    """原子写 + 0600（授权文件含激活码，防同机其他账号读取）。"""
    os.makedirs(os.path.dirname(lic_path) or ".", exist_ok=True)
    tmp = lic_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, lic_path)
    try:
        os.chmod(lic_path, 0o600)
    except Exception:  # silent-except-ok: 锚点/授权文件读取失败按「无记录」处理，由上层校验兜底
        pass
    # 副锚点跟随主文件同步：删掉主文件无法重启试用
    first_run = data.get("first_run")
    if isinstance(first_run, dict) and first_run.get("date"):
        write_anchor(lic_path, first_run)
    elif isinstance(first_run, str) and first_run:
        write_anchor(lic_path, {"date": first_run, "sig": sign_date(first_run)})


def migrate_legacy(lic_path: str, bundle_root: str) -> bool:
    """把旧版 assets/license.dat 一次性并入 license.json。返回是否发生迁移。

    旧文件**保留不删**：迁移只读，出问题可直接回滚。
    """
    if os.path.isfile(lic_path):
        return False
    legacy = legacy_license_path(bundle_root)
    if not os.path.isfile(legacy):
        return False
    data = read_license(legacy)
    if not data:
        return False
    write_license(lic_path, data)
    return True


# ----------------------------- 试用锚点 -----------------------------

def read_anchor(lic_path: str):
    """读取试用起点副锚点，返回 {date, sig} 或 None。"""
    try:
        p = anchor_path(lic_path)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get("date") and data.get("sig"):
                return data
    except Exception:  # silent-except-ok: 锚点/授权文件读取失败按「无记录」处理，由上层校验兜底
        pass
    return None


def write_anchor(lic_path: str, first_run: dict) -> None:
    try:
        p = anchor_path(lic_path)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(first_run, f, ensure_ascii=False)
        os.replace(tmp, p)
        try:
            os.chmod(p, 0o600)
        except Exception:  # silent-except-ok: 锚点/授权文件读取失败按「无记录」处理，由上层校验兜底
            pass
    except Exception:  # silent-except-ok: 锚点/授权文件读取失败按「无记录」处理，由上层校验兜底
        pass


# ----------------------------- 硬件标识 -----------------------------

def stable_hw_id() -> str:
    """稳定的硬件标识：重装系统/换网卡尽量不变。

    Windows=MachineGuid / macOS=IOPlatformUUID / Linux=/etc/machine-id / 兜底=hostname。
    """
    sysname = platform.system()
    try:
        if sysname == "Windows":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Cryptography") as k:
                return winreg.QueryValueEx(k, "MachineGuid")[0].strip()
        elif sysname == "Darwin":
            out = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"]).decode()
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    return line.split('"')[3].strip()
        else:
            with open("/etc/machine-id") as f:
                return f.read().strip()
    except Exception:  # silent-except-ok: 锚点/授权文件读取失败按「无记录」处理，由上层校验兜底
        pass
    return socket.gethostname().strip() or "UNKNOWN"


def machine_id() -> str:
    """展示用短机器码（发卡 / 客服核对 / 激活码签名对象）。"""
    return hashlib.md5(stable_hw_id().encode("utf-8")).hexdigest()[:12]


# ----------------------------- 试用签名 -----------------------------
# 说明：key 由本机硬件标识派生，只能防「手改日期」这类浅层篡改，无法防
# 有能力的用户重算（离线客户端授权的固有限制）。真正的付费锚点是激活码
# 的 Ed25519 验签 —— 没有私钥无法伪造。

def _trial_hmac_key() -> bytes:
    return hashlib.sha256((stable_hw_id() + "::xingyan-trial-v1").encode("utf-8")).digest()


def sign_date(date_str: str) -> str:
    return hmac.new(_trial_hmac_key(), date_str.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_date(date_str: str, sig: str) -> bool:
    return hmac.compare_digest(sign_date(date_str), (sig or "").lower())

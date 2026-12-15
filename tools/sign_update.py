#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sign_update.py — 生成更新包的 .sha256 / .sig（发布侧签名工具）

与 src/auto_updater.py 的 fail-closed 校验一一对应：

  <归档>.sha256   内容 "<sha256hex>  <文件名>"（客户端取首个 64 位十六进制串）
  <归档>.sig      Ed25519(归档 SHA-256 摘要) 的 base64（客户端 pub.verify(sig, digest)）

用法：
  python3 tools/sign_update.py report-qc-portable.zip
  python3 tools/sign_update.py --key /path/key.pem latest.tar.gz
  UPDATE_SIGNING_KEY="$(cat key.pem)" python3 tools/sign_update.py --key-from-env a.zip b.tar.gz

签名后默认用仓库内置公钥（src/auto_updater.py::_UPDATE_PUBLIC_KEY_PEM）自检：
私钥与内置公钥不匹配即失败，避免发布出客户端永远装不上的包。
仅测试用 --no-self-check 跳过（用临时密钥验证格式/流程）。

私钥约定位置：~/.medical_report_qc/update_signing_key.pem（绝不进仓库/分发物）。
CI 从仓库 secret UPDATE_SIGNING_KEY 读取（经 --key-from-env）。
"""
import argparse
import base64
import hashlib
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

DEFAULT_KEY_PATH = os.path.expanduser(
    os.path.join("~", ".medical_report_qc", "update_signing_key.pem"))


def _load_key(key_path=None, from_env=False):
    """读取 Ed25519 私钥（PEM）。"""
    from cryptography.hazmat.primitives import serialization
    if from_env:
        raw = os.environ.get("UPDATE_SIGNING_KEY", "").strip()
        if not raw:
            raise SystemExit(
                "错误：环境变量 UPDATE_SIGNING_KEY 为空（CI 未配置该 secret？）")
        data = raw.encode("utf-8")
        what = "UPDATE_SIGNING_KEY"
    else:
        path = key_path or DEFAULT_KEY_PATH
        if not os.path.isfile(path):
            raise SystemExit(f"错误：找不到签名私钥 {path}")
        with open(path, "rb") as f:
            data = f.read()
        what = path
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"错误：{what} 不是有效的 PEM 私钥：{e}")
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit(f"错误：需要 Ed25519 私钥，得到 {type(key).__name__}")
    return key


def _embedded_public_pem():
    """仓库内置验签公钥（客户端只认它）。"""
    import auto_updater as au
    return au._UPDATE_PUBLIC_KEY_PEM


def _public_pem_of(key):
    from cryptography.hazmat.primitives import serialization
    return key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sign(archive, key, self_check=True):
    """写出 <archive>.sha256 与 <archive>.sig，返回 (sha_path, sig_path)。"""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("错误：仅支持 Ed25519 私钥")
    if not os.path.isfile(archive):
        raise SystemExit(f"错误：归档不存在 {archive}")

    if self_check:
        want = _embedded_public_pem().strip()
        got = _public_pem_of(key).strip()
        if want != got:
            raise SystemExit(
                "错误：私钥与仓库内置公钥不匹配 —— 用它签名的更新包会被客户端"
                "一律拒收。\n请核对 UPDATE_SIGNING_KEY 是否为 "
                "~/.medical_report_qc/update_signing_key.pem 对应的私钥。")

    digest = bytes.fromhex(sha256_of(archive))
    sig_b64 = base64.b64encode(key.sign(digest)).decode("ascii")

    sha_path = archive + ".sha256"
    with open(sha_path, "w", encoding="utf-8") as f:
        f.write(f"{digest.hex()}  {os.path.basename(archive)}\n")

    sig_path = archive + ".sig"
    with open(sig_path, "w", encoding="utf-8") as f:
        f.write(sig_b64 + "\n")

    return sha_path, sig_path


def verify_local(archive):
    """用内置公钥回验刚生成的旁挂文件（自检第二道）。"""
    from cryptography.hazmat.primitives import serialization
    pub = serialization.load_pem_public_key(_embedded_public_pem())
    expected = sha256_of(archive)
    try:
        with open(archive + ".sha256", "r", encoding="utf-8") as f:
            got_sha = f.read().strip().split()[0].lower()
    except OSError as e:
        raise SystemExit(f"回验失败：{archive}.sha256 不可读：{e}")
    if got_sha != expected:
        raise SystemExit(f"回验失败：{archive}.sha256 与归档不符")
    try:
        with open(archive + ".sig", "r", encoding="utf-8") as f:
            sig = base64.b64decode(f.read().strip())
        pub.verify(sig, bytes.fromhex(expected))
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"回验失败：{archive}.sig 未通过内置公钥验签（{e}）")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="生成更新包 .sha256 / .sig（发布侧签名）")
    ap.add_argument("archives", nargs="+", metavar="ARCHIVE")
    ap.add_argument("--key", help="Ed25519 私钥 PEM 路径"
                    f"（默认 {DEFAULT_KEY_PATH}）")
    ap.add_argument("--key-from-env", action="store_true",
                    help="从环境变量 UPDATE_SIGNING_KEY 读取私钥（CI 用）")
    ap.add_argument("--no-self-check", action="store_true",
                    help="跳过「私钥 ↔ 内置公钥」一致性检查（仅测试用）")
    ap.add_argument("--verify-only", action="store_true",
                    help="只回验已有旁挂文件，不重新签名")
    args = ap.parse_args(argv)

    key = None if args.verify_only else _load_key(args.key, args.key_from_env)
    rc = 0
    for archive in args.archives:
        if not args.verify_only:
            sha_path, sig_path = sign(archive, key,
                                      self_check=not args.no_self_check)
            print(f"已签名 {archive}\n  {sha_path}\n  {sig_path}")
        verify_local(archive)
        print(f"回验通过 {archive}")
    return rc


if __name__ == "__main__":
    sys.exit(main())

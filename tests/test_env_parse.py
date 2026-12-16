""".env 解析回归（2026-12-17）。

背景：`src/llm_engine.py::_load_env()` 把 `.env` 逐行 `partition("=")` 后整串取值，
**不剥行内注释**。而仓库自带的 `.env.example` 正好每一行都带 `# 说明` ——
医院按模板复制成 `.env` 后：

  QC_LLM_TIMEOUT = "30          # LLM 超时（秒）"   →  int() ValueError
  QC_API_SECRET  = "change-me-in-prod   # API 鉴权密钥"

前者让四个整型变量全部炸掉，后者把注释尾巴一起当成了密钥。
本测试锁死两件事：解析规则本身，以及**自带的 .env.example 必须能被解析成合法值**。
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_ROOT, "src"), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ⚠️ llm_engine 在 **import 时**就执行 `_load_env()`，会把仓库根 `.env` 里的键
# （PUSH_API_KEY / QC_HOST / QC_PORT / QC_CORS_ORIGINS …）写进 os.environ，
# 污染整个 pytest 会话（AGENTS.md §13）。CI 干净检出没有 .env 所以看不出来，
# 本地开发机上会静默把真实配置泄进别的测试。这里 import 前后快照并还原。
_ENV_BEFORE = dict(os.environ)
from llm_engine import parse_env_text  # noqa: E402

for _k in set(os.environ) - set(_ENV_BEFORE):
    del os.environ[_k]            # 新增键：删掉
os.environ.update(_ENV_BEFORE)    # 已有键：还原被 setdefault 之外的任何改动
del _ENV_BEFORE


class TestParseEnvText:
    def test_inline_comment_stripped(self):
        d = parse_env_text("QC_LLM_TIMEOUT=30          # LLM 超时（秒）\n")
        assert d["QC_LLM_TIMEOUT"] == "30"
        assert int(d["QC_LLM_TIMEOUT"]) == 30

    def test_hash_without_leading_space_kept(self):
        """密码 / URL fragment 里的 # 不能被当成注释。"""
        d = parse_env_text("QC_API_SECRET=a#b\nQC_URL=http://x/y#frag\n")
        assert d["QC_API_SECRET"] == "a#b"
        assert d["QC_URL"] == "http://x/y#frag"

    def test_full_line_comment_and_blank_skipped(self):
        d = parse_env_text("# 整行注释\n\nQC_ENGINE=rule\n   \n")
        assert d == {"QC_ENGINE": "rule"}

    def test_quoted_value_unquoted(self):
        d = parse_env_text('QC_ENGINE="rule"\nQC_HOST=\'127.0.0.1\'\n')
        assert d["QC_ENGINE"] == "rule"
        assert d["QC_HOST"] == "127.0.0.1"

    def test_empty_value(self):
        d = parse_env_text("QC_LLM_API_KEY=\n")
        assert d["QC_LLM_API_KEY"] == ""

    def test_value_with_spaces_no_hash(self):
        """带空格但不是注释的值要原样保留。"""
        d = parse_env_text("QC_NAME=放射 质控\n")
        assert d["QC_NAME"] == "放射 质控"


class TestShippedEnvExample:
    """仓库自带的模板必须「复制即可用」—— 这是给医院部署照抄的。"""

    def _parse_example(self):
        path = os.path.join(_ROOT, ".env.example")
        assert os.path.isfile(path), ".env.example 不见了（部署模板是交付物的一部分）"
        with open(path, encoding="utf-8") as fh:
            return parse_env_text(fh.read())

    def test_no_value_contains_comment_artifact(self):
        for k, v in self._parse_example().items():
            assert "#" not in v, f"{k} 的值里还带着注释：{v!r}"

    def test_integer_vars_parse(self):
        d = self._parse_example()
        for k in ("QC_LLM_TIMEOUT", "QC_LLM_MAX_RETRIES", "QC_API_TTL", "QC_OCR_MAX_BYTES"):
            assert k in d, f"模板缺 {k}"
            int(d[k])          # 解析不了就是模板/解析器不一致

    def test_no_duplicate_keys(self):
        """`_load_env` 用 setdefault，同名键第二次出现会被静默忽略。

        模板曾同时定义云端与本地两套 QC_LLM_BASE_URL —— 生效的是先出现的云端那份，
        「本地 ollama」整段是死的。
        """
        path = os.path.join(_ROOT, ".env.example")
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        keys = []
        for line in lines:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            keys.append(s.partition("=")[0].strip())
        dup = {k for k in keys if keys.count(k) > 1}
        assert not dup, f".env.example 有重复键（后出现的会被静默忽略）：{sorted(dup)}"

    def test_no_guessable_secret(self):
        """AGENTS.md §11：禁止可猜的默认密钥。模板里也不能放。"""
        d = self._parse_example()
        assert "change-me" not in d.get("QC_API_SECRET", ""), (
            "模板不该给 QC_API_SECRET 填可猜值；留空走自动随机生成，或让部署方填强随机串")

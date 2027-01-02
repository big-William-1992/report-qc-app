# -*- coding: utf-8 -*-
"""OCR 置信度 / 分块识别 / 来源标记（2027-01-02）回归测试。"""
import json
import os
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_ROOT, "src"), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ocr_provider as O  # noqa: E402


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def test_confidence_metrics_and_gate():
    entries = [
        {"text": "a", "score": 0.90, "box": _box(0, 0, 10, 10)},
        {"text": "b", "score": 0.68, "box": _box(0, 20, 10, 30)},
        {"text": "c", "score": 0.55, "box": _box(0, 40, 10, 50)},
    ]
    conf = O._confidence_of(entries, gate=0.78)
    assert conf["total_lines"] == 3
    assert conf["avg"] == round((0.90 + 0.68 + 0.55) / 3, 4)
    assert conf["min"] == 0.55
    assert conf["low_lines"] == 2          # < 0.70
    assert conf["confident"] is False     # avg < 0.78 且低置信占比过高
    ok = O._confidence_of([{"text": "x", "score": 0.9, "box": _box(0, 0, 5, 5)}], gate=0.78)
    assert ok["confident"] is True
    assert O._confidence_of([], gate=0.78)["confident"] is False


def test_sort_dedupe_overlap_duplicate():
    dup1 = {"text": "右肺上叶见结节", "score": 0.90, "box": _box(10, 100, 200, 130)}
    dup2 = {"text": "右肺上叶见结节", "score": 0.88, "box": _box(12, 102, 201, 132)}
    other = {"text": "大小约 2.4cm", "score": 0.85, "box": _box(10, 140, 180, 170)}
    out = O._sort_dedupe_entries([other, dup2, dup1])
    assert [e["text"] for e in out] == ["右肺上叶见结节", "大小约 2.4cm"]


def test_ocr_image_detailed_tiles_long_image_and_dedupes(monkeypatch):
    """长图 > trigger 时分块识别：相邻块重叠里的同一行只保留一次。"""
    calls = []

    class _FakeEngine:
        def __call__(self, arr):
            h = arr.shape[0]
            calls.append(h)
            if len(calls) == 1:
                res = [
                    [_box(5, 20, 200, 50), "第一行文字", 0.90],
                    [_box(5, 145, 200, 158), "边界重叠行", 0.86],
                ]
            else:
                res = [
                    [_box(5, 5, 200, 18), "边界重叠行", 0.86],
                    [_box(5, 120, 200, 150), "第三行文字", 0.92],
                ]
            return res, [0.01]

    monkeypatch.setattr(O, "_get_engine", lambda: _FakeEngine())
    monkeypatch.setattr(O, "OCR_TILE_TRIGGER_H", 100)
    monkeypatch.setattr(O, "OCR_TILE_MAX_H", 160)
    monkeypatch.setattr(O, "OCR_TILE_OVERLAP", 20)
    import numpy as np
    arr = np.full((300, 240, 3), 255, dtype=np.uint8)
    out = O.ocr_image_detailed(arr)
    assert len(calls) == 2, "300px 高、块高 160、重叠 20 应切成 2 块"
    assert out["text"].splitlines() == ["第一行文字", "边界重叠行", "第三行文字"]
    assert out["confidence"]["total_lines"] == 3
    assert out["confidence"]["avg"] == round((0.90 + 0.86 + 0.92) / 3, 4)
    assert out["confidence"]["confident"] is True


def test_screen_capture_source_endpoint_roundtrip(monkeypatch):
    """截屏来源 PUT：校验 mode/字段，保存到配置并清空 SHOT 缓存。"""
    from fastapi import HTTPException
    from server.routes import route_screen as rs

    cfg = {}
    monkeypatch.setattr(rs, "load_ocr_config", lambda: cfg)
    monkeypatch.setattr(rs, "save_ocr_config", lambda c: cfg.update(c))
    rs.SHOT["img"] = object()
    r = rs.screen_capture_source_put(
        {"mode": "window", "window_id": "12345", "label": "PACS · 报告窗口"})
    assert r["ok"] is True
    assert cfg["capture"]["mode"] == "window"
    assert cfg["capture"]["window_id"] == "12345"
    assert rs.SHOT["img"] is None, "切换来源后缓存截图必须失效"
    with pytest.raises(HTTPException) as ei:
        rs.screen_capture_source_put({"mode": "window"})
    assert ei.value.status_code == 400
    with pytest.raises(HTTPException) as ei2:
        rs.screen_capture_source_put({"mode": "bogus"})
    assert ei2.value.status_code == 400


def test_save_sample_records_source_and_confidence(tmp_path):
    import samplelib
    db = str(tmp_path / "samples.db")
    samplelib.init_db(db)
    sid = samplelib.save_sample(
        "检查所见：右肺上叶见结节。\n诊断印象：右肺上叶结节。",
        {"patient": "张三", "gender": "男"}, [], {},
        path=db, source="ocr_screen", ocr_confidence=0.83456)
    s = samplelib.get_sample(sid, path=db)
    assert s["source"] == "ocr_screen"
    assert abs(float(s["ocr_confidence"]) - 0.8346) < 1e-3


def test_frontend_has_source_gate_and_capture_selector():
    html = open(os.path.join(_ROOT, "web", "static", "index.html"), encoding="utf-8").read()
    assert 'id="ocrCaptureSel"' in html and "ocrChangeCaptureSource()" in html
    ocr_js = open(os.path.join(_ROOT, "web", "static", "js", "modules", "ocr.js"), encoding="utf-8").read()
    assert "confident === false" in ocr_js, "OCR 低置信必须跳过自动入库"
    assert "setReportSource" in ocr_js and "ocr_screen" in ocr_js and "ocr_file" in ocr_js
    assert "/api/v1/screen/capture-source" in ocr_js
    qc_js = open(os.path.join(_ROOT, "web", "static", "js", "modules", "qc.js"), encoding="utf-8").read()
    assert "source:    getReportSource().source" in qc_js
    assert "ocr_confidence: getReportSource().ocr_confidence" in qc_js

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Checks runner tests: status, markdown, and doc_checks/reuse integration."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
RUNNER = KIT / "checks" / "run.py"
DOC_TEMPLATE = KIT / "checks" / "template" / "doc_checks"


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(RUNNER), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


def test_status_on_non_git() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        r = run(["--status", "--target", str(p)])
        assert r.returncode == 1, r.stdout + r.stderr
        assert "缺 7 项" in r.stdout, r.stdout


def test_generic_arch_template_no_kb_coupling() -> None:
    """通用模板不强绑定 kb/ 目录，非 Python 项目不报规则空转。"""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "tools").mkdir()
        shutil.copytree(KIT / "checks" / "template" / "eng_checks", p / "tools" / "eng_checks")
        shutil.copy2(KIT / "checks" / "template" / "layer_rules.toml", p / "layer_rules.toml")
        r = subprocess.run(
            [sys.executable, "-m", "tools.eng_checks", "--arch"],
            cwd=str(p),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        assert r.returncode == 0, r.stdout + r.stderr


def test_gate_new_tools_and_multi_segment_test_cmd() -> None:
    """验证 read_file/edit_file 映射、多段测试命令与 python.exe 识别。"""
    sys.path.insert(0, str(KIT / "scripts"))
    import gate_core

    assert gate_core.test_cmd("cd backend && pytest -q")
    assert gate_core.test_cmd(r'D:\python\python.exe -m pytest tests/')
    assert gate_core.test_cmd("uv run pytest")
    assert not gate_core.test_cmd("npm run build")


def test_markdown_unclosed_fence() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "README.md").write_text("# x\n\n```python\nprint(1)\n", encoding="utf-8")
        r = run(["--mode", "all", "--target", str(p)])
        assert r.returncode == 1, r.stdout + r.stderr
        assert "代码块未闭合" in r.stdout, r.stdout


def test_markdown_clean() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "README.md").write_text("# x\n\nhello\n", encoding="utf-8")
        r = run(["--mode", "all", "--target", str(p)])
        assert r.returncode == 0, r.stdout + r.stderr


def test_reuse_requires_audit_section() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "tools").mkdir()
        shutil.copytree(DOC_TEMPLATE, p / "tools" / "doc_checks")
        docs = p / "docs" / "tech"
        docs.mkdir(parents=True)
        (docs / "2026-01-01-design.md").write_text(
            "# 技术方案\n\n## 方案\n\n这里没有复用调研表。\n",
            encoding="utf-8",
        )
        r = subprocess.run(
            [sys.executable, "-m", "tools.doc_checks", "--all"],
            cwd=str(p),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        assert r.returncode == 1, r.stdout + r.stderr
        assert "复用调研" in r.stdout, r.stdout


def test_gate_stop_checks_hint() -> None:
    """The Stop hook must actually find checks/run.py inside the plugin."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        plugin = root / "execution-gate"
        shutil.copytree(KIT, plugin)
        project = root / "project"
        project.mkdir()
        (project / ".git").mkdir()
        env = dict(os.environ)
        env["GATE_HOME"] = str(plugin)
        env["PLUGIN_ROOT"] = str(plugin)
        env["GATE_STATE_DIR"] = str(plugin / "data")
        env["GATE_LOG_DIR"] = str(plugin / "data")
        env["GATE_RULES_FILE"] = str(plugin / "rules" / "AGENTS.md")
        r = subprocess.run(
            [sys.executable, str(plugin / "scripts" / "agate.py"), "stop"],
            cwd=str(project),
            input=json.dumps({"conversationId": "checks-hint"}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=30,
        )
        assert "checks" in r.stderr and "run.py" in r.stderr, r.stderr + r.stdout


def main() -> int:
    tests = [
        test_status_on_non_git,
        test_markdown_unclosed_fence,
        test_markdown_clean,
        test_reuse_requires_audit_section,
        test_gate_stop_checks_hint,
    ]
    passed = 0
    for test in tests:
        try:
            test()
            print(f"PASS  {test.__name__}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL  {test.__name__}: {exc}")
    print(f"{passed} passed, {len(tests) - passed} failed")
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    raise SystemExit(main())

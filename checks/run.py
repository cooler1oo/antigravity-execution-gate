#!/usr/bin/env python3
"""全局检查入口：给任意项目装规则、查规则、跑规则。

  --target DIR  目标项目（默认当前目录）
  --mode         arch | all       跑检查
  --status                        查规则装没装（缺一项就退出码非 0）
  --install                       把规则装进目标项目（模板 + 三个 git 钩子）

为什么要有 --status：装了没装靠人记，跟没装一样。查得出来才算数。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}
PLACEHOLDERS = ("<!-- PART", "TODO(生成)", "待补")
HOOKS = ("pre-commit", "commit-msg", "pre-push")
SIGNED_FILE = HERE.parent / "adopted.json"
FILES = (
    ".pre-commit-config.yaml",
    "layer_rules.toml",
    "tools/eng_checks",
    "tools/doc_checks",
)


def markdown_problems(target: Path) -> list[str]:
    out: list[str] = []
    for path in sorted(target.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = path.relative_to(target).as_posix()
        if text.count("```") % 2:
            out.append(f"{rel}: 代码块未闭合")
        for i, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if s.startswith("|") and not s.endswith("|"):
                out.append(f"{rel}:{i}: 表格行未以 | 结尾")
        for token in PLACEHOLDERS:
            if token in text:
                out.append(f"{rel}: 残留占位符 {token}")
    return out


def run_project_tool(target: Path, mode: str) -> int | None:
    if not (target / "tools" / "eng_checks" / "__init__.py").is_file():
        return None
    flag = "--arch" if mode == "arch" else "--all"
    print(f"[checks] 用项目自带工具：{flag}")
    return subprocess.run(
        [sys.executable, "-m", "tools.eng_checks", flag], cwd=target
    ).returncode


def status(target: Path) -> int:
    missing: list[str] = []
    hooks = target / ".git" / "hooks"
    for name in HOOKS:
        mark = "✓" if (hooks / name).is_file() else "✗"
        print(f"  钩子 {name:<12} {mark}")
        if mark == "✗":
            missing.append(f"钩子 {name}")
    for rel in FILES:
        mark = "✓" if (target / rel).exists() else "✗"
        print(f"  文件 {rel:<24} {mark}")
        if mark == "✗":
            missing.append(f"文件 {rel}")
    pyproject = target / "pyproject.toml"
    if pyproject.is_file():
        has_mypy = "[tool.mypy]" in pyproject.read_text(
            encoding="utf-8", errors="replace"
        )
        print(f"  配置 [tool.mypy]            {'✓' if has_mypy else '✗'}")
        if not has_mypy:
            missing.append("配置 [tool.mypy]")
    if missing:
        print(f"[checks] 缺 {len(missing)} 项，请跑 --install")
        return 1
    print("[checks] 规则已就位")
    return 0


def install(target: Path) -> int:
    if not (target / ".git").is_dir():
        print("[checks] 目标还不是 git 仓库，先 git init")
        return 2
    for name in (".pre-commit-config.yaml", "layer_rules.toml"):
        shutil.copy2(TEMPLATE / name, target / name)
        print(f"  写入 {name}")
    for pkg in ("eng_checks", "doc_checks"):
        dest = target / "tools" / pkg
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(TEMPLATE / pkg, dest, ignore=shutil.ignore_patterns("__pycache__"))
        print(f"  写入 tools/{pkg}/")
    cmd = [sys.executable, "-m", "pre_commit", "install"]
    for hook in HOOKS:
        cmd += ["--hook-type", hook]
    # Antigravity/WS may not expose git on PATH even though the repo exists.
    # pre-commit shells out to `git`; prepend common Windows install dirs.
    env = os.environ.copy()
    if not shutil.which("git"):
        for git_dir in (r"C:\Program Files\Git\cmd", r"C:\Program Files\Git\bin",
                        os.path.expanduser(r"~\AppData\Local\Programs\Git\cmd")):
            if os.path.isfile(os.path.join(git_dir, "git.exe")):
                env["PATH"] = git_dir + os.pathsep + env.get("PATH", "")
                break
    code = subprocess.run(cmd, cwd=target, env=env).returncode
    print(f"[checks] 钩子安装退出码={code}")
    if code != 0:
        print("[checks] 钩子安装未成功，不写入已签字记录（请先安装 pre-commit 后重试）")
        return code
    _sign(str(target))

    # 仅在已有 pyproject.toml（Python 项目）且缺少 [tool.mypy] 时补最小配置，
    # 绝不覆盖项目已有设置，也不强行给非 Python 项目创建 pyproject.toml。
    pyproject = target / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8")
        if "[tool.mypy]" not in text:
            block = (
                "\n[tool.mypy]\n"
                "python_version = \"3.10\"\n"
                "ignore_missing_imports = true\n"
                "disallow_untyped_defs = true\n"
                "disallow_incomplete_defs = true\n"
                "warn_return_any = true\n"
                "check_untyped_defs = true\n"
            )
            pyproject.write_text(text + block, encoding="utf-8")
            print("  补写 [tool.mypy]")
    return code


def _sign(path: str) -> None:
    """在仓库外记一笔「该项目已声明接入」。没这笔记录就只能提示、不能拦。"""
    import json
    data: dict[str, object] = {}
    try:
        with SIGNED_FILE.open(encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            data = loaded
    except (OSError, ValueError):
        pass
    data[os.path.normcase(path)] = True
    SIGNED_FILE.parent.mkdir(parents=True, exist_ok=True)
    SIGNED_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default=".")
    ap.add_argument("--mode", choices=["arch", "all"], default="arch")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--install", action="store_true")
    args = ap.parse_args()
    target = Path(args.target).resolve()
    if not target.is_dir():
        print(f"[checks] 目标不是目录：{target}")
        return 2
    if args.install:
        return install(target)
    if args.status:
        return status(target)

    code = run_project_tool(target, args.mode)
    if code is not None:
        return code
    # 项目自带文档检查时直接调用，避免重复实现。
    if (target / "tools" / "doc_checks" / "__init__.py").is_file():
        print("[checks] 用项目自带文档检查")
        return subprocess.run(
            [sys.executable, "-m", "tools.doc_checks", "--all"], cwd=target
        ).returncode

    problems = markdown_problems(target)
    if not problems:
        print(f"[checks] 通用检查通过：{target}")
        return 0
    for item in problems:
        print(item)
    print(f"[checks] {len(problems)} 处不合规")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # 内部错误与「缺项」分开：退出码 3
        sys.stderr.write("checks internal error: %s\n" % type(exc).__name__)
        sys.exit(3)

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66

"""Run each unittest module in an isolated process, in parallel."""

from __future__ import annotations

import argparse
import concurrent.futures
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def _run_module(module: str, root: Path, temp_root: Path) -> tuple[str, int, float, str]:
    module_dir = temp_root / module
    module_dir.mkdir()
    env = os.environ.copy()
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("PYTHONFAULTHANDLER", "1")
    env["TILESET_CONFIG_DIR"] = str(module_dir / "config")
    env["XDG_CONFIG_HOME"] = str(module_dir / "xdg")
    tests_path = str(root / "tests")
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (tests_path, env.get("PYTHONPATH", "")) if part
    )

    started = time.monotonic()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            f"{module}.py",
            "-v",
        ],
        cwd=root,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    return module, result.returncode, time.monotonic() - started, result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workers",
        type=int,
        default=min(6, os.cpu_count() or 1),
        help="maximum number of test modules to run at once (default: up to 6)",
    )
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least 1")

    root = Path(__file__).resolve().parents[1]
    modules = sorted(path.stem for path in (root / "tests").glob("test_*.py"))
    if not modules:
        print("No test modules found under tests/.", file=sys.stderr)
        return 1

    failures: list[tuple[str, int, str]] = []
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tmm-parallel-tests-") as temp_dir:
        temp_root = Path(temp_dir)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(_run_module, module, root, temp_root): module
                for module in modules
            }
            for completed, future in enumerate(
                concurrent.futures.as_completed(futures), start=1
            ):
                module, returncode, duration, output = future.result()
                if returncode:
                    failures.append((module, returncode, output))
                    print(
                        f"[{completed}/{len(modules)}] FAIL {module} "
                        f"({duration:.1f}s)",
                        flush=True,
                    )
                else:
                    print(
                        f"[{completed}/{len(modules)}] PASS {module} "
                        f"({duration:.1f}s)",
                        flush=True,
                    )

    for module, returncode, output in failures:
        print(f"\n===== {module} failed (exit {returncode}) =====\n{output}")

    duration = time.monotonic() - started
    passed = len(modules) - len(failures)
    print(
        f"\nParallel unittest run: {passed}/{len(modules)} modules passed "
        f"in {duration:.1f}s."
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

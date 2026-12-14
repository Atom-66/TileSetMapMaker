#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Build a native Windows executable or Linux AppImage."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Optional
from tileset_map_maker.version import APP_AUTHOR, APP_COPYRIGHT, APP_LICENSE_SPDX, APP_VERSION


ROOT = Path(__file__).resolve().parent
APP_NAME = "TileSetMapMaker"
LICENSE_DOCS = ("LICENSE", "THIRD_PARTY_NOTICES.md", "AUTHORS.md")


def _resolve_license_doc(doc: str) -> Path:
    doc_path = ROOT / doc
    if doc_path.is_file():
        return doc_path
    fallback = Path(__file__).resolve().parent / doc
    if fallback.is_file():
        return fallback
    raise RuntimeError(f"Brak wymaganego pliku licencyjnego: {doc}")


def _license_add_data_args() -> list[str]:
    args: list[str] = []
    for doc in LICENSE_DOCS:
        doc_path = _resolve_license_doc(doc)
        args.extend(["--add-data", f"{doc_path}{os.pathsep}."])
    return args


def _copy_license_docs(target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    for doc in LICENSE_DOCS:
        doc_path = _resolve_license_doc(doc)
        shutil.copy2(doc_path, target_dir / doc)


def build_native_core() -> Optional[Path]:
    """Compiles the Rust Core PyO3 extension (`tmm_native`) and installs it into `tileset_map_maker/`."""
    native_dir = ROOT / "native"
    cargo_toml = native_dir / "Cargo.toml"
    require_native = os.environ.get("TMM_REQUIRE_NATIVE", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if not cargo_toml.is_file():
        if require_native:
            raise RuntimeError("Missing native/Cargo.toml for Rust Core build.")
        return None

    cargo_bin = shutil.which("cargo")
    if not cargo_bin:
        msg = "Rust toolchain (cargo) not found; skipping native Rust Core compilation."
        if require_native:
            raise RuntimeError(msg)
        print(f"Warning: {msg}", file=sys.stderr)
        return None

    print("Building Rust Core (tmm_native) in release mode...")
    subprocess.run([cargo_bin, "build", "--release"], cwd=native_dir, check=True)

    release_dir = native_dir / "target" / "release"
    if os.name == "nt":
        src = release_dir / "tmm_native.dll"
        dst = ROOT / "tileset_map_maker" / "tmm_native.pyd"
    elif sys.platform == "darwin":
        src = release_dir / "libtmm_native.dylib"
        dst = ROOT / "tileset_map_maker" / "tmm_native.so"
    else:
        src = release_dir / "libtmm_native.so"
        dst = ROOT / "tileset_map_maker" / "tmm_native.so"

    if not src.is_file():
        raise RuntimeError(f"Expected compiled Rust Core library not found: {src}")

    shutil.copy2(src, dst)
    print(f"Installed Rust Core binary: {dst}")
    return dst


def _native_pyinstaller_args(native_path: Optional[Path]) -> list[str]:
    if native_path is None or not native_path.is_file():
        return []
    return [
        "--add-binary",
        f"{native_path}{os.pathsep}tileset_map_maker",
        "--hidden-import",
        "tileset_map_maker.tmm_native",
    ]


def build_source_archive() -> Path:
    """Creates a GPL-compliant corresponding source archive for the current release."""
    output = ROOT / "dist" / f"{APP_NAME}-{APP_VERSION}-src.tar.gz"
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = f"{APP_NAME}-{APP_VERSION}"

    include_files = [
        "LICENSE",
        "LICENSE.pl.md",
        "THIRD_PARTY_NOTICES.md",
        "AUTHORS.md",
        "CONTRIBUTING.md",
        "CONTRIBUTING.pl.md",
        "CHANGELOG.md",
        "CHANGELOG.pl.md",
        "SECURITY.md",
        "SECURITY.pl.md",
        "RELEASING.md",
        "RELEASING.pl.md",
        "LICENSE_AUDIT.md",
        "README.md",
        "README.pl.md",
        "pyproject.toml",
        "requirements-build.txt",
        "TileSetMapMaker.spec",
        "run_app.py",
        "build.py",
        "build-linux.sh",
        "build-windows.sh",
        "build-windows.bat",
    ]
    include_dirs = [
        "tileset_map_maker",
        "native",
        "benchmarks",
        "icons",
        "packaging",
        "schema",
        "scripts",
        "tests",
        ".github",
    ]

    with tarfile.open(output, "w:gz") as tf:
        for rel in include_files:
            p = ROOT / rel
            if p.is_file():
                tf.add(p, arcname=f"{prefix}/{rel}")
        for rel_dir in include_dirs:
            d = ROOT / rel_dir
            if not d.is_dir():
                continue
            for item in sorted(d.rglob("*")):
                if (
                    "__pycache__" in item.parts
                    or "target" in item.parts
                    or item.suffix in {".pyc", ".so", ".pyd", ".dll", ".dylib"}
                ):
                    continue
                if item.is_file():
                    tf.add(item, arcname=f"{prefix}/{item.relative_to(ROOT).as_posix()}")
        gen_samples = ROOT / "sample_assets" / "generate_samples.py"
        if gen_samples.is_file():
            tf.add(gen_samples, arcname=f"{prefix}/sample_assets/generate_samples.py")

    print(f"\nGotowe (archiwum źródłowe GPL): {output}")
    return output


def _generate_windows_icon(target_ico: Path) -> Optional[Path]:
    """Generates a crisp multi-resolution Windows .ico from icons/outline/map.svg."""
    svg_path = ROOT / "icons" / "outline" / "map.svg"
    if not svg_path.is_file():
        return None
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PIL import Image
        from PyQt6.QtCore import QByteArray, QRectF, Qt
        from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath
        from PyQt6.QtSvg import QSvgRenderer

        _app = QGuiApplication.instance() or QGuiApplication([])
        svg_text = svg_path.read_text(encoding="utf-8").replace("currentColor", "#ffffff")
        renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
        if not renderer.isValid():
            return None

        img = QImage(256, 256, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(8, 8, 240, 240), 44, 44)
        painter.fillPath(path, QColor("#2563eb"))
        renderer.render(painter, QRectF(44, 44, 168, 168))
        painter.end()

        target_ico.parent.mkdir(parents=True, exist_ok=True)
        png_tmp = target_ico.with_suffix(".png")
        img.save(str(png_tmp), "PNG")
        pil_img = Image.open(png_tmp).convert("RGBA")
        pil_img.save(
            target_ico,
            format="ICO",
            sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
        png_tmp.unlink(missing_ok=True)
        return target_ico if target_ico.is_file() else None
    except Exception as exc:
        print(f"Ostrzeżenie: nie udało się wygenerować ikony EXE ({exc})", file=sys.stderr)
        return None


def _write_windows_version_file(target_path: Path) -> Path:
    """Generate a PyInstaller VSVersionInfo file for the current APP_VERSION."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    numeric_parts = [p.split("-", 1)[0] for p in APP_VERSION.split(".")][:3]
    while len(numeric_parts) < 3:
        numeric_parts.append("0")
    ver_tuple = ", ".join(numeric_parts)
    target_path.write_text(
        "VSVersionInfo(\n"
        "  ffi=FixedFileInfo(\n"
        f"    filevers=({ver_tuple}, 0),\n"
        f"    prodvers=({ver_tuple}, 0),\n"
        "    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,\n"
        "    date=(0, 0)),\n"
        "  kids=[StringFileInfo([StringTable('040904E4', [\n"
        "    StringStruct('ProductName', 'TileSet Map Maker'),\n"
        f"    StringStruct('ProductVersion', '{APP_VERSION}'),\n"
        f"    StringStruct('FileVersion', '{APP_VERSION}'),\n"
        f"    StringStruct('CompanyName', '{APP_AUTHOR}'),\n"
        f"    StringStruct('LegalCopyright', '{APP_COPYRIGHT}. Licensed under {APP_LICENSE_SPDX} (bundled with PyQt6 under GPL-3.0).'),\n"
        "    StringStruct('FileDescription', 'TileSet Map Maker')])]),\n"
        "    VarFileInfo([VarStruct('Translation', [0x409, 1252])])]\n"
        ")\n",
        encoding="utf-8",
    )
    return target_path


def _find_inno_setup_iscc() -> Optional[str]:
    """Locate Inno Setup compiler (ISCC.exe) on Windows."""
    env_iscc = os.environ.get("INNO_SETUP_ISCC", "").strip()
    if env_iscc and os.path.isfile(env_iscc):
        return env_iscc
    for candidate in ("ISCC", "iscc", "ISCC.exe"):
        found = shutil.which(candidate)
        if found:
            return found
    for pf_env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(pf_env, "").strip()
        if not base:
            continue
        for rel in (
            os.path.join("Inno Setup 6", "ISCC.exe"),
            os.path.join("Programs", "Inno Setup 6", "ISCC.exe"),
        ):
            p = os.path.join(base, rel)
            if os.path.isfile(p):
                return p
    return None


def build_executable() -> Path:
    if os.name != "nt":
        raise RuntimeError("Plik EXE należy budować w systemie Windows.")

    native_path = build_native_core()
    spec_dir = ROOT / "build" / "windows-spec"
    spec_dir.mkdir(parents=True, exist_ok=True)
    version_file = _write_windows_version_file(spec_dir / "build-version.txt")
    ico_path = _generate_windows_icon(spec_dir / "TileSetMapMaker.ico")
    icon_args = ["--icon", str(ico_path)] if ico_path else []
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--windowed",
            "--onefile",
            "--name",
            APP_NAME,
            "--workpath",
            str(ROOT / "build" / "windows-exe"),
            "--specpath",
            str(spec_dir),
            "--version-file",
            str(version_file),
            *icon_args,
            "--add-data",
            f"{ROOT / 'icons'}{os.pathsep}icons",
            *_native_pyinstaller_args(native_path),
            *_license_add_data_args(),
            str(ROOT / "run_app.py"),
        ],
        cwd=ROOT,
        check=True,
    )
    _copy_license_docs(ROOT / "dist")
    built_exe = ROOT / "dist" / f"{APP_NAME}.exe"
    print(f"\nGotowe: {built_exe}")
    return built_exe


def build_windows_installer(source_exe: Optional[Path] = None) -> Path:
    """Compile the Windows Inno Setup installer reusing the built TileSetMapMaker.exe."""
    if os.name != "nt":
        raise RuntimeError("Instalator Windows należy budować w systemie Windows.")

    iscc = _find_inno_setup_iscc()
    if not iscc:
        raise RuntimeError(
            "Nie znaleziono kompilatora Inno Setup (ISCC.exe). "
            "Zainstaluj Inno Setup 6 lub ustaw zmienną INNO_SETUP_ISCC."
        )

    exe_path = source_exe or (ROOT / "dist" / f"{APP_NAME}.exe")
    if not exe_path.is_file():
        exe_path = build_executable()

    iss_path = ROOT / "packaging" / "windows" / "TileSetMapMaker.iss"
    if not iss_path.is_file():
        raise RuntimeError(f"Brak skryptu Inno Setup: {iss_path}")

    spec_dir = ROOT / "build" / "windows-spec"
    ico_path = spec_dir / "TileSetMapMaker.ico"
    if not ico_path.is_file():
        generated = _generate_windows_icon(ico_path)
        if generated is None:
            raise RuntimeError("Nie udało się wygenerować ikony instalatora Windows (.ico).")
        ico_path = generated

    installer_staging = ROOT / "build" / "windows-installer"
    installer_staging.mkdir(parents=True, exist_ok=True)
    dist_marker = installer_staging / "distribution.json"
    dist_marker.write_text(
        '{\n'
        '  "variant": "windows_installed",\n'
        '  "installer": "inno_setup",\n'
        '  "executable": "TileSetMapMaker.exe",\n'
        f'  "version": "{APP_VERSION}"\n'
        '}\n',
        encoding="utf-8",
    )

    out_dir = ROOT / "dist"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_base = f"{APP_NAME}-{APP_VERSION}-Windows-x86_64-Setup"

    subprocess.run(
        [
            iscc,
            f"/DMyAppVersion={APP_VERSION}",
            f"/DMySourceExe={exe_path}",
            f"/DMyDistributionJson={dist_marker}",
            f"/DMyIconFile={ico_path}",
            f"/DMyOutputDir={out_dir}",
            f"/DMyOutputBaseFilename={out_base}",
            str(iss_path),
        ],
        cwd=ROOT,
        check=True,
    )
    setup_exe = out_dir / f"{out_base}.exe"
    if not setup_exe.is_file() or setup_exe.stat().st_size == 0:
        raise RuntimeError(f"Inno Setup nie utworzył instalatora: {setup_exe}")
    print(f"\nGotowe (instalator Windows): {setup_exe}")
    return setup_exe


def build_appimage() -> None:
    if not sys.platform.startswith("linux"):
        raise RuntimeError("AppImage należy budować w systemie Linux.")

    appimagetool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool")
    if not appimagetool:
        raise RuntimeError(
            "Nie znaleziono appimagetool. Zainstaluj appimagetool i dodaj go do PATH."
        )

    native_path = build_native_core()
    output = ROOT / "dist" / f"{APP_NAME}-{platform.machine()}.AppImage"
    output.parent.mkdir(parents=True, exist_ok=True)
    staging_root = ROOT / "build" / "appimage"
    staging_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="package-", dir=staging_root) as directory:
        staging = Path(directory)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--noconfirm",
                "--clean",
                "--windowed",
                "--onedir",
                "--name",
                APP_NAME,
                "--distpath",
                str(staging / "dist"),
                "--workpath",
                str(staging / "work"),
                "--specpath",
                str(staging),
                "--add-data",
                f"{ROOT / 'icons'}{os.pathsep}icons",
                *_native_pyinstaller_args(native_path),
                *_license_add_data_args(),
                str(ROOT / "run_app.py"),
            ],
            cwd=ROOT,
            check=True,
        )

        app_dir = staging / "TileSetMapMaker.AppDir"
        app_bin = app_dir / "usr" / "bin" / APP_NAME
        app_bin.parent.mkdir(parents=True)
        shutil.copytree(staging / "dist" / APP_NAME, app_bin)
        _copy_license_docs(app_dir)
        _copy_license_docs(app_dir / "usr" / "share" / "doc" / "tileset-map-maker")

        app_icon = (
            app_dir / "usr" / "share" / "icons" / "hicolor" / "scalable"
            / "apps" / "tileset-map-maker.svg"
        )
        app_icon.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "icons" / "outline" / "map.svg", app_icon)
        shutil.copy2(app_icon, app_dir / "tileset-map-maker.svg")

        (app_dir / "tileset-map-maker.desktop").write_text(
            "[Desktop Entry]\n"
            "Name=TileSet Map Maker\n"
            "GenericName=2D Tile Map Editor\n"
            "GenericName[pl]=Edytor map kafelkowych 2D\n"
            f"Comment=Open-source 2D tile map editor ({APP_LICENSE_SPDX})\n"
            f"Comment[pl]=Otwartoźródłowy edytor map kafelkowych 2D ({APP_LICENSE_SPDX})\n"
            "Exec=TileSetMapMaker %F\n"
            "Icon=tileset-map-maker\n"
            "Type=Application\n"
            "Categories=Graphics;2DGraphics;\n"
            "Terminal=false\n",
            encoding="utf-8",
        )
        app_run = app_dir / "AppRun"
        app_run.write_text(
            '#!/bin/sh\n'
            'HERE="$(dirname "$(readlink -f "$0")")"\n'
            'exec "$HERE/usr/bin/TileSetMapMaker/TileSetMapMaker" "$@"\n',
            encoding="utf-8",
        )
        app_run.chmod(0o755)

        temporary_output = staging / output.name
        environment = os.environ.copy()
        environment["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        subprocess.run(
            [appimagetool, "--no-appstream", str(app_dir), str(temporary_output)],
            cwd=ROOT,
            env=environment,
            check=True,
        )
        if not temporary_output.is_file() or temporary_output.stat().st_size == 0:
            raise RuntimeError("appimagetool nie utworzył pliku AppImage.")
        temporary_output.chmod(0o755)
        os.replace(temporary_output, output)
        output.chmod(0o755)
    print(f"\nGotowe: {output}")


def main() -> int:
    default_target = (
        "exe"
        if os.name == "nt"
        else "appimage"
        if sys.platform.startswith("linux")
        else None
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        choices=("appimage", "exe", "installer", "windows-all", "source", "native"),
        default=default_target,
        required=default_target is None,
        help="format do zbudowania (domyślnie: format bieżącego systemu)",
    )
    args = parser.parse_args()

    try:
        if args.target == "exe":
            build_executable()
        elif args.target == "installer":
            build_windows_installer()
        elif args.target == "windows-all":
            built_exe = build_executable()
            portable_exe = ROOT / "dist" / f"{APP_NAME}-{APP_VERSION}-Windows-x86_64-Portable.exe"
            shutil.copy2(built_exe, portable_exe)
            print(f"Gotowe (Windows Portable): {portable_exe}")
            build_windows_installer(source_exe=built_exe)
        elif args.target == "source":
            build_source_archive()
        elif args.target == "native":
            build_native_core()
        else:
            build_appimage()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Błąd budowania: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

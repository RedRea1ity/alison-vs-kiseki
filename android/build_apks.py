"""Automated pure-SDK build script producing signed APKs for Alison & Kiseki-Lang."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANDROID_DIR = ROOT / "android"
SHARED_JAVA = ANDROID_DIR / "shared_java"
SHARED_ASSETS = ANDROID_DIR / "shared_assets"
KEYSTORE_PATH = ANDROID_DIR / "keystore" / "release.jks"
DIST_APK_DIR = ROOT / "dist_apk"
BUILD_WORK_DIR = Path(tempfile.gettempdir()) / "kiseki_apk_build"


def _find_sdk_tools() -> tuple[Path, Path, Path, Path, Path]:
    sdk = Path(os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or (Path.home() / "AppData/Local/Android/Sdk"))
    if not sdk.exists():
        raise FileNotFoundError(f"Android SDK not found at {sdk}")

    build_tools_root = sdk / "build-tools"
    versions = sorted(
        [p for p in build_tools_root.iterdir() if p.is_dir()],
        key=lambda p: [int(x) if x.isdigit() else 0 for x in p.name.split(".")],
        reverse=True,
    )
    if not versions:
        raise FileNotFoundError(f"No Android build-tools found under {build_tools_root}")
    bt = versions[0]

    platforms_root = sdk / "platforms"
    platforms = sorted(
        [p for p in platforms_root.iterdir() if p.is_dir() and (p / "android.jar").exists()],
        key=lambda p: p.name,
        reverse=True,
    )
    if not platforms:
        raise FileNotFoundError(f"No android.jar found under {platforms_root}")
    android_jar = platforms[0] / "android.jar"

    aapt2 = bt / ("aapt2.exe" if sys.platform == "win32" else "aapt2")
    d8 = bt / ("d8.bat" if sys.platform == "win32" else "d8")
    zipalign = bt / ("zipalign.exe" if sys.platform == "win32" else "zipalign")
    apksigner = bt / ("apksigner.bat" if sys.platform == "win32" else "apksigner")
    for tool in (aapt2, d8, zipalign, apksigner):
        if not tool.exists():
            raise FileNotFoundError(f"Missing SDK tool: {tool}")
    return android_jar, aapt2, d8, zipalign, apksigner


def _run(cmd: list[str], *, cwd: Path | None = None) -> None:
    print("+", " ".join(str(c) for c in cmd))
    proc = subprocess.run([str(c) for c in cmd], cwd=str(cwd) if cwd else None)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(str(c) for c in cmd)}")


def _run_jvm_selftest() -> None:
    jvm_dir = BUILD_WORK_DIR / "jvm_test"
    if jvm_dir.exists():
        shutil.rmtree(jvm_dir)
    jvm_dir.mkdir(parents=True, exist_ok=True)
    java_src = BUILD_WORK_DIR / "jvm_src"
    shutil.copytree(SHARED_JAVA, java_src, dirs_exist_ok=True)
    dict_copy = BUILD_WORK_DIR / "dict_mini.tsv"
    shutil.copy2(SHARED_ASSETS / "dict_mini.tsv", dict_copy)

    java_files = sorted((java_src / "com/meme/core").glob("*.java"))
    _run(["javac", "--release", "11", "-encoding", "UTF-8", "-d", str(jvm_dir), *[str(f) for f in java_files]])
    _run([
        "java",
        "-Dfile.encoding=UTF-8",
        "-cp",
        str(jvm_dir),
        "com.meme.core.EngineSelfTest",
        str(dict_copy),
    ])


def _ensure_keystore() -> Path:
    if not KEYSTORE_PATH.exists():
        KEYSTORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        ascii_ks = BUILD_WORK_DIR / "release.jks"
        if ascii_ks.exists():
            ascii_ks.unlink()
        _run([
            "keytool",
            "-genkeypair",
            "-v",
            "-keystore",
            str(ascii_ks),
            "-alias",
            "memeapp",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "10000",
            "-storepass",
            "kiseki2565",
            "-keypass",
            "kiseki2565",
            "-dname",
            "CN=KisekiAlison, OU=MemeLab, O=Local, L=Shanghai, S=SH, C=CN",
        ])
        shutil.copy2(ascii_ks, KEYSTORE_PATH)
    ascii_ks_copy = BUILD_WORK_DIR / "release.jks"
    shutil.copy2(KEYSTORE_PATH, ascii_ks_copy)
    return ascii_ks_copy


def _zip_classes(classes_dir: Path, out_jar: Path) -> None:
    with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(classes_dir.rglob("*.class")):
            zf.write(file_path, file_path.relative_to(classes_dir).as_posix())


def _build_single_apk(
    app_dir: Path,
    apk_name: str,
    ascii_out_name: str,
    ascii_keystore: Path,
    *,
    android_jar: Path,
    aapt2: Path,
    d8: Path,
    zipalign: Path,
    apksigner: Path,
) -> Path:
    work = BUILD_WORK_DIR / app_dir.name
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    # Copy project inputs into pure-ASCII temp directory so Win32 SDK tools handle paths cleanly
    staged_res = work / "res"
    staged_src = work / "src"
    staged_shared = work / "shared_java"
    staged_manifest = work / "AndroidManifest.xml"
    staged_assets = work / "assets"

    shutil.copytree(app_dir / "res", staged_res)
    shutil.copytree(app_dir / "src", staged_src)
    shutil.copytree(SHARED_JAVA, staged_shared)
    shutil.copy2(app_dir / "AndroidManifest.xml", staged_manifest)
    shutil.copytree(app_dir / "assets", staged_assets)
    shutil.copy2(SHARED_ASSETS / "dict_mini.tsv", staged_assets / "dict_mini.tsv")

    compiled_res = work / "res.zip"
    _run([str(aapt2), "compile", "--dir", str(staged_res), "-o", str(compiled_res)])

    gen_dir = work / "gen"
    gen_dir.mkdir(parents=True, exist_ok=True)
    base_apk = work / "base.apk"
    _run([
        str(aapt2),
        "link",
        "-o",
        str(base_apk),
        "-I",
        str(android_jar),
        "--manifest",
        str(staged_manifest),
        "--java",
        str(gen_dir),
        "-A",
        str(staged_assets),
        "--auto-add-overlay",
        str(compiled_res),
    ])

    java_files = (
        sorted((staged_shared / "com/meme/core").glob("*.java"))
        + sorted(staged_src.rglob("*.java"))
        + sorted(gen_dir.rglob("R.java"))
    )
    # Exclude desktop-only EngineSelfTest from Android APK dex
    java_files = [p for p in java_files if p.name != "EngineSelfTest.java"]

    classes_dir = work / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    _run([
        "javac",
        "--release",
        "11",
        "-encoding",
        "UTF-8",
        "-classpath",
        str(android_jar),
        "-d",
        str(classes_dir),
        *[str(f) for f in java_files],
    ])

    classes_jar = work / "classes.jar"
    _zip_classes(classes_dir, classes_jar)

    dex_dir = work / "dex"
    dex_dir.mkdir(parents=True, exist_ok=True)
    _run([
        str(d8),
        "--min-api",
        "24",
        "--lib",
        str(android_jar),
        "--output",
        str(dex_dir),
        str(classes_jar),
    ])

    unaligned_apk = work / "unaligned.apk"
    shutil.copy2(base_apk, unaligned_apk)
    with zipfile.ZipFile(unaligned_apk, "a") as zf:
        for dex_file in sorted(dex_dir.glob("*.dex")):
            zf.write(dex_file, dex_file.name, compress_type=zipfile.ZIP_STORED)

    aligned_apk = work / "aligned.apk"
    _run([str(zipalign), "-f", "-p", "4", str(unaligned_apk), str(aligned_apk)])

    signed_ascii_apk = work / ascii_out_name
    _run([
        str(apksigner),
        "sign",
        "--ks",
        str(ascii_keystore),
        "--ks-pass",
        "pass:kiseki2565",
        "--key-pass",
        "pass:kiseki2565",
        "--ks-key-alias",
        "memeapp",
        "--out",
        str(signed_ascii_apk),
        str(aligned_apk),
    ])
    _run([str(apksigner), "verify", "--verbose", str(signed_ascii_apk)])

    DIST_APK_DIR.mkdir(parents=True, exist_ok=True)
    final_apk = DIST_APK_DIR / apk_name
    shutil.copy2(signed_ascii_apk, final_apk)
    return final_apk


def main() -> int:
    _run([sys.executable, str(ANDROID_DIR / "prepare_assets.py")])
    if BUILD_WORK_DIR.exists():
        shutil.rmtree(BUILD_WORK_DIR)
    BUILD_WORK_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _run_jvm_selftest()
        ascii_ks = _ensure_keystore()

        android_jar, aapt2, d8, zipalign, apksigner = _find_sdk_tools()
        alison_apk = _build_single_apk(
            ANDROID_DIR / "alison_app",
            "艾莉森埃卡尔特.apk",
            "alison-release.apk",
            ascii_ks,
            android_jar=android_jar,
            aapt2=aapt2,
            d8=d8,
            zipalign=zipalign,
            apksigner=apksigner,
        )
        kiseki_apk = _build_single_apk(
            ANDROID_DIR / "kiseki_app",
            "轨言轨语生成器.apk",
            "kiseki-release.apk",
            ascii_ks,
            android_jar=android_jar,
            aapt2=aapt2,
            d8=d8,
            zipalign=zipalign,
            apksigner=apksigner,
        )

        print("\n=== APK BUILD COMPLETE ===")
        for apk in (alison_apk, kiseki_apk):
            kb = apk.stat().st_size / 1024.0
            print(f"  {apk} ({kb:.1f} KB)")
    finally:
        if BUILD_WORK_DIR.exists():
            shutil.rmtree(BUILD_WORK_DIR, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

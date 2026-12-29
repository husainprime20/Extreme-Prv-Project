"""Build + install the Extreme Game Center home app inside Android.

Why: the stock emulator image boots into a stock Android launcher.
MSI/BlueStacks instead boot into their own game shell. We ship a tiny
launcher app (``android-home/`` - plain Java, no Gradle, no appcompat)
and compile it on the user's PC during setup/first boot using the
already-downloaded Android SDK build-tools + their JDK:

    aapt2 compile/link  ->  javac  ->  d8  ->  apksigner (local key)

Everything here is best-effort by design: if the build-tools are missing
or anything fails, we log it and the player simply falls back to
auto-launching the last game into the stock launcher. A cosmetic home
screen must never break playing a game.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from ._proc import wrap_cmd
from .paths import AppPaths, is_windows

HOME_PACKAGE = "com.extremeappplayer.home"
HOME_APK_NAME = "extreme-home.apk"
_KEYSTORE_PASSWORD = "extreme-player"  # local signing only, not a secret

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# --------------------------------------------------------------------------
# Tool discovery (pure-ish helpers, unit tested)
# --------------------------------------------------------------------------
def _version_key(path: Path) -> tuple:
    parts = []
    for chunk in path.name.replace("-", ".").split("."):
        parts.append((0, int(chunk)) if chunk.isdigit() else (1, chunk))
    return tuple(parts)


def latest_build_tools(sdk_root: Path) -> Path | None:
    root = Path(sdk_root) / "build-tools"
    if not root.is_dir():
        return None
    candidates = [p for p in root.iterdir() if p.is_dir() and (p / "aapt2.exe").is_file()
                  or p.is_dir() and (p / "aapt2").is_file()]
    if not candidates:
        return None
    return sorted(candidates, key=_version_key)[-1]


def android_jar(sdk_root: Path) -> Path | None:
    root = Path(sdk_root) / "platforms"
    if not root.is_dir():
        return None
    jars = [p / "android.jar" for p in root.iterdir() if (p / "android.jar").is_file()]
    if not jars:
        return None
    return sorted(jars, key=lambda p: _version_key(p.parent))[-1]


def resolve_source_dir() -> Path | None:
    """Where the android-home sources live (repo checkout or PyInstaller)."""
    root = Path(__file__).resolve().parents[2]
    candidates = [root / "android-home"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "android-home")
    exe_dir = Path(sys.executable).resolve().parent
    candidates.append(exe_dir / "android-home")
    candidates.append(exe_dir / "_internal" / "android-home")
    for cand in candidates:
        if (cand / "AndroidManifest.xml").is_file():
            return cand
    return None


def _tool(build_tools: Path, name: str) -> Path:
    exe = name + (".exe" if is_windows() else "")
    cand = build_tools / exe
    if cand.is_file():
        return cand
    bat = build_tools / (name + ".bat")
    return bat if bat.is_file() else cand


def _java_tool(java_home: str, name: str) -> Path:
    exe = name + (".exe" if is_windows() else "")
    return Path(java_home) / "bin" / exe


def _run(cmd: list[str], on_log=None, timeout: int = 600) -> None:
    proc = subprocess.run(
        wrap_cmd([str(c) for c in cmd]),
        capture_output=True, text=True, timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
    )
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed:\n{out[-1500:]}")
    if out and on_log:
        for line in out.splitlines()[-5:]:
            on_log(line)


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------
def _sources_newer_than(source_dir: Path, apk: Path) -> bool:
    if not apk.is_file():
        return True
    apk_mtime = apk.stat().st_mtime
    for path in source_dir.rglob("*"):
        if path.is_file() and path.stat().st_mtime > apk_mtime:
            return True
    return False


def ensure_home_apk(
    paths: AppPaths,
    java_home: str,
    on_log=None,
    force: bool = False,
) -> Path:
    """Return a signed Extreme-home APK, building it if needed/stale."""
    sdk_root = paths.sdk_root
    build_tools = latest_build_tools(sdk_root)
    jar = android_jar(sdk_root)
    if build_tools is None or jar is None:
        raise RuntimeError(
            "Android build-tools/platform not installed (needed to build "
            "the Extreme home screen - it is optional and can be skipped)."
        )
    source_dir = resolve_source_dir()
    if source_dir is None:
        raise RuntimeError("Extreme home sources not found next to the app.")

    out_dir = paths.root / "home"
    out_dir.mkdir(parents=True, exist_ok=True)
    apk = out_dir / HOME_APK_NAME
    if not force and not _sources_newer_than(source_dir, apk):
        return apk

    if on_log:
        on_log("Building Extreme Game Center home screen (first time only)...")
    work = out_dir / "build"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    classes_dir = work / "classes"
    dex_dir = work / "dex"
    classes_dir.mkdir(parents=True)
    dex_dir.mkdir(parents=True)

    aapt2 = _tool(build_tools, "aapt2")
    res_zip = work / "res.zip"
    _run([aapt2, "compile", "--dir", source_dir / "res", "-o", res_zip], on_log)

    unsigned = work / "unsigned.apk"
    _run([
        aapt2, "link", "-o", unsigned, "-I", jar,
        "--manifest", source_dir / "AndroidManifest.xml",
        "--min-sdk-version", "26", res_zip,
    ], on_log)

    java_sources = sorted((source_dir / "src").rglob("*.java"))
    if not java_sources:
        raise RuntimeError("No Java sources found for the home screen.")
    javac = _java_tool(java_home, "javac")
    _run([javac, "-cp", str(jar), "-d", classes_dir, *[str(p) for p in java_sources]], on_log)

    classes_jar = work / "classes.jar"
    _run([_java_tool(java_home, "jar"), "--create", "--file", classes_jar,
          "-C", classes_dir, "."], on_log)

    _run([_tool(build_tools, "d8"), "--lib", str(jar), "--output", dex_dir,
          classes_jar], on_log)

    with_dex = work / "with-dex.apk"
    shutil.copyfile(unsigned, with_dex)
    with zipfile.ZipFile(with_dex, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(dex_dir / "classes.dex", "classes.dex")

    # Local signing key (generated once, stored beside the app data).
    keystore = out_dir / "extreme-home.keystore"
    if not keystore.is_file():
        _run([
            _java_tool(java_home, "keytool"), "-genkeypair", "-v",
            "-keystore", keystore, "-alias", "extreme",
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
            "-storepass", _KEYSTORE_PASSWORD, "-keypass", _KEYSTORE_PASSWORD,
            "-dname", "CN=ExtremeAppPlayer, O=Extreme, C=PK",
        ], on_log)

    _run([
        _tool(build_tools, "apksigner"), "sign",
        "--ks", keystore, "--ks-pass", f"pass:{_KEYSTORE_PASSWORD}",
        "--out", apk, with_dex,
    ], on_log)
    if on_log:
        on_log("Extreme Game Center home screen built.")
    return apk


# --------------------------------------------------------------------------
# Install + set as default home
# --------------------------------------------------------------------------
def is_installed(adb) -> bool:
    try:
        return HOME_PACKAGE in adb.list_packages()
    except Exception:
        return False


def set_default_home(adb, on_log=None) -> bool:
    """Make the Extreme home app the default HOME (best-effort, idempotent)."""
    role_ok = False
    try:
        out = adb.shell(
            f"cmd role add-role-holder android.app.role.HOME {HOME_PACKAGE}", timeout=30,
        )
        # cmd role prints nothing on success; verify by querying holders.
        holders = adb.shell("cmd role get-role-holders android.app.role.HOME", timeout=30)
        role_ok = HOME_PACKAGE in (holders or "") or not (out or "").strip()
    except Exception:
        role_ok = False
    if role_ok:
        if on_log:
            on_log("Extreme Game Center is now the Android home screen.")
    elif on_log:
        on_log("Note: press Home once and pick 'ExtremeAppPlayer' the first "
               "time Android asks which home app to use.")
    return role_ok


def install_and_set_home(adb, apk_path: Path, on_log=None) -> bool:
    """Install the home app and make it the default HOME (best-effort)."""
    adb.install_apk(apk_path, timeout=300)
    if on_log:
        on_log("Extreme Game Center installed inside Android.")
    return set_default_home(adb, on_log=on_log)


def java_home_for(paths: AppPaths) -> str | None:
    """Bundled JDK first, then a system JDK 17+."""
    if paths.java_exe().is_file():
        return str(paths.jdk_dir)
    from .sdk_manager import system_java_home

    return system_java_home()

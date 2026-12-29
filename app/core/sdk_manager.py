"""First-run downloads: JDK, Android command-line tools, SDK packages, AVD.

The setup .exe stays small (~tens of MB). On first launch this module
downloads from Google / Adoptium into the per-user app folder:

  1. a JDK 17+ (sdkmanager/avdmanager need Java) - bundled copy only when
     the machine has no suitable Java already;
  2. the Android command-line tools zip (resolved from Google's developer
     page at runtime, with known-good fallbacks);
  3. ``emulator``, ``platform-tools`` and an x86_64 Play Store system image
     (newest API first, older APIs as fallbacks);
  4. the ExtremeAppPlayer AVD, tuned via config.ini.

All long operations accept progress callbacks so the UI stays responsive,
and accept a ``cancelled`` callable for cooperative cancellation.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import avd_manager
from ._proc import wrap_cmd
from .paths import AppPaths, is_windows

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ProgressCb = Callable[[str, float], None]  # (message, 0..1 fraction)
LogCb = Callable[[str], None]

_USER_AGENT = {"User-Agent": "ExtremeAppPlayer/1.0 (Windows)"}

# Known commandline-tools builds (newest first). The resolver tries Google's
# developer page first; these are only fallbacks if that fetch fails.
_CMDLINE_FALLBACKS = [
    "https://dl.google.com/android/repository/commandlinetools-win-13114758_latest.zip",
    "https://dl.google.com/android/repository/commandlinetools-win-12266719_latest.zip",
    "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip",
    "https://dl.google.com/android/repository/commandlinetools-linux-13114758_latest.zip",
    "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip",
]

# Play Store images, newest first. Existence is verified by attempting the
# install and checking the folder afterwards, so a renamed/retired image
# automatically falls through to the next candidate.
SYSTEM_IMAGE_CANDIDATES = [
    "system-images;android-35;google_apis_playstore;x86_64",
    "system-images;android-34;google_apis_playstore;x86_64",
    "system-images;android-35;google_apis;x86_64",
    "system-images;android-34;google_apis;x86_64",
]

ADOPTium_JDK_URLS = {
    "win32": "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse",
    "linux": "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse",
    "darwin": "https://api.adoptium.net/v3/binary/latest/17/ga/mac/x64/jdk/hotspot/normal/eclipse",
}


class InstallCancelled(RuntimeError):
    pass


def _check_cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise InstallCancelled("Installation cancelled by user")


# --------------------------------------------------------------------------
# Downloading
# --------------------------------------------------------------------------
def resolve_cmdline_tools_url() -> str:
    """Scrape Google's developer page for the current tools zip."""
    suffix = "win" if is_windows() else ("mac" if os.name == "posix" and _is_mac() else "linux")
    try:
        req = urllib.request.Request(
            "https://developer.android.com/studio", headers=_USER_AGENT
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode("utf-8", "ignore")
        m = re.search(rf"commandlinetools-{suffix}-(\d+)_latest\.zip", html)
        if m:
            return (
                "https://dl.google.com/android/repository/"
                f"commandlinetools-{suffix}-{m.group(1)}_latest.zip"
            )
    except Exception:
        pass
    for url in _CMDLINE_FALLBACKS:
        if (is_windows() and "-win-" in url) or (not is_windows() and "-linux-" in url):
            return url
    return _CMDLINE_FALLBACKS[0]


def _is_mac() -> bool:
    import platform

    return platform.system() == "Darwin"


def download_file(
    url: str,
    dest: Path,
    on_progress: ProgressCb | None = None,
    label: str = "Downloading",
    cancelled: Callable[[], bool] | None = None,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers=_USER_AGENT)
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        chunk_size = 1024 * 256
        while True:
            _check_cancel(cancelled)
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if on_progress is not None and total > 0:
                mb = done / 1e6
                on_progress(f"{label}: {mb:,.0f} / {total / 1e6:,.0f} MB",
                            min(0.99, done / total))
    return dest


def extract_zip(zip_path: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        # zip-slip guard
        root = target.resolve()
        for member in zf.infolist():
            dest = (target / member.filename).resolve()
            if root not in dest.parents and dest != root:
                raise RuntimeError(f"unsafe zip entry: {member.filename}")
            zf.extract(member, target)


# --------------------------------------------------------------------------
# JDK
# --------------------------------------------------------------------------
def system_java_home() -> str | None:
    from .system_check import find_java

    exe, _ver = find_java()
    if exe:
        # .../bin/java(.exe) -> JAVA_HOME is two levels up
        return str(Path(exe).resolve().parent.parent)
    return None


def ensure_jdk(
    paths: AppPaths,
    on_progress: ProgressCb | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> str:
    """Return a JAVA_HOME with Java 17+ (system one preferred)."""
    bundled = paths.java_exe()
    if bundled.is_file():
        return str(paths.jdk_dir)
    home = system_java_home()
    if home:
        if on_progress:
            on_progress("Using your installed Java (17+)", 1.0)
        return home
    key = "win32" if is_windows() else ("darwin" if _is_mac() else "linux")
    url = ADOPTium_JDK_URLS[key]
    archive = paths.downloads_dir / ("jdk17.zip" if key == "win32" else "jdk17.tar.gz")
    download_file(url, archive, on_progress, "JDK 17 (needed by Android tools)", cancelled)
    tmp = paths.root / "runtime" / "_jdk_extract"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        extract_zip(archive, tmp)
    else:
        import tarfile

        with tarfile.open(archive) as tf:
            tf.extractall(tmp)
    homes = [p for p in tmp.rglob("bin")]
    jdk_home = None
    for bin_dir in homes:
        cand = bin_dir.parent
        if (bin_dir / ("java.exe" if is_windows() else "java")).is_file():
            jdk_home = cand
            break
    if jdk_home is None:
        raise RuntimeError("Downloaded JDK did not contain a java executable")
    dest = paths.jdk_dir
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(jdk_home), str(dest))
    shutil.rmtree(tmp, ignore_errors=True)
    return str(dest)


# --------------------------------------------------------------------------
# Command-line tools
# --------------------------------------------------------------------------
def ensure_cmdline_tools(
    paths: AppPaths,
    on_progress: ProgressCb | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    if paths.sdkmanager().is_file():
        return
    url = resolve_cmdline_tools_url()
    archive = paths.downloads_dir / Path(url).name
    download_file(url, archive, on_progress, "Android command-line tools", cancelled)
    staging = paths.downloads_dir / "_cmdline_extract"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    extract_zip(archive, staging)
    src = staging / "cmdline-tools"
    if not src.is_dir():
        # Some zips put contents at the root.
        src = staging
    dest = paths.cmdline_tools_dir
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    shutil.move(str(src), str(dest))
    shutil.rmtree(staging, ignore_errors=True)
    # Make tools executable on POSIX dev machines.
    if not is_windows():
        for script in (paths.sdkmanager(), paths.avdmanager()):
            try:
                script.chmod(0o755)
            except OSError:
                pass


# --------------------------------------------------------------------------
# sdkmanager orchestration
# --------------------------------------------------------------------------
_PERCENT = re.compile(r"(\d{1,3})\s*%")


def _run_streaming(
    cmd: list[str],
    env: dict[str, str],
    on_progress: ProgressCb | None,
    on_log: LogCb | None,
    base_label: str,
    stdin_text: str | None = None,
    timeout: int = 1800,
    cancelled: Callable[[], bool] | None = None,
) -> int:
    proc = subprocess.Popen(
        wrap_cmd(cmd), stdin=subprocess.PIPE if stdin_text is not None else None,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        env=env, creationflags=CREATE_NO_WINDOW, bufsize=1,
    )
    assert proc.stdout is not None
    if stdin_text is not None and proc.stdin is not None:
        try:
            proc.stdin.write(stdin_text)
            proc.stdin.flush()
            proc.stdin.close()  # EOF: sdkmanager/avdmanager may wait for it
        except (BrokenPipeError, OSError):
            pass
    last_pct = -1
    for raw in proc.stdout:
        _check_cancel(cancelled)
        line = raw.strip()
        if not line:
            continue
        m = _PERCENT.search(line.replace("\r", " "))
        if m:
            pct = int(m.group(1))
            if pct != last_pct and on_progress is not None:
                last_pct = pct
                on_progress(f"{base_label}... {pct}%", pct / 100.0)
        elif on_log is not None:
            on_log(line)
    proc.wait(timeout=timeout)
    return int(proc.returncode or 0)


def _sdk_env(paths: AppPaths, java_home: str) -> dict[str, str]:
    env = dict(os.environ)
    env["JAVA_HOME"] = java_home
    env["ANDROID_SDK_ROOT"] = str(paths.sdk_root)
    env["ANDROID_AVD_HOME"] = str(paths.avd_home)
    return env


def _accept_licenses(paths: AppPaths, java_home: str, on_log: LogCb | None) -> None:
    cmd = [str(paths.sdkmanager()), "--sdk_root=" + str(paths.sdk_root), "--licenses"]
    _run_streaming(cmd, _sdk_env(paths, java_home), None, on_log,
                   "Licenses", stdin_text="y\n" * 200, timeout=600)


def _install_package(
    paths: AppPaths,
    java_home: str,
    package: str,
    on_progress: ProgressCb | None,
    on_log: LogCb | None,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    cmd = [
        str(paths.sdkmanager()),
        "--sdk_root=" + str(paths.sdk_root),
        package,
    ]
    rc = _run_streaming(cmd, _sdk_env(paths, java_home), on_progress, on_log,
                        f"Installing {package}", cancelled=cancelled)
    return rc == 0


BUILD_TOOLS_PACKAGES = ("platforms;android-35", "build-tools;35.0.0")


def ensure_build_tools(
    paths: AppPaths,
    java_home: str,
    on_progress: ProgressCb | None = None,
    on_log: LogCb | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    """Install the platform + build-tools needed to compile the Extreme
    Game Center home app on this PC. Non-fatal: returns False on failure
    (the home screen is optional; playing games is not)."""
    from .home_launcher import android_jar, latest_build_tools

    if latest_build_tools(paths.sdk_root) is not None and android_jar(paths.sdk_root) is not None:
        return True
    for package in BUILD_TOOLS_PACKAGES:
        _check_cancel(cancelled)
        ok = _install_package(paths, java_home, package, on_progress, on_log, cancelled)
        if not ok:
            if on_log:
                on_log(f"Optional package {package} could not be installed; "
                       "Extreme home screen will be skipped.")
            return False
    return latest_build_tools(paths.sdk_root) is not None


def ensure_sdk_packages(
    paths: AppPaths,
    java_home: str,
    on_progress: ProgressCb | None = None,
    on_log: LogCb | None = None,
    cancelled: Callable[[], bool] | None = None,
    skip_image: bool = False,
) -> str:
    """Install emulator + platform-tools + a Play Store image. Returns the
    installed system-image package path."""
    _check_cancel(cancelled)
    if on_progress:
        on_progress("Accepting Android SDK licenses...", 0.02)
    _accept_licenses(paths, java_home, on_log)

    for package in ("emulator", "platform-tools"):
        _check_cancel(cancelled)
        if not _install_package(paths, java_home, package, on_progress, on_log, cancelled):
            raise RuntimeError(f"sdkmanager failed while installing {package}")

    if skip_image:
        # Our own AOSP image: emulator + platform-tools are all we need
        # from Google. The image itself comes from the user's build.
        if on_progress:
            on_progress("Using your custom Extreme Android image...", 0.6)
        return ""

    installed = paths.installed_system_image()
    if installed:
        return installed

    errors: list[str] = []
    for candidate in SYSTEM_IMAGE_CANDIDATES:
        _check_cancel(cancelled)
        if on_progress:
            on_progress(f"Trying system image {candidate}...", 0.05)
        ok = _install_package(paths, java_home, candidate, on_progress, on_log, cancelled)
        found = paths.installed_system_image()
        if ok and found:
            return found
        errors.append(candidate)
        if on_log:
            on_log(f"Image {candidate} unavailable, trying next...")
    raise RuntimeError(
        "Could not install any Android system image "
        f"(tried: {', '.join(errors)}). Check your internet connection."
    )


# --------------------------------------------------------------------------
# Full first-run pipeline
# --------------------------------------------------------------------------
def run_first_install(
    paths: AppPaths,
    avd_name: str,
    on_progress: ProgressCb | None = None,
    on_log: LogCb | None = None,
    cancelled: Callable[[], bool] | None = None,
    custom_image_dir: str = "",
) -> str:
    """Download everything and create the AVD. Returns the image package."""
    paths.ensure()

    def step(label: str, lo: float, hi: float):
        def cb(message: str, frac: float) -> None:
            if on_progress:
                on_progress(message, lo + (hi - lo) * max(0.0, min(1.0, frac)))
        return cb

    def log(msg: str) -> None:
        if on_log:
            on_log(msg)

    _check_cancel(cancelled)
    if on_progress:
        on_progress("Preparing Java (JDK 17)...", 0.01)
    java_home = ensure_jdk(paths, step("JDK 17", 0.01, 0.15), cancelled)

    _check_cancel(cancelled)
    if on_progress:
        on_progress("Downloading Android command-line tools...", 0.16)
    ensure_cmdline_tools(paths, step("Android tools", 0.16, 0.30), cancelled)

    _check_cancel(cancelled)
    custom_dir = None
    if custom_image_dir:
        from .custom_image import validate_custom_image

        ok, problems, custom_dir = validate_custom_image(custom_image_dir)
        if not ok:
            raise RuntimeError("; ".join(problems))
        for problem in problems:
            log(f"Custom image warning: {problem}")

    image = ensure_sdk_packages(paths, java_home, step("Android SDK + image", 0.30, 0.90),
                                log, cancelled, skip_image=custom_dir is not None)

    _check_cancel(cancelled)
    if on_progress:
        on_progress("Creating your ExtremeAppPlayer device...", 0.93)
    if custom_dir is not None:
        from .custom_image import create_custom_avd

        create_custom_avd(paths, custom_dir, avd_name)
        image = f"custom:{custom_dir}"
        log(f"Custom Android image registered: {custom_dir}")
    else:
        avd_manager.create_avd(paths, avd_name, image, java_home, on_log=log)

    if on_progress:
        on_progress("Android ready. Welcome to ExtremeAppPlayer!", 1.0)
    log(f"System image installed: {image}")
    return image

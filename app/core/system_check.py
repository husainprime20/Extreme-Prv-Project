"""Windows system capability checks for ExtremeAppPlayer.

Checks are deliberately best-effort: on non-Windows (dev machines) they
report "unknown" instead of failing, so the core logic stays testable and
the UI can show honest statuses.
"""
from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .paths import is_windows


@dataclass
class CheckResult:
    key: str
    label: str
    status: str  # "ok" | "warn" | "fail" | "unknown"
    detail: str = ""
    hint: str = ""


def total_ram_mb() -> int:
    if is_windows():
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return int(stat.ullTotalPhys // (1024 * 1024))
        return 0
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1024 * 1024))
    except Exception:
        return 0


def logical_cores() -> int:
    return os.cpu_count() or 4


def free_disk_gb(path: Path) -> float:
    try:
        usage = shutil.disk_usage(str(path))
        return usage.free / (1024 ** 3)
    except OSError:
        return 0.0


def _powershell(command: str, timeout: int = 30) -> str:
    if not is_windows():
        return ""
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True, text=True, timeout=timeout, creationflags=0x08000000,
        )
        return (out.stdout or "").strip()
    except Exception:
        return ""


def check_windows_version() -> CheckResult:
    if not is_windows():
        return CheckResult("os", "Windows 10 (1803+) / 11 64-bit", "unknown",
                           f"Running on {platform.system()} (dev mode)")
    name = platform.platform()
    build = ""
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion")
        build = str(winreg.QueryValueEx(key, "CurrentBuildNumber")[0])
        name = str(winreg.QueryValueEx(key, "DisplayVersion")[0] or platform.version())
    except Exception:
        build = platform.version()
    ok_num = int(build) if str(build).isdigit() else 0
    if ok_num >= 17763:  # Windows 10 1803
        return CheckResult("os", "Windows 10 (1803+) / 11 64-bit", "ok",
                           f"{name} (build {build})")
    return CheckResult("os", "Windows 10 (1803+) / 11 64-bit", "fail",
                       f"Build {build or '?'} is too old",
                       "Update Windows to version 1803 (2018) or newer.")


def check_virtualization() -> CheckResult:
    if not is_windows():
        return CheckResult("virt", "CPU virtualization (VT-x / AMD-V)", "unknown",
                           "Not checked outside Windows")
    out = _powershell(
        "(Get-CimInstance Win32_Processor | Select-Object -First 1 "
        "-ExpandProperty VirtualizationFirmwareEnabled)"
    )
    if out.lower() == "true":
        return CheckResult("virt", "CPU virtualization (VT-x / AMD-V)", "ok",
                           "Enabled in firmware")
    if out.lower() == "false":
        return CheckResult("virt", "CPU virtualization (VT-x / AMD-V)", "fail",
                           "Disabled in firmware",
                           "Reboot into BIOS/UEFI and enable Intel VT-x or AMD SVM, "
                           "then boot Windows again.")
    # WMI unavailable / inconclusive - better a warning than a false fail.
    return CheckResult("virt", "CPU virtualization (VT-x / AMD-V)", "warn",
                       "Could not verify (WMI unavailable)",
                       "If the emulator refuses to start with -accel on, enable "
                       "virtualization in BIOS/UEFI.")


def check_hypervisor_platform() -> CheckResult:
    if not is_windows():
        return CheckResult("whpx", "Windows Hypervisor Platform (WHPX)", "unknown",
                           "Not checked outside Windows")
    out = _powershell(
        "(Get-WindowsOptionalFeature -Online -FeatureName WindowsHypervisorPlatform"
        " -ErrorAction SilentlyContinue).State"
    )
    if out.lower() == "enabled":
        return CheckResult("whpx", "Windows Hypervisor Platform (WHPX)", "ok", "Enabled")
    if out:
        return CheckResult(
            "whpx", "Windows Hypervisor Platform (WHPX)", "fail",
            f"Feature state: {out}",
            "Use the repair button on the Setup page (needs administrator + reboot), "
            "or run: DISM /online /Enable-Feature /FeatureName:WindowsHypervisorPlatform /all",
        )
    return CheckResult("whpx", "Windows Hypervisor Platform (WHPX)", "warn",
                       "Could not verify (needs elevation or WMI)",
                       "If Android will not start, enable Windows Hypervisor Platform "
                       "in 'Turn Windows features on or off'.")


def hvci_enabled_from_value(value) -> bool:
    try:
        return int(value) == 1
    except (TypeError, ValueError):
        return False


def check_vbs() -> CheckResult:
    """Memory Integrity (HVCI/VBS) is the #1 hidden FPS killer with Hyper-V:
    it taxes every WHPX-backed emulator (ours, MSI, BlueStacks alike).
    Pure value parsing lives in hvci_enabled_from_value (unit tested)."""
    label = "Memory Integrity / VBS (Hyper-V overhead)"
    if not is_windows():
        return CheckResult("vbs", label, "unknown", "Not checked outside Windows")
    enabled = None
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity",
        )
        enabled = winreg.QueryValueEx(key, "Enabled")[0]
    except Exception:
        enabled = None
    if enabled is None:
        return CheckResult("vbs", label, "warn", "Could not verify HVCI registry state")
    if hvci_enabled_from_value(enabled):
        return CheckResult(
            "vbs", label, "warn", "ON - Hyper-V emulators lose ~5-30% FPS",
            "For max FPS: Windows Security > Device security > Core isolation "
            "details > Memory integrity -> OFF, then reboot. Tradeoff: HVCI "
            "protects the kernel against malicious drivers/binaries. "
            "This affects MSI/BlueStacks exactly the same way.")
    return CheckResult("vbs", label, "ok", "Off - WHPX runs at full speed")


def check_ram() -> CheckResult:
    mb = total_ram_mb()
    if mb == 0:
        return CheckResult("ram", "RAM (8 GB min, 16 GB recommended)", "unknown", "Could not detect")
    gb = mb / 1024
    if mb >= 12288:
        return CheckResult("ram", "RAM (8 GB min, 16 GB recommended)", "ok", f"{gb:.0f} GB")
    if mb >= 6144:
        return CheckResult("ram", "RAM (8 GB min, 16 GB recommended)", "ok",
                           f"{gb:.0f} GB - use the Low/Balanced preset")
    return CheckResult("ram", "RAM (8 GB min, 16 GB recommended)", "warn",
                       f"Only {gb:.0f} GB - games will be slow",
                       "Close other apps while playing; pick the Low preset.")


def check_disk(data_root: Path) -> CheckResult:
    probe = data_root if data_root.parent.is_dir() else Path.home()
    gb = free_disk_gb(probe)
    if gb >= 15:
        return CheckResult("disk", "Free disk (15 GB recommended)", "ok", f"{gb:.0f} GB free")
    if gb >= 9:
        return CheckResult("disk", "Free disk (15 GB recommended)", "warn",
                           f"{gb:.0f} GB free - Android image + games need room")
    return CheckResult("disk", "Free disk (15 GB recommended)", "fail",
                       f"Only {gb:.0f} GB free",
                       "Free at least 10 GB (SDK + system image + one game).")


def check_gpu() -> CheckResult:
    if not is_windows():
        return CheckResult("gpu", "GPU driver", "unknown", "Not checked outside Windows")
    out = _powershell(
        "(Get-CimInstance Win32_VideoController | Select-Object -First 1 "
        "-ExpandProperty Name)"
    )
    if out:
        return CheckResult("gpu", "GPU driver", "ok", out,
                           )
    return CheckResult("gpu", "GPU driver", "warn", "GPU not detected via WMI")


def find_java() -> tuple[str | None, int]:
    """Return (java exe path, major version) for a JDK/JRE 17+ if present."""
    candidates: list[str] = []
    jh = os.environ.get("JAVA_HOME")
    if jh:
        candidates.append(str(Path(jh) / "bin" / ("java.exe" if is_windows() else "java")))
    found = shutil.which("java")
    if found:
        candidates.append(found)
    for exe in candidates:
        ver = _java_major(exe)
        if ver >= 17:
            return exe, ver
    return None, 0


def _java_major(exe: str) -> int:
    try:
        proc = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=20)
    except Exception:
        return 0
    text = (proc.stderr or "") + (proc.stdout or "")
    for token in text.replace('"', " ").split():
        if token.startswith("1."):
            parts = token.split(".")
            if len(parts) > 1 and parts[1].isdigit():
                return int(parts[1])
        if token.isdigit() and len(token) <= 2:
            return int(token)
    return 0


def run_all_checks(data_root: Path) -> list[CheckResult]:
    return [
        check_windows_version(),
        check_virtualization(),
        check_hypervisor_platform(),
        check_vbs(),
        check_ram(),
        check_disk(data_root),
        check_gpu(),
    ]


def dism_enable_hypervisor_command() -> list[str]:
    """PowerShell command (run elevated) enabling WHPX + VM platform."""
    ps = (
        "DISM /online /Enable-Feature /FeatureName:WindowsHypervisorPlatform /all /norestart; "
        "DISM /online /Enable-Feature /FeatureName:VirtualMachinePlatform /all /norestart"
    )
    return ["powershell.exe", "-NoProfile", "-Command", f"Start-Process powershell -Verb RunAs "
            f"-ArgumentList '-NoProfile','-Command','{ps}'"]

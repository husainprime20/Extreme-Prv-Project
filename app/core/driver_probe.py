"""Talk to the experimental ExtremeHypervisor kernel driver (M0 probe).

Layout must match ``driver/src/ExtremeHypervisor.h`` exactly:
all-UINT32 fields, 64 bytes total. The IOCTL uses CTL_CODE with
FILE_DEVICE_UNKNOWN (0x22), function 0x800, METHOD_BUFFERED.

Status meaning:
  ok           - driver loaded and answered (caps are real CPU facts)
  not_running  - no device (driver not installed / test-signing off)
  error        - device exists but the query failed
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

from .paths import is_windows

DEVICE_PATH = r"\\.\ExtremeHypervisor"
IOCTL_GET_CAPS = (0x22 << 16) | (0x800 << 2)  # CTL_CODE(0x22, 0x800, 0, 0)

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80

VENDOR_INTEL = 1
VENDOR_AMD = 2
VENDOR_UNKNOWN = 0

FLAG_VMX_SUPPORTED = 0x00000001
FLAG_SVM_SUPPORTED = 0x00000002
FLAG_EPT_SUPPORTED = 0x00000004
FLAG_NPT_SUPPORTED = 0x00000008
FLAG_UNRESTRICTED_GUEST = 0x00000010
FLAG_VMX_ON_TRIAL_OK = 0x00000020


class ExtremeCaps(ctypes.Structure):
    _fields_ = [
        ("Vendor", ctypes.c_uint32),
        ("Flags", ctypes.c_uint32),
        ("Cores", ctypes.c_uint32),
        ("VmxOnSuccessMask", ctypes.c_uint32),
        ("VmxOnFailMask", ctypes.c_uint32),
        ("Reserved", ctypes.c_uint32 * 11),
    ]


SIZEOF_CAPS = ctypes.sizeof(ExtremeCaps)  # 64 - driver/dev must agree


@dataclass
class DriverStatus:
    state: str  # ok | not_running | error
    detail: str = ""
    caps: ExtremeCaps | None = None

    def vendor_name(self) -> str:
        if self.caps is None:
            return "unknown"
        return {VENDOR_INTEL: "Intel", VENDOR_AMD: "AMD"}.get(
            self.caps.Vendor, "unknown")

    def report(self) -> str:
        if self.state != "ok" or self.caps is None:
            return (f"ExtremeHypervisor driver: {self.state} ({self.detail}). "
                    "It is an experimental M0 probe - see driver/README.md. "
                    "ExtremeAppPlayer runs fine without it (WHPX/TCG).")
        caps = self.caps
        feats = []
        for flag, label in [
            (FLAG_VMX_SUPPORTED, "VT-x"),
            (FLAG_SVM_SUPPORTED, "AMD-V"),
            (FLAG_EPT_SUPPORTED, "EPT"),
            (FLAG_NPT_SUPPORTED, "NPT"),
            (FLAG_UNRESTRICTED_GUEST, "unrestricted guest"),
            (FLAG_VMX_ON_TRIAL_OK, "VMXON trial per-core OK"),
        ]:
            if caps.Flags & flag:
                feats.append(label)
        return (f"ExtremeHypervisor (M0 probe) OK: CPU={self.vendor_name()}, "
                f"cores={caps.Cores}, features={', '.join(feats) or 'none'}, "
                f"VMXON ok mask=0x{caps.VmxOnSuccessMask:08x} "
                f"fail mask=0x{caps.VmxOnFailMask:08x}. "
                "NOTE: M0 is a capability probe only - it cannot run guests yet "
                "(see driver roadmap).")


def query_driver() -> DriverStatus:
    if not is_windows():
        return DriverStatus("not_running", "not on Windows")
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateFileW(
        DEVICE_PATH, GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL, None,
    )
    invalid = wintypes.HANDLE(-1).value
    if not handle or handle == invalid:
        return DriverStatus("not_running", "device not found (driver not loaded)")
    try:
        caps = ExtremeCaps()
        returned = ctypes.c_ulong(0)
        ok = kernel32.DeviceIoControl(
            handle, IOCTL_GET_CAPS, None, 0,
            ctypes.byref(caps), SIZEOF_CAPS, ctypes.byref(returned), None,
        )
        if not ok:
            return DriverStatus("error", f"DeviceIoControl failed (GLE={ctypes.get_last_error()})")
        return DriverStatus("ok", caps=caps)
    finally:
        kernel32.CloseHandle(handle)

# ExtremeHypervisor — our own no-Hyper-V engine (roadmap + M0)

Goal (your words): **a real kernel driver, no Hyper-V dependency, using
CPU + GPU on all machines**, powering a professional AppPlayer.

## Status: M0 shipped (capability probe) — NOT a hypervisor yet

| Milestone | What | State |
| --- | --- | --- |
| **M0 — Probe** | Device + IOCTL, CPU vendor/VT-x/AMD-V/EPT/NPT detection, per-core VMXON trial | ✅ Code in `src/`, checker tool, app integration (Setup → Check driver). **Verified on real hardware (Dec 2026): Intel i7-2600-class, VMXON succeeded on all 8 threads, no freeze (affinity-pinned inline trial).** |
| M1 — Minimal VM | VMCS/VMCB setup, EPT/NPT identity map, VM-entry of a trivial guest loop, exit handling for CPUID | ⬜ Design in `docs/ioctl-api.md` |
| M2 — QEMU backend | Fork QEMU with an `extreme` accelerator speaking our IOCTLs (create VM/vCPU, map RAM, run loop, interrupt injection) — a Windows KVM | ⬜ |
| M3 — Devices + GPU | Virtio devices stay in QEMU userspace; GPU = gfxstream host rendering (same model the official emulator uses — **no VFIO passthrough needed**) | ⬜ (design) |
| M4 — Ship it | EV code-signing cert + WHQL attestation, installer service, crash-safe VM teardown | ⬜ ($$$ + weeks of Microsoft paperwork) |

**Why not just "write the driver" in one session?** A production
type-2 hypervisor is a person-months kernel project (VMX/SVM lifecycle,
EPT-violation handling, APICv, TLB shootdown, per-vCPU kernel threads
blocked in VMX-root mode, crash recovery), it cannot be compiled or
tested without Windows + WDK + a test machine, and Windows simply will
not load it for end users without WHQL signing. Anyone who hands you a
"complete custom hypervisor" from a chat sandbox is handing you
untested, unloadable code. M0 above is real, structured, and is the
correct first milestone — the ioctl surface in `docs/ioctl-api.md` is
designed so M1/M2 don't change the app.

## What M0 does today

- `\Device\ExtremeHypervisor` + `\\.\ExtremeHypervisor`, IOCTL `0x222000` (`EXTREME_GET_CAPS`)
- Intel: VT-x/EPT (2 MB)/unrestricted-guest detection from MSRs + CPUID, then a **per-core VMXON trial** (affinity-pinned per-core trial, CR4.VMXE save/restore) reporting success/fail masks
- AMD: SVM + nested-paging (NPT) detection
- Known M0 limits: masks track CPU 0–31; caps re-probed per IOCTL; no guest execution

## Try it (Windows dev machine only)

**One-click (recommended):** `BUILD-ON-YOUR-PC.md` is a click-by-click
guide; `dev-test-driver.bat` (as administrator) finds VS + WDK, builds
`ExtremeHypervisor.sln/.vcxproj`, test-signs (`dev-sign.ps1`), enables
test-signing, loads the driver, and runs the checker.
`dev-remove-driver.bat` cleans everything up afterwards. If the machine-installed toolset is missing (MSB8020), the script automatically falls back to `ExtremeHypervisor.NuGet.vcxproj` (NuGet WDK packages, 10.0.26100.6584) — no VS registration required.

Manual route: open `ExtremeHypervisor.sln` in Visual Studio 2022
(with the **Windows Driver Kit** installed), build Release | x64 →
`x64\Release\ExtremeHypervisor.sys`, then follow `build-driver.bat`.
Run `extreme-hv-check.exe` (CI builds it, or the dev script builds it)
or ExtremeAppPlayer → Setup & System → **Check Extreme driver**.

## Performance truth table (unchanged by M0–M2 honesty)

- **Today, fastest real option:** WHPX with Memory Integrity OFF.
- **TCG:** no hypervisor at all, software CPU — slow (see v1.2).
- **ExtremeHypervisor at M2+:** comparable to WHPX on the same CPU
  (the guest executes on bare VT-x/AMD-V either way) — the win is
  owning the stack (no Hyper-V/VBS tax, our scheduling/tuning),
  not magic beyond hardware virtualization speed.

The GPU side never needed a driver: gfxstream renders on the host GPU
from QEMU userspace (that's how M2 gets "CPU + GPU using" on all
machines, Intel/AMD/NVIDIA alike, drivers permitting).

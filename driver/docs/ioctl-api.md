# ExtremeHypervisor IOCTL API (design, M1/M2)

M0 (shipped): `0x800 GET_CAPS` — see `src/ExtremeHypervisor.h`.

Planned extensions (function codes in CTL_CODE(FILE_DEVICE_UNKNOWN, …)):

| Code | Name | Purpose |
| --- | --- | --- |
| 0x801 | `CREATE_VM` | Allocate VM object: RAM regions (phys addr + size from a locked, contiguous allocation), EPT/NPT tables |
| 0x802 | `CREATE_VCPU` | Per-vCPU context: VMCS/VMCB region, MSR bitmaps, APICv state |
| 0x803 | `SET_REGS` / `GET_REGS` | Guest segment/control register state for the run loop |
| 0x804 | `RUN_VCPU` | Enter guest; returns on exit with reason (CPUID, MSR, EPT violation, IO, interrupt window…). Blocks in a dedicated kernel thread per vCPU — this is the KVM_RUN equivalent |
| 0x805 | `INJECT_INTERRUPT` | Virtual interrupt injection (vector, type, error code) |
| 0x806 | `MAP_MEMORY` | Add/replace a guest RAM slot after creation |
| 0x807 | `DESTROY_VM` | Teardown: stop vCPUs, free EPT, unpin pages (crash-safe via rundown protection) |

Design rules (learned from KVM's two decades):

- Userspace (QEMU fork) owns devices, BIOS/UEFI boot, virtio, gfxstream.
  The driver owns only: vCPU scheduling on cores, EPT/NPT, exits.
- No kernel floating point, no blocking at VMX-root `DISPATCH_LEVEL`
  beyond the run loop's own wait discipline.
- Every mapping is MDL-locked; teardown runs even if the QEMU process
  dies (rundown + handle cleanup), because a leaked VMXON core is a
  hard lockup, not a bug report.
- Signing: test-sign for dev; EV cert + WHQL attestation for users.
  There is no legitimate shortcut around driver signature enforcement
  on production Windows, and we won't ship a bypass.

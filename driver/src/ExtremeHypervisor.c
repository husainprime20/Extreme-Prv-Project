/*
 * ExtremeHypervisor.c - M0 capability-probe kernel driver (WDM, no KMDF).
 *
 * STATUS: MILESTONE 0 ONLY. This driver answers "what virtualization
 * does this CPU have, and can VMXON actually execute here?" - it does
 * NOT run guests yet. See driver/README.md for the roadmap
 * (M1 minimal VM loop, M2 QEMU accelerator backend, M3 devices/GPU,
 * M4 signing). Do not ship this to end users expecting a hypervisor.
 *
 * Build: Visual Studio + Windows Driver Kit, x64, Release.
 * Load (dev only): test-signing ON + self-signed cert (build-driver.bat),
 * or a real WHQL/attestation-signed package. Unsigned drivers will not
 * load on production Windows 11 - that is intentional Microsoft policy,
 * not a bug in this code.
 */

#include <ntddk.h>
#include <intrin.h>

#include "ExtremeHypervisor.h"

/* ------------------------------------------------------------------ */
/* CPU feature detection                                              */
/* ------------------------------------------------------------------ */

static UINT32 ExtremeDetectVendor(void)
{
    int regs[4] = {0, 0, 0, 0};
    __cpuid(regs, 0);
    /* CPUID.0 returns the vendor string as EBX, EDX, ECX (NOT
       EBX, ECX, EDX): regs[1]=EBX, regs[2]=ECX (last 4 chars),
       regs[3]=EDX (middle 4 chars). Getting this wrong makes
       every CPU report as unknown (seen on a real machine). */
    if (regs[1] == 'uneG' && regs[3] == 'Ieni' && regs[2] == 'letn')
        return EXTREME_VENDOR_INTEL;   /* "GenuineIntel" */
    if (regs[1] == 'htuA' && regs[3] == 'itne' && regs[2] == 'DMAc')
        return EXTREME_VENDOR_AMD;     /* "AuthenticAMD" */
    return EXTREME_VENDOR_UNKNOWN;
}

static UINT32 ExtremeProbeIntelCaps(void)
{
    UINT32 flags = 0;
    int regs[4] = {0, 0, 0, 0};
    UINT64 vmxBasic, procBased, secondary;

    /* CPUID FIRST: reading VMX MSRs on a CPU without VT-x (or with it
       disabled in BIOS) raises #GP -> bugcheck. Never touch 0x480-0x48C
       until ECX.VMX is confirmed. (i7-2600 class CPUs: VMX present.) */
    __cpuid(regs, 1);
    if (!(regs[2] & 0x20)) return 0;                      /* ECX.VMX clear */
    flags |= EXTREME_FLAG_VMX_SUPPORTED;
    if (regs[2] & 0x80000000u) { /* hypervisor present bit (informational) */ }

    vmxBasic = __readmsr(0x480);                         /* IA32_VMX_BASIC */
    procBased = __readmsr(0x482);                        /* IA32_VMX_PROCBASED_CTLS */
    secondary = __readmsr(0x48B);                        /* IA32_VMX_PROCBASED_CTLS2 */

    /* EPT: IA32_VMX_EPT_VPID_CAP (0x48C) bit 0 = execute-only promotion etc;
       bit 6 = 2MB pages. Require the MSR readable + VMX basic sane. */
    if (vmxBasic != 0 && (vmxBasic & 0xFFF) != 0) {
        const UINT64 eptCap = __readmsr(0x48C);
        if (eptCap & 0x40) flags |= EXTREME_FLAG_EPT_SUPPORTED;   /* 2MB pages */
    }
    if (procBased & 0x00800000u) flags |= EXTREME_FLAG_UNRESTRICTED_GUEST;
    if (secondary & 0x00000002u) { /* enable_rdtscp announce-capable */ }
    return flags;
}

static UINT32 ExtremeProbeAmdCaps(void)
{
    UINT32 flags = 0;
    int regs[4] = {0, 0, 0, 0};
    __cpuid(regs, 0x80000001);
    if (regs[2] & 0x4) flags |= EXTREME_FLAG_SVM_SUPPORTED;       /* ECX.SVM */
    if (regs[2] & 0x200) flags |= EXTREME_FLAG_NPT_SUPPORTED;     /* ECX.NP */
    return flags;
}

/* ------------------------------------------------------------------ */
/* Per-core VMXON trial (Intel only)                                  */
/* ------------------------------------------------------------------ */

typedef struct _EXTREME_VMX_TRIAL_CONTEXT {
    volatile LONG SuccessMask;
    volatile LONG FailMask;
    UINT64 VmxonPhysicalAddress;
} EXTREME_VMX_TRIAL_CONTEXT, *PEXTREME_VMX_TRIAL_CONTEXT;

/* Runs on the CPU the caller has pinned this thread to, at
   PASSIVE_LEVEL. The VMXON region is allocated once by the caller
   and reused across CPUs. */
static void ExtremeVmxTrialOnCurrentCpu(
    _In_ PEXTREME_VMX_TRIAL_CONTEXT ctx,
    _In_ PVOID region)
{
    ULONG cpu = KeGetCurrentProcessorNumber();
    UINT64 featureControl = __readmsr(0x3A); /* IA32_FEATURE_CONTROL */
    UINT64 phys;
    UINT64 oldCr4;
    UINT64 vmxOnResult;

    /* Locked FEATURE_CONTROL with VMX disabled (BIOS lockdown):
       VMXON would raise #GP. Skip instead of faulting the kernel. */
    if ((featureControl & 0x1ui64) && ((featureControl & 0x6ui64) == 0)) {
        InterlockedOr(&ctx->FailMask, (LONG)(1u << (cpu & 31)));
        return;
    }

    /* Zeroed region whose revision ID matches IA32_VMX_BASIC[30:0]. */
    RtlZeroMemory(region, PAGE_SIZE);
    *(PUSHORT)region = (USHORT)(__readmsr(0x480) & 0x7FFFFFFFu);
    phys = MmGetPhysicalAddress(region).QuadPart;

    oldCr4 = __readcr4();
    __writecr4(oldCr4 | 0x2000ui64); /* CR4.VMXE */

    /* __vmx_on returns 0 on success (CF/ZF clear path in MSVC intrin). */
    vmxOnResult = __vmx_on((unsigned __int64 *)&phys);
    if (vmxOnResult == 0) {
        __vmx_off();
        InterlockedOr(&ctx->SuccessMask, (LONG)(1u << (cpu & 31)));
    } else {
        InterlockedOr(&ctx->FailMask, (LONG)(1u << (cpu & 31)));
    }
    __writecr4(oldCr4);
}

static EXTREME_CAPS ExtremeCollectCaps(void)
{
    EXTREME_CAPS caps;
    RtlZeroMemory(&caps, sizeof(caps));

    caps.Vendor = ExtremeDetectVendor();
    caps.Cores = (UINT32)KeQueryActiveProcessorCountEx(ALL_PROCESSOR_GROUPS);

    if (caps.Vendor == EXTREME_VENDOR_INTEL) {
        caps.Flags |= ExtremeProbeIntelCaps();
        if (caps.Flags & EXTREME_FLAG_VMX_SUPPORTED) {
            EXTREME_VMX_TRIAL_CONTEXT ctx;
            PHYSICAL_ADDRESS highestAddr;
            PVOID region;
            ULONG cpu;

            RtlZeroMemory(&ctx, sizeof(ctx));
            highestAddr.QuadPart = (ULONGLONG)-1; /* no upper bound */
            region = MmAllocateContiguousMemory(PAGE_SIZE, highestAddr);
            if (region == NULL) {
                caps.VmxOnFailMask = 0xFFFFFFFFu;
            } else {
                /* Pin this thread to each CPU in turn and trial VMXON
                   inline at PASSIVE_LEVEL. (The previous generic-DPC
                   design ran per-CPU DPCs that allocated memory at
                   DISPATCH_LEVEL and froze the whole machine on a real
                   PC - removed.) */
                KeSetSystemAffinityThread(~(KAFFINITY)0);
                for (cpu = 0; cpu < caps.Cores && cpu < 64; cpu++) {
                    KeSetSystemAffinityThread((KAFFINITY)1 << cpu);
                    ExtremeVmxTrialOnCurrentCpu(&ctx, region);
                }
                /* Restore full affinity (the IOCTL thread's normal state).
                   Some header versions declare KeSetSystemAffinityThread
                   returning void, so never rely on a previous-affinity
                   return value (C2186 on a real machine). */
                KeSetSystemAffinityThread(~(KAFFINITY)0);
                MmFreeContiguousMemory(region);
                caps.VmxOnSuccessMask = (UINT32)ctx.SuccessMask;
                caps.VmxOnFailMask = (UINT32)ctx.FailMask;
            }
            if (caps.VmxOnSuccessMask != 0 &&
                caps.VmxOnSuccessMask == (UINT32)((caps.Cores >= 32) ? 0xFFFFFFFFu
                                            : ((1u << caps.Cores) - 1u))) {
                caps.Flags |= EXTREME_FLAG_VMX_ON_TRIAL_OK;
            }
        }
    } else if (caps.Vendor == EXTREME_VENDOR_AMD) {
        caps.Flags |= ExtremeProbeAmdCaps();
    }
    return caps;
}

/* ------------------------------------------------------------------ */
/* Driver plumbing                                                    */
/* ------------------------------------------------------------------ */

static void ExtremeDriverUnload(_In_ PDRIVER_OBJECT DriverObject)
{
    UNICODE_STRING dosName = RTL_CONSTANT_STRING(EXTREME_DOS_DEVICE_NAME);
    IoDeleteSymbolicLink(&dosName);
    if (DriverObject->DeviceObject != NULL) {
        IoDeleteDevice(DriverObject->DeviceObject);
    }
}

static NTSTATUS ExtremeDispatchCreateClose(
    _In_ PDEVICE_OBJECT DeviceObject,
    _Inout_ PIRP Irp)
{
    UNREFERENCED_PARAMETER(DeviceObject);
    Irp->IoStatus.Status = STATUS_SUCCESS;
    Irp->IoStatus.Information = 0;
    IoCompleteRequest(Irp, IO_NO_INCREMENT);
    return STATUS_SUCCESS;
}

static NTSTATUS ExtremeDispatchIoctl(
    _In_ PDEVICE_OBJECT DeviceObject,
    _Inout_ PIRP Irp)
{
    PIO_STACK_LOCATION stack = IoGetCurrentIrpStackLocation(Irp);
    NTSTATUS status = STATUS_SUCCESS;
    ULONG_PTR info = 0;

    UNREFERENCED_PARAMETER(DeviceObject);

    switch (stack->Parameters.DeviceIoControl.IoControlCode) {
    case IOCTL_EXTREME_GET_CAPS: {
        if (stack->Parameters.DeviceIoControl.OutputBufferLength < sizeof(EXTREME_CAPS)) {
            status = STATUS_BUFFER_TOO_SMALL;
            break;
        }
        *(PEXTREME_CAPS)Irp->AssociatedIrp.SystemBuffer = ExtremeCollectCaps();
        info = sizeof(EXTREME_CAPS);
        break;
    }
    default:
        status = STATUS_INVALID_DEVICE_REQUEST;
        break;
    }

    Irp->IoStatus.Status = status;
    Irp->IoStatus.Information = info;
    IoCompleteRequest(Irp, IO_NO_INCREMENT);
    return status;
}

NTSTATUS DriverEntry(
    _In_ PDRIVER_OBJECT DriverObject,
    _In_ PUNICODE_STRING RegistryPath)
{
    NTSTATUS status;
    PDEVICE_OBJECT deviceObject = NULL;
    UNICODE_STRING deviceName = RTL_CONSTANT_STRING(EXTREME_DEVICE_NAME_FULL);
    UNICODE_STRING dosName = RTL_CONSTANT_STRING(EXTREME_DOS_DEVICE_NAME);

    UNREFERENCED_PARAMETER(RegistryPath);

    status = IoCreateDevice(
        DriverObject, 0, &deviceName, FILE_DEVICE_UNKNOWN,
        FILE_DEVICE_SECURE_OPEN, FALSE, &deviceObject);
    if (!NT_SUCCESS(status)) return status;

    status = IoCreateSymbolicLink(&dosName, &deviceName);
    if (!NT_SUCCESS(status)) {
        IoDeleteDevice(deviceObject);
        return status;
    }

    DriverObject->DriverUnload = ExtremeDriverUnload;
    DriverObject->MajorFunction[IRP_MJ_CREATE] = ExtremeDispatchCreateClose;
    DriverObject->MajorFunction[IRP_MJ_CLOSE] = ExtremeDispatchCreateClose;
    DriverObject->MajorFunction[IRP_MJ_DEVICE_CONTROL] = ExtremeDispatchIoctl;

    /* Serial log line visible in DebugView / kernel debugger. */
    DbgPrint("ExtremeHypervisor: M0 probe driver loaded. "
             "This is NOT a hypervisor yet (see driver/README.md).\n");
    return STATUS_SUCCESS;
}

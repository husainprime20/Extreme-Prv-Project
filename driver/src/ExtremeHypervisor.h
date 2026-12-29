/*
 * ExtremeHypervisor.h - IOCTL interface shared by the kernel driver
 * (ExtremeHypervisor.c) and user-mode tools (extreme-hv-check.cpp).
 *
 * This header is the M0 contract: a capability probe. Later milestones
 * (see driver/README.md) extend it with VM create/run IOCTLs; field
 * layout of EXTREME_CAPS stays stable and all-UINT32 (64 bytes) so the
 * Python probe in app/core/driver_probe.py can parse it directly.
 */
#pragma once

#include <basetsd.h> /* UINT32 in both kernel and user mode; includer
                        supplies CTL_CODE (ntddk.h / winioctl.h) */

#define EXTREME_DEVICE_NAME_FULL   L"\\Device\\ExtremeHypervisor"
#define EXTREME_DOS_DEVICE_NAME    L"\\DosDevices\\ExtremeHypervisor"
#define EXTREME_USER_DEVICE_PATH   L"\\\\.\\ExtremeHypervisor"

#define EXTREME_VENDOR_UNKNOWN 0u
#define EXTREME_VENDOR_INTEL   1u
#define EXTREME_VENDOR_AMD     2u

#define EXTREME_FLAG_VMX_SUPPORTED        0x00000001u
#define EXTREME_FLAG_SVM_SUPPORTED        0x00000002u
#define EXTREME_FLAG_EPT_SUPPORTED        0x00000004u
#define EXTREME_FLAG_NPT_SUPPORTED        0x00000008u
#define EXTREME_FLAG_UNRESTRICTED_GUEST   0x00000010u
#define EXTREME_FLAG_VMX_ON_TRIAL_OK      0x00000020u

typedef struct _EXTREME_CAPS {
    UINT32 Vendor;            /* EXTREME_VENDOR_* */
    UINT32 Flags;             /* EXTREME_FLAG_* bitmask */
    UINT32 Cores;             /* logical processors probed */
    UINT32 VmxOnSuccessMask;  /* bit n set if VMXON trial succeeded on CPU n */
    UINT32 VmxOnFailMask;     /* bit n set if VMXON trial failed on CPU n */
    UINT32 Reserved[11];
} EXTREME_CAPS, *PEXTREME_CAPS;

/* CTL_CODE(FILE_DEVICE_UNKNOWN=0x22, 0x800, METHOD_BUFFERED=0, FILE_ANY_ACCESS=0) */
#define IOCTL_EXTREME_GET_CAPS \
    CTL_CODE(FILE_DEVICE_UNKNOWN, 0x800, METHOD_BUFFERED, FILE_ANY_ACCESS)

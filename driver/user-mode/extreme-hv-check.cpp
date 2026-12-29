// extreme-hv-check.cpp - query the ExtremeHypervisor M0 probe driver.
//
// Build (Developer Command Prompt for VS, x64):
//   cl /EHsc extreme-hv-check.cpp /Fe:extreme-hv-check.exe
// The GitHub Actions windows build compiles this automatically.
//
// Exit codes: 0 = driver answered, 2 = driver not running, 3 = IOCTL error.
#include <windows.h>
#include <winioctl.h>
#include <cstdio>
#include "../src/ExtremeHypervisor.h"

int main() {
    HANDLE dev = CreateFileW(EXTREME_USER_DEVICE_PATH,
                             GENERIC_READ | GENERIC_WRITE,
                             FILE_SHARE_READ | FILE_SHARE_WRITE,
                             nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (dev == INVALID_HANDLE_VALUE) {
        std::printf("{\"state\":\"not_running\",\"detail\":\"device not found "
                    "(install the M0 driver in test-signing mode first)\"}\n");
        return 2;
    }

    EXTREME_CAPS caps{};
    DWORD returned = 0;
    BOOL ok = DeviceIoControl(dev, IOCTL_EXTREME_GET_CAPS, nullptr, 0,
                              &caps, sizeof(caps), &returned, nullptr);
    CloseHandle(dev);
    if (!ok || returned < sizeof(caps)) {
        std::printf("{\"state\":\"error\",\"gle\":%lu}\n", GetLastError());
        return 3;
    }

    const char* vendor = caps.Vendor == EXTREME_VENDOR_INTEL ? "Intel"
                       : caps.Vendor == EXTREME_VENDOR_AMD   ? "AMD"
                                                             : "unknown";
    std::printf(
        "{\"state\":\"ok\",\"vendor\":\"%s\",\"flags\":%u,\"cores\":%u,"
        "\"vmxon_ok_mask\":%u,\"vmxon_fail_mask\":%u,"
        "\"vmx\":%s,\"svm\":%s,\"ept\":%s,\"npt\":%s,"
        "\"unrestricted_guest\":%s,\"vmxon_trial_all_ok\":%s}\n",
        vendor, caps.Flags, caps.Cores,
        caps.VmxOnSuccessMask, caps.VmxOnFailMask,
        (caps.Flags & EXTREME_FLAG_VMX_SUPPORTED) ? "true" : "false",
        (caps.Flags & EXTREME_FLAG_SVM_SUPPORTED) ? "true" : "false",
        (caps.Flags & EXTREME_FLAG_EPT_SUPPORTED) ? "true" : "false",
        (caps.Flags & EXTREME_FLAG_NPT_SUPPORTED) ? "true" : "false",
        (caps.Flags & EXTREME_FLAG_UNRESTRICTED_GUEST) ? "true" : "false",
        (caps.Flags & EXTREME_FLAG_VMX_ON_TRIAL_OK) ? "true" : "false");
    return 0;
}

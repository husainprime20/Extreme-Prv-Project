"""Guard rails for the shipped driver build assets (v1.3 follow-up).

The M0 driver can't be compiled in this sandbox (no Windows/WDK), so
these tests pin the things that CAN be verified anywhere: the VS
project is well-formed XML referencing the right source + WDM toolset,
the solution references the project GUID, the dev scripts exist, and
the C source keeps its CPUID-before-MSR safety ordering.
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "driver"
NS = "{http://schemas.microsoft.com/developer/msbuild/2003}"


def test_vcxproj_is_valid_wdm_driver_project():
    tree = ET.parse(DRIVER / "ExtremeHypervisor.vcxproj")
    root = tree.getroot()
    text = (DRIVER / "ExtremeHypervisor.vcxproj").read_text(encoding="utf-8")

    toolsets = {el.text for el in root.iter(f"{NS}PlatformToolset")}
    assert "WindowsKernelModeDriver10.0" in toolsets

    compiles = {
        el.get("Include") for el in root.iter(f"{NS}ClCompile")
    }
    assert r"src\ExtremeHypervisor.c" in compiles

    assert "<DriverType>WDM</DriverType>" in text
    assert "<ConfigurationType>Driver</ConfigurationType>" in text


def test_solution_references_project_guid():
    vcx = (DRIVER / "ExtremeHypervisor.vcxproj").read_text(encoding="utf-8")
    sln = (DRIVER / "ExtremeHypervisor.sln").read_text(encoding="utf-8")
    guid = vcx.split("<ProjectGuid>")[1].split("</ProjectGuid>")[0]
    assert guid in sln
    assert "ExtremeHypervisor.vcxproj" in sln


def test_dev_scripts_and_guide_exist():
    for name in (
        "dev-test-driver.bat",
        "dev-remove-driver.bat",
        "dev-sign.ps1",
        "BUILD-ON-YOUR-PC.md",
    ):
        assert (DRIVER / name).is_file(), name
    bat = (DRIVER / "dev-test-driver.bat").read_text(encoding="utf-8", errors="ignore")
    # The orchestrator must build via the shipped project + sign + load.
    assert "ExtremeHypervisor.vcxproj" in bat
    assert "dev-sign.ps1" in bat
    assert "sc create ExtremeHypervisor" in bat
    assert "testsigning on" in bat


def test_dev_bat_has_no_block_breaking_parens():
    # Regression (user report): an echo inside a parenthesized if-block
    # containing "(WDK)" closed the block early -> cmd.exe died with
    # "not was unexpected at this time" right after "VS found:".
    bat = (DRIVER / "dev-test-driver.bat").read_text(encoding="utf-8", errors="ignore")
    assert "(WDK)" not in bat
    # WDK probe must filter dir stdout ("File Not Found" is not a path).
    assert 'findstr /I /C:"ntddk.h"' in bat


def test_dev_bat_detects_msb8020_and_logs_build():
    # The script must capture the build log and call out MSB8020
    # (kernel toolset not registered) with an automatic NuGet fallback
    # build, so the user sees progress instead of raw msbuild noise.
    bat = (DRIVER / "dev-test-driver.bat").read_text(encoding="utf-8", errors="ignore")
    assert "build.log" in bat
    assert "MSB8020" in bat
    assert "NuGet WDK" in bat
    assert "BUILD_RC" in bat  # exit code captured before type resets it


def test_nuget_fallback_project_and_packages():
    # The MSB8020 escape hatch: a NuGet-based project modeled on the
    # dokany/HyperDbg structure, pinned to the VS2022-matched
    # 10.0.26100.6584 package family (verified against real projects).
    pkgs = (DRIVER / "packages.config").read_text(encoding="utf-8")
    for pid in (
        "Microsoft.Windows.SDK.CPP",
        "Microsoft.Windows.SDK.CPP.x64",
        "Microsoft.Windows.WDK.x64",
    ):
        assert f'id="{pid}"' in pkgs
    assert 'version="10.0.26100.6584"' in pkgs

    tree = ET.parse(DRIVER / "ExtremeHypervisor.NuGet.vcxproj")
    root = tree.getroot()
    text = (DRIVER / "ExtremeHypervisor.NuGet.vcxproj").read_text(encoding="utf-8")
    assert "Microsoft.Windows.WDK.x64.props" in text
    assert "EnsureNuGetPackageBuildImports" in text
    compiles = {el.get("Include") for el in root.iter(f"{NS}ClCompile")}
    assert r"src\ExtremeHypervisor.c" in compiles

    # The dev script must fall back to NuGet on MSB8020 and restore first.
    bat = (DRIVER / "dev-test-driver.bat").read_text(encoding="utf-8", errors="ignore")
    assert "ExtremeHypervisor.NuGet.vcxproj" in bat
    assert "restore" in bat and "packages.config" in bat
    # Regression: the nuget.exe bootstrap URL must be the real dist.nuget.org
    # "latest" path - "/v6/latest/" returns BlobNotFound (seen on user PC).
    assert "dist.nuget.org/win-x86-commandline/latest/nuget.exe" in bat
    assert "v6/latest" not in bat
    assert "curl.exe" in bat  # fallback downloader if PowerShell fails
    # Third fallback: direct cl/link compile against restored NuGet packages
    # (NuGet MSBuild still needs the VSIX-registered toolset - MSB8020 on
    # machines where only headers/libs are portable).
    assert "vcvarsall.bat" in bat
    assert "/kernel" in bat and "DRIVER:WDM" in bat
    assert "direct_build" in bat
    assert "c\\lib\\10.0.26100.0\\km\\x64" in bat  # NuGet lib layout probe
    # Elevation must be integrity-based (net session false-positives for
    # admin users and cert import to LocalMachine then fails denied).
    assert "S-1-16-12288" in bat and "RunAs" in bat
    # First enable of test-signing needs a reboot before load - the
    # script must stop gracefully there instead of erroring at sc start.
    assert "TS_WAS_ON" in bat and "just enabled" in bat
    # bcdedit pads values into columns (many spaces) - the single-space
    # pattern "testsigning Yes" never matches; chain two findstr calls.
    assert '| findstr /C:"Yes"' in bat
    # A still-loaded driver locks its .sys image; the rebuild must
    # stop+delete the old service BEFORE linking (LNK1104 otherwise).
    assert bat.index("sc stop ExtremeHypervisor") < bat.index("[1/5]")


def test_dev_sign_repairs_cert_store_acls():
    # On debloated Windows images the LocalMachine cert-store ACLs can be
    # broken, failing Import-Certificate with Access Denied even for
    # administrators. dev-sign.ps1 must repair ACLs and fall back to
    # certutil instead of dying at the first import.
    ps1 = (DRIVER / "dev-sign.ps1").read_text(encoding="utf-8")
    assert "SystemCertificates" in ps1 and "Set-Acl" in ps1
    assert "certutil.exe" in ps1


def test_driver_source_vendor_constants_and_header_independence():
    # Regressions from the first real cl compile (user PC): 'letna' was a
    # 5-character constant (C2015), the AuthenticAMD constants were in the
    # wrong registers/order, and neither MAX_LARGE_INTEGER nor MAX_QUAD is
    # defined by the 26100 headers in the direct cl/link flow - so the
    # source builds its PHYSICAL_ADDRESS explicitly. The VMXON trial
    # must NOT use the generic-DPC mechanism: per-CPU DPCs allocating
    # memory at DISPATCH_LEVEL froze the whole machine on a real PC.
    # It now pins the thread per CPU and trials inline at PASSIVE.
    src = (DRIVER / "src" / "ExtremeHypervisor.c").read_text(encoding="utf-8")
    assert "'letn'" in src and "'letna'" not in src
    assert "'htuA'" in src and "'DMAc'" in src
    # CPUID.0 vendor order is EBX, EDX, ECX - swapping ECX/EDX made
    # the first real run report vendor=unknown (flags=0).
    assert "regs[3] == 'Ieni'" in src and "regs[2] == 'letn'" in src
    assert "regs[2] == 'Ieni'" not in src
    assert "MAX_QUAD" not in src and "MAX_LARGE_INTEGER" not in src
    assert "highestAddr.QuadPart" in src
    assert "KeGenericCallDpc(" not in src  # froze the user machine (deadlock)
    assert "KeSetSystemAffinityThread" in src
    assert "ExtremeVmxTrialOnCurrentCpu" in src
    assert "0x6ui64" in src  # FEATURE_CONTROL locked+disabled guard
    assert "~(KAFFINITY)0" in src and "savedAffinity" not in src


def test_intel_probe_checks_cpuid_before_vmx_msrs():
    src = (DRIVER / "src" / "ExtremeHypervisor.c").read_text(encoding="utf-8")
    probe = src.split("ExtremeProbeIntelCaps")[1].split("ExtremeProbeAmdCaps")[0]
    # Safety: the VMX-present CPUID bit must gate ALL VMX MSR reads,
    # otherwise __readmsr faults the kernel (bugcheck) on CPUs without
    # VT-x or with it disabled in BIOS.
    cpuid_at = probe.index("__cpuid(regs, 1)")
    guard_at = probe.index("if (!(regs[2] & 0x20)) return 0;")
    msr_at = probe.index("__readmsr(0x480)")
    assert cpuid_at < guard_at < msr_at


def test_guide_covers_the_essentials():
    guide = (DRIVER / "BUILD-ON-YOUR-PC.md").read_text(encoding="utf-8")
    for needle in (
        "Windows Driver Kit",
        "Secure Boot",
        "dev-test-driver.bat",
        "dev-remove-driver.bat",
        "vmxon_trial_all_ok",
        "Troubleshooting",
    ):
        assert needle in guide, needle

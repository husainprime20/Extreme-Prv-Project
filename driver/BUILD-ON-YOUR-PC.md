# Build + test the ExtremeHypervisor M0 driver on YOUR PC

Written for: **i7-2600 (2nd gen), 8GB DDR3, GT 730, VS2022 C++ already installed.**
This is a *developer test* on your own machine — test-signing mode only.
When you're done, `dev-remove-driver.bat` puts Windows back to normal.

> ⚠️ Keep a backup/Windows recovery handy the first time you load any
> kernel driver. If Windows blue-screens, reboot — the driver only runs
> while loaded; `dev-remove-driver.bat` + reboot removes it completely.

## What you'll do (overview)

1. Install the **Windows Driver Kit (WDK)** — the one missing piece
2. Download this repo's `driver` folder
3. Check two BIOS settings (VT-x ON, Secure Boot OFF)
4. Right-click `dev-test-driver.bat` → **Run as administrator** (it builds,
   signs, loads the driver, and runs the checker — reboot in the middle
   the first time is normal)
5. Read the checker output, and check in the app: **Setup → Check Extreme driver**
6. Cleanup with `dev-remove-driver.bat`

---

## Step 1 — Install the WDK

You already have Visual Studio C++. The WDK is a separate add-on from Microsoft:

1. Open <https://learn.microsoft.com/windows-hardware/drivers/download-the-wdk>
2. Download the **WDK for Visual Studio 2022** (match your VS version —
   the page lists which WDK goes with which VS2022 update)
3. Install it (a few GB). The **Windows SDK** comes with it; accept defaults,
   you don't need to select extra features.

Don't have a specific VS2022 update? The latest WDK works with recent
VS2022 versions — if the build later says "WindowsKernelModeDriver10.0
toolset not found", your VS/WDK versions are mismatched: update VS via
Visual Studio Installer, or install the WDK matching your VS.

## Step 2 — Get the driver files

From the repo page (branch `arena/f1ccd28e-extreme-prv-project`):

- **Code → Download ZIP** (whole repo), unzip somewhere simple like `C:\Extreme\`
- …or just download the `driver` folder files individually.

You need these together in one folder (`driver\`):

```
ExtremeHypervisor.sln / .vcxproj   <- ready-made VS project (no manual setup)
src\ExtremeHypervisor.c / .h       <- the driver source
user-mode\extreme-hv-check.cpp     <- checker tool source
dev-test-driver.bat                <- one-click build+load
dev-remove-driver.bat              <- cleanup
dev-sign.ps1                       <- dev certificate helper (used by the bat)
```

## Step 3 — BIOS checks (important!)

Restart → enter BIOS/UEFI setup (usually **Del** or **F2** at boot):

- **CPU Virtualization / VT-x / Intel Virtualization Technology → Enabled**
  (without this, the VMXON trial will fail on all cores)
- **Secure Boot → Disabled** (required for Windows test-signing mode;
  `bcdedit /set testsigning on` will refuse while Secure Boot is on)

Save & exit.

## Step 4 — Run the one-click script

In the `driver` folder: **right-click `dev-test-driver.bat` → Run as administrator.**

It will:
1. Find your Visual Studio + check the WDK is installed
2. Build `ExtremeHypervisor.sys` (Release x64) with MSBuild
3. Create a local dev certificate, trust it on *this PC only*, test-sign the .sys
4. Enable test-signing (`bcdedit /set testsigning on`)
5. Load the driver (`sc create` + `sc start`)
6. Build + run `extreme-hv-check.exe`

**First time:** after step 4, test-signing needs a **reboot** before the
driver will load. If the script stops with "Driver did not start",
**reboot the PC and run `dev-test-driver.bat` again** — it rebuilds
quickly and continues.

Prefer the GUI? Double-click `ExtremeHypervisor.sln`, set **Release | x64**,
**Build → Build Solution** — same result. The script just automates
signing + loading + checking.

## Step 5 — Read the result (expected on your i7-2600)

Checker prints one JSON line, something like:

```json
{"state":"ok","vendor":"Intel","flags":53,"cores":8,"vmxon_ok_mask":255,"vmxon_fail_mask":0,"vmx":true,"svm":false,"ept":true,"npt":false,"unrestricted_guest":true,"vmxon_trial_all_ok":true}
```

| Field | Meaning | Expected (i7-2600) |
|---|---|---|
| `vendor` | CPU maker | `"Intel"` |
| `vmx` / `ept` / `unrestricted_guest` | VT-x, nested paging, unrestricted guest | all `true` |
| `cores` | logical processors | `8` (4c/8t) |
| `vmxon_ok_mask` | bit *n* = VMXON succeeded on core *n* | `255` (0xFF = all 8) |
| `vmxon_trial_all_ok` | every core passed the real VMXON test | `true` |

`flags: 53` = binary `110101` (VMX + EPT + unrestricted + trial-ok bits set).

`{"state":"not_running", ...}` = driver isn't loaded (see Troubleshooting).
You can also see the same result inside the app:
**ExtremeAppPlayer → Setup & System → 🔧 Check Extreme driver**.

**Send me this JSON line** — it tells us exactly where M1 stands on your CPU.

## Troubleshooting

| Symptom | Cause → fix |
|---|---|
| Script: "WDK not found" | Install the WDK (Step 1), matching your VS2022 version |
| Build error: error MSB8020 toolset not found | Open the .sln in VS → right-click solution → **Retarget solution** → Build once — VS will pick your installed WDK. If nothing is offered, the WDK toolset was never registered into your VS (version mismatch). Fix in this order: 1) update VS2022 in Visual Studio Installer, 2) re-run the WDK installer and choose **Repair** — WDK registers its toolset into the updated VS. Latest VS + latest WDK always match. Alternative: install the WDK paired with your VS version (the download page lists them per VS version; e.g. VS2022 17.10–17.14 pairs with WDK 10.0.26100, NOT 10.0.28000) — then re-run the script. Diagnose first: in cmd run `dir "C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Microsoft\VC\v170\Platforms\x64\PlatformToolsets"` — if no `WindowsKernelModeDriver10.0` folder is listed, toolset registration failed and WDK Repair is the fix — close Visual Studio first, then Control Panel → Windows Driver Kit (your version) → Change → Repair, then re-run the `dir` diagnostic: the `WindowsKernelModeDriver10.0` folder must appear before building. **Automatic fallback:** the script detects MSB8020 and rebuilds via NuGet (`ExtremeHypervisor.NuGet.vcxproj` + `packages.config`, WDK/SDK 10.0.26100.6584) — no VS registration needed, just internet once for the packages. If NuGet MSBuild also hits MSB8020 (toolset needs the WDK VSIX registered in VS), the script compiles directly with `cl/link` against the restored packages |
| "Could not enable test-signing" | Secure Boot is ON → disable it in BIOS, reboot, retry |
| Driver won't start (first run) | Test-signing needs a reboot → reboot, run the script again |
| Checker: `not_running` | Driver service not started — re-run script as admin; check `sc query ExtremeHypervisor` |
| `vmxon_trial_all_ok: false`, all cores fail | VT-x disabled in BIOS, **or** Hyper-V/VBS currently owns the CPU. BIOS fix first; if that fails, note it — with Hyper-V active, a third-party VMXON is expected to fail |
| Some cores fail, most pass | Unusual — send me the JSON, we'll dig in |
| Blue screen during test | Reboot; remove driver (`dev-remove-driver.bat`); send me the stop code (e.g. in Reliability Monitor / `C:\Windows\Minidump`) |
| Watermark "Test Mode" on desktop | Normal while test-signing is on; gone after cleanup + reboot |

## Step 6 — Cleanup (when done testing)

Run **`dev-remove-driver.bat`** as administrator: stops + deletes the
driver service, turns test-signing **off**, removes the dev certificates.
Then reboot. Windows is back to normal (watermark gone).

## What next?

- M0 working on your PC = foundation proven. **M1 (running a real guest)**
  is the next milestone — that's the big kernel-engineering phase
  (see `README.md` roadmap + `docs/ioctl-api.md`), not a script.
- Keep developing the app on WHPX meanwhile — that's still the fastest
  real engine today, and your GT 730 settings are in the app profiles.

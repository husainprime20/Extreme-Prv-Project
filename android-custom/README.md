# Extreme custom Android image (build your own AOSP)

ExtremeAppPlayer can boot **your own compiled Android image** instead of
Google's stock emulator image — debloated, with Extreme props, and (if
you bake it in) the Extreme Game Center home screen preinstalled.

## The honest limits first

- **This sandbox/CI cannot build AOSP.** Here: 2 CPUs, ~4 GB RAM, 19 GB
  disk. AOSP needs **≥16 GB RAM (32 recommended), ≥250 GB SSD, 8+ cores,
  2–8 hours** and ~200 GB of source. GitHub-hosted runners don't fit either.
  You need a real Linux PC (or a rented build box) for `build-extreme-image.sh`.
- **A custom image does not remove the hypervisor question.** On Windows
  the image still runs inside the emulator VM: WHPX (Hyper-V) for speed,
  or TCG software emulation with zero hypervisor (slow). What a custom
  image *does* remove is stock bloat and stock behaviour, and it makes
  the device genuinely "ours".
- A **custom Windows hypervisor driver** (what would make it *exactly*
  like MSI/BlueStacks underneath) is a multi-month kernel-driver project
  + Microsoft WHQL/EV code signing. Not something that can be honestly
  produced in a web session — and test-signing builds won't load on
  normal Windows 11. We don't fake that.

So the performance ladder on Windows is:

| Setup | Hypervisor? | Speed |
| --- | --- | --- |
| WHPX + Memory Integrity **OFF** | Hyper-V platform only | **Fastest** — same engine class as MSI/BS use underneath |
| WHPX + Memory Integrity ON | Hyper-V + VBS/HVCI tax | ~5–30% slower (all emulators incl. MSI) |
| TCG (`Low PC — NO hypervisor` preset) | **None at all** | Slow: ~15–40 FPS in light games; for PCs where virtualization/Hyper-V conflicts break everything |
| Custom AOSP image + WHPX, HVCI off | Hyper-V platform only | Fastest **and** fully ours: debloat + props baked in |

## Build it (Linux PC)

```bash
cd android-custom
chmod +x build-extreme-image.sh
./build-extreme-image.sh          # hours; produces ~/extreme-image/
```

What the script does: installs deps → `repo init android-14.0.0_r17` →
sync (~200 GB) → adds `ro.extreme.player` props → builds
`sdk_phone64_x86_64-userdebug` → collects `system.img`, `vendor.img`,
`ramdisk.img`, `userdata.img`, `build.prop` into `~/extreme-image/`.

## Use it (Windows)

1. Copy `~/extreme-image/` to your Windows PC.
2. ExtremeAppPlayer → **Performance & Customize → Our own Android image
   → Pick folder**, choose it (validation checks for `system.img`).
3. **Setup & System → Download & install Android** — this time it only
   downloads the emulator + ADB tools from Google and registers *your*
   image as the `ExtremeAppPlayer` device. No stock image download.
4. Start Android. Your image boots; ExtremeAppPlayer still applies the
   gaming profile (hide stock apps, tweaks), installs the Game Center
   home if missing, and your keymapping profiles work unchanged.

## Going further (baking things in)

- **Game Center home baked in:** build `android-home/` (repo root) into a
  `priv-app` module (`Android.bp`: `android_app` with
  `certificate: "platform"`, `privileged: true`, in
  `packages/apps/ExtremeHome/`) and add it to the product packages while
  removing the stock launcher packages. userdebug images sign with the
  AOSP test keys, which is fine for emulator use.
- **Debloat:** remove packages via `PRODUCT_PACKAGES_REMOVE` in the
  product makefile (`device/generic/goldfish/...` / emulator product),
  or keep runtime hiding (default in ExtremeAppPlayer) — runtime hiding
  is safer across branches and reversible from the Customize page.
- **Props:** `ro.extreme.*` in `device/generic/goldfish/extreme.prop`
  (the script wires the file; include it from the product makefile with
  `PRODUCT_PROPERTY_OVERRIDES += $(file <extreme.prop)`).
- **Play Store:** AOSP emulator images have no Play Store. Either sideload
  APKs via ExtremeAppPlayer's Games page (works today), or flash a GApps
  package into your build — licensing for redistribution is on you;
  personal use builds are the norm.

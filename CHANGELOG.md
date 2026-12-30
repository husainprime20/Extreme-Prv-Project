# Changelog

## Unreleased

- **ExtremeHypervisor M0 verified on real hardware** (i7-2600-class,
  Dec 2026): driver builds/signs/loads via `driver/dev-test-driver.bat`
  and VMXON succeeds on all 8 threads. Bring-up fixes along the way:
  NuGet-WDK + direct `cl/link` build fallbacks (machine toolset
  registration not required), self-elevation via integrity check,
  certificate-store ACL repair in `dev-sign.ps1`, CPUID.0 vendor
  register order (EBX, EDX, ECX), and the VMXON trial rewritten from
  generic-DPCs to an affinity-pinned inline loop (the DPC design
  froze the machine).

## 1.3.0 — S-tier features + ExtremeHypervisor kernel driver (M0)

- **Multi-instance manager**: run several Androids at once (own ports
  5554/5556/5558…, own data), clone/delete instances; extra windows get
  keyboard input by window focus, Main keeps full keymapping/FPS.
- **Controller support**: Xbox/XInput gamepad via a native polling
  thread - left stick moves, right stick aims (always/drag modes),
  buttons bind like keys (`GAMEPAD_*`) in any profile, and your .cfg
  Gamepad binds now import to real bindings.
- **Macro recorder/player**: record your exact input from the
  Keymapping page and replay it (same pipeline, JSON files).
- **FPS overlay**: click-through corner widget over the game window
  with real measured FPS/ms (Customize page toggle).
- **Screen rotate button** (Game Center) for portrait-style games.
- **ExtremeHypervisor driver (M0)**: real WDM kernel driver in
  `driver/` - capability probe (Intel VT-x/EPT, AMD-V/NPT detection,
  per-core VMXON trial) with App integration (Setup → Check Extreme
  driver) and a `extreme-hv-check.exe` CI artifact. Honest roadmap to
  a full hypervisor in `driver/README.md` - M0 does not run guests yet;
  WHPX remains the fast path today.
- **Bug fix (found by hardening CI)**: v1.1/v1.2 crashed on startup
  (uninitialized attribute). CI smoke test now requires the real
  window, not just a live process.

## 1.2.0 — no-hypervisor mode, low-PC preset, your own Android, .cfg import

- **Import your BlueStacks/MSI keymapping (.cfg)**: Keymapping page →
  Import .cfg. Parses Pan shooting mode (toggle Ctrl / suspend P,
  sensitivity + Y-ratio), DPad stick and all tap buttons with labels;
  duplicates/scripts/gamepad alternates reported honestly.
- **Engine selector**: WHPX (fast) or **TCG — no hypervisor at all**
  (software CPU, for low/conflicting PCs, honestly slower).
- **Low PC preset**: 720p, ANGLE, TCG, 60 Hz — boots where Hyper-V/VBS
  breaks other emulators.
- **VBS/HVCI check** on the Setup page: detects Memory Integrity taxing
  Hyper-V emulators and explains the OFF switch (+ reboot, tradeoff).
- **Our own Android image**: `android-custom/build-extreme-image.sh`
  builds a debloated AOSP x86_64 emulator image on a real Linux PC;
  Performance & Customize imports the folder and boots *that* image
  instead of Google's stock one (validated, dedicated AVD).
- Regression guard test against UI identifier corruption (cast_boot).


## 1.1.0 — from VM frontend to gaming emulator shell

Answering "this looks like a VM manager with stock Android" - v1.1 makes
ExtremeAppPlayer behave like MSI/BlueStacks from the player's side:

- **Extreme Game Center home screen**: custom launcher app inside Android
  (sources in `android-home/`, compiled on your PC with javac/aapt2/d8/
  apksigner from the downloaded SDK) replaces the stock Android home.
  Best-effort: any failure falls back to auto-launching your game.
- **Stock apps hidden** (Gmail/Maps/YouTube/Photos…) + gaming device
  setup (immersive nags off, stay-awake, device name) after every boot.
- **Boot straight into last game** option; **Quick Play** tiles on the
  Game Center (Free Fire / PUBG / CODM / Continue) launch + focus + fit
  the game window automatically.
- **Tray play-mode**: minimize launcher to tray while playing, restore
  on tray double-click; tray menu Start/Stop Android.
- **Per-game profiles auto-created** on first launch of each game
  (own layout per game, like MSI/BlueStacks).
- **Customize page**: shell toggles, game-window fit/size, UI accent color.
- Fix: SDK `.bat` tools (sdkmanager/avdmanager) now run via `cmd /c` -
  required for them to launch at all on Windows.
- Setup now also fetches `platforms;android-35` + `build-tools;35.0.0`
  (non-fatal) so the home screen can be compiled locally.

## 1.0.0 — first Windows release

- Windows port of the SwagPlayer concept as **ExtremeAppPlayer**, built on
  Google's official Android Emulator (WHPX + host GPU rendering)
- Small per-user setup; Android SDK + Play Store system image (~6 GB)
  download on first run, with bundled JDK fallback
- Performance presets (Low → Extreme), auto RAM/CPU sizing, `-netfast`,
  animations off, guest refresh-rate targeting
- BlueStacks-style keymapping: WASD stick, shoot-mode mouse aim via Windows
  Raw Input + pointer lock, toggle/hold buttons, wheel bindings,
  visual editor, per-game profiles (preset layouts for Free Fire/MAX,
  PUBG Mobile/BGMI, COD Mobile), F9 suspend hotkey
- Games page: drag-and-drop APK install, app list, launch/uninstall,
  Play Store shortcut; profiles auto-apply per launched package
- Measured live FPS / frame-time from `dumpsys gfxinfo`
- Setup & System page: capability checks with repair hints, DISM
  Hypervisor Platform enable button, one-click Android reset
- GitHub Actions (windows-latest): tests, PyInstaller build, exe smoke
  launch, Inno Setup installer + portable zip artifacts

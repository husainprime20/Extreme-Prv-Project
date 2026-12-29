# Changelog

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

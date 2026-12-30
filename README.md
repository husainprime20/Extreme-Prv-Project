![ExtremeAppPlayer](assets/extremeappplayer.png)

# ExtremeAppPlayer

**Android gaming player for Windows** — BlueStacks-style keymapping, host-GPU
rendering and measured FPS, in a small setup that downloads Android on first run.

ExtremeAppPlayer is the Windows sibling of the Linux SwagPlayer emulator
(`curl -fsSL https://swagplayer.com/install.sh | bash` installs the Linux
build). The Linux build uses Linux-only technology (a redroid container,
DMA-BUF zero-copy display, binderfs/uinput), so it cannot simply be renamed
and run on Windows. ExtremeAppPlayer is therefore a clean Windows build:
it runs Google's official **Android Emulator** and adds the gaming layer
(keymapping, presets, APK management, FPS monitoring) on top.

## Which engine gives more FPS / less latency on Windows?

| Approach | How it works | FPS / latency verdict |
| --- | --- | --- |
| **Official Android Emulator (chosen)** | Hyper-V hypervisor (WHPX) + direct host-GPU rendering (gfxstream). The same engine Android Studio ships. | **Fastest stable option on Windows.** No video-streaming hop between Android and your screen. |
| WSL2 + redroid (SwagPlayer's Linux stack) | A Linux VM inside Windows, Docker inside that, Android frames streamed out. | Slower on Windows: VM-in-VM overhead **plus** encode/stream latency. The Linux DMA-BUF path that makes SwagPlayer fast does not exist through WSLg. |
| MSI App Player / BlueStacks | Proprietary hypervisor + direct rendering + tuned input stack, ~a decade of work. | The benchmark, not reproducible 1:1. ExtremeAppPlayer matches the *keymapping experience* (~90%: WASD stick, shoot-on-mouse, drag-to-place buttons, per-game profiles) on the official engine. |

Honest ceiling: real FPS is limited by your GPU, the guest display refresh
you pick, and the game's own FPS cap (many shooters cap at 90/120). The
Dashboard FPS number is **measured** from the game's frame timestamps —
never a marketing number.

### Is this just a VM frontend with stock Android?

Underneath, every PC Android emulator is virtualization — MSI App Player
and BlueStacks included (they use a proprietary hypervisor + Android VM;
that closed engine can't be cloned). The difference is the layer you
touch. Stock ExtremeAppPlayer v1.0 showed you that layer (start a "device",
greet the stock Android home screen). **v1.1 hides it, MSI-style:**

- You boot into the **Extreme Game Center** home screen *inside* Android
  (a custom launcher app compiled on your PC at setup) — no stock Pixel
  launcher, and stock Google apps (Gmail/Maps/YouTube/Photos…) are hidden.
- **Boot straight into your last game** if you want — zero Android screens.
- **Quick Play tiles** on the Game Center launch a game, auto-focus and
  fit the game window to your screen, and (optionally) minimize the
  launcher to the **system tray** while you play.
- Every game gets its **own keymapping profile** (auto-created once,
  fully draggable/bindable) — exactly the MSI/BlueStacks workflow.
- **Customize it all** (Performance & Customize page): home screen on/off,
  hide-stock-apps, boot-into-game, window fit/size, accent color theme,
  plus the performance presets and per-game controls themselves.

### S-tier features + kernel driver M0 (v1.3)

- **Multi-instance manager**: create/clone/start/stop/delete extra
  Androids (ports 5556/5558…, own data) and play several games at once.
- **Gamepad**: Xbox-style controller in-game (sticks move/aim, buttons
  bind like keys — your imported .cfg gamepad binds work too).
- **Macro recorder/player** on the Keymapping page, plus an in-game
  **FPS overlay** widget and a **Rotate screen** button.
- **`driver/`**: ExtremeHypervisor M0 probe driver (real WDM C code:
  Intel VT-x/EPT and AMD-V/NPT detection + per-core VMXON trial, app
  check in Setup → Check Extreme driver). Honest roadmap to a full
  no-Hyper-V hypervisor in `driver/README.md` — M0 does not run guests
  yet; WHPX is still the fast accelerator today.

### No Hyper-V / low PCs / our own Android (v1.2)

Your call: **no Hyper-V overhead, works on low PCs, everything ours.**
The honest ladder (same physics for MSI/BlueStacks — they also sit on a
hypervisor, WHPX *is* Hyper-V's API):

| Mode | Hypervisor | Reality |
| --- | --- | --- |
| WHPX + **Memory Integrity OFF** | Hyper-V platform only | Fastest. HVCI/VBS is the tax people feel as "Hyper-V made my emulator slow" — the Setup page now checks it and tells you how to reclaim that 5–30% (reboot, security tradeoff noted) |
| WHPX + Memory Integrity ON | Hyper-V + VBS | Slower in *every* emulator (Extreme, MSI, BlueStacks) |
| **Low PC — NO hypervisor (TCG)** preset | **None** | Pure software CPU: boots anywhere, no VT/Hyper-V needed, ~15–40 FPS in light games. The only true no-hypervisor option without writing a kernel driver |
| **Our own AOSP image** | WHPX or TCG | Debloated Android built by you (`android-custom/`), imported in Performance & Customize. Recompiling AOSP needs a big Linux PC (32 GB RAM / 250 GB / hours) — this repo's cloud workspace (2 CPU / 4 GB / 19 GB) physically cannot; the script + import path are ready for a real machine |

A custom Windows hypervisor driver (MSI/BlueStacks-style, months of
kernel work + WHQL signing) can't be honestly produced in a web session,
so we don't fake it: WHPX-with-HVCI-off is the speed answer, TCG is the
zero-hypervisor answer, custom AOSP is the "everything ours" answer.

**Your keymapping file works here now:** Keymapping page →
**Import .cfg** reads BlueStacks/MSI exports (tested against a real
ParserVersion-17 file): Pan shooting mode (Ctrl toggle / P suspend),
sensitivity + separate Y-ratio, WASD Dpad, and every tap button with
its label — duplicates/scripts/gamepad alternates are reported, not hidden.

## Features (v1.3)

- 🚀 **Performance presets** — Low / Balanced / Performance / Extreme with
  auto RAM + CPU sizing for your PC, host-GPU rendering, `-netfast`
  networking (no simulated latency), boot animations and window animations off.
- 🎮 **BlueStacks-style keymapping** —
  - WASD virtual joystick, mouse aim with **shoot mode** (hold Fire / Scope
    and steer the camera), ADS toggles, hold/toggle buttons, mouse-wheel weapon switch
  - **Raw Input** mouse (no Windows pointer acceleration) with pointer lock
  - Visual drag-and-drop editor; bind any keyboard key or mouse button
  - Per-game profiles with sensible presets: **Free Fire / MAX, PUBG Mobile /
    BGMI, COD Mobile** — drag them over your in-game buttons once, then they
    auto-apply when you launch that game from ExtremeAppPlayer
  - Press **F9** any time to suspend/resume keymapping (e.g. to type chat)
- 📦 **Games & APKs** — drag-and-drop `.apk` install, app list, launch/uninstall,
  Play Store button, direct ADB access
- 📊 **Live FPS** — FPS, frame time and long-frame % from `dumpsys gfxinfo`
- 🏠 **Extreme Game Center** — custom in-Android home screen replacing the
  stock launcher, stock Google apps hidden, boot-straight-into-game,
  Quick Play tiles, tray play-mode and a Customize page (window fit,
  accent theme, shell toggles)
- 🛠 **Setup wizard** — system checks (virtualization, WHPX, RAM, disk, GPU)
  with fix hints, one-click Android download, admin DISM button for the
  Hypervisor Platform feature

## Requirements

- Windows 10 1803+ or Windows 11, **64-bit**
- CPU virtualization **enabled in BIOS/UEFI** (Intel VT-x / AMD SVM)
- **Windows Hypervisor Platform** feature enabled (Setup page can do this —
  admin + one reboot)
- 8 GB RAM minimum (16 GB recommended), ~12 GB free disk for Android + games
- Up-to-date GPU drivers (NVIDIA / AMD / Intel)

## Install (end users)

1. Download `ExtremeAppPlayer-Setup.exe` (GitHub Actions artifacts on this
   repo, or the Releases page of a tagged build) and run it — per-user
   install, no admin needed. A portable zip is published too.
2. Open **Setup & System** → run the checks → **Download & install Android**
   (one time, ~6 GB from Google's servers; a JDK is fetched only if your PC
   has no Java 17+).
3. **Dashboard → Start Android.** Pick the **Extreme** preset on the
   Performance page if your PC is strong.
4. Install your game (Play Store inside Android, or drag an `.apk` onto the
   Games & APKs page), launch it **from the Games page** so its keymapping
   profile auto-applies, then fine-tune controls on the Keymapping page.

Layout note: preset button positions are starting points — exactly like
BlueStacks first run, drag each control over the matching button in your
game and press Save.

## Build from source (Windows)

```bat
:: Dev-run from source (no build):
run_windows.bat

:: Full build: ExtremeAppPlayer.exe + Output\ExtremeAppPlayer-Setup.exe
packaging\windows\build_installer.bat
```

CI (`.github/workflows/build-windows.yml`, windows-latest) runs the unit
tests, builds with PyInstaller, smoke-launches the exe, compiles the Inno
Setup installer and uploads both artifacts on every push. Pushing a `v*`
tag also attaches them to a GitHub Release.

## How it works

```
Windows Raw Input ──► KeymapEngine ──► persistent `adb shell`
(1000 Hz mouse,        (joystick,        sendevent multitouch
 no accel)              aim, buttons)    ──► Android /dev/input/event*

ExtremeAppPlayer ──► emulator.exe -avd ExtremeAppPlayer -accel on -gpu host
                     └─ Hyper-V (WHPX) virtualizes an x86_64 Android guest
                        with a Google Play system image; frames render
                        directly on your host GPU (gfxstream).
```

- The setup exe is small on purpose: the multi-GB Android SDK/image lives in
  `%LOCALAPPDATA%\ExtremeAppPlayer\` and is fully deletable (Setup page →
  "Delete Android data").
- Input injection uses **one persistent ADB shell** writing Linux
  `sendevent` multitouch events — no process spawn per keypress.
- Everything downloaded comes from Google (`dl.google.com`,
  `developer.android.com`) or Eclipse Adoptium. No telemetry, no ads,
  no accounts.

### "An emulator in Python? Performance ki chud gayi!" 😂

Fair reaction — wrong conclusion. **Python here is the launcher, not the
emulator.** Nothing that renders a frame or executes Android code runs
in Python:

| Job | Who does it | Language |
|---|---|---|
| Guest CPU execution | Windows Hypervisor (WHPX) runs the x86_64 guest on your bare CPU | Kernel / native |
| Emulator machine (QEMU) | Google's official `emulator.exe` | C++ |
| Game rendering | gfxstream on **your** GPU (Intel/AMD/NVIDIA driver) | Native GPU |
| Keymapping input | Raw Input → Python glue → `sendevent` pipe | Python (thin) |
| UI, settings, downloads, ADB | This app | Python + Qt |

The Python layer only does button-pressing work: launch flags, window
placement, keymap math, FPS polling (measured from `gfxinfo`, never
faked). That glue costs milliseconds, not frames — at 60 FPS your frame
budget is 16.6 ms and ~all of the guest+render work happens natively
before Python even wakes up. Every PC emulator works this way: MSI and
BlueStacks are also a frontend driving a native VM underneath — nobody
renders PUBG in the UI language.

If FPS is bad on a specific PC, it's settings/hardware, not Python:
Memory Integrity (HVCI) ON, VT-x off in BIOS, TCG mode selected, 1080p
on a weak GPU, or Android data on a spinning HDD. The Setup page checks
the first two for you.

## Troubleshooting

- **"Emulator exited immediately" / acceleration errors** — virtualization is
  off in BIOS, or the Hypervisor Platform feature is missing. Setup page →
  checks show which; enable VT-x/SVM, run the admin DISM button, reboot.
- **Black screen in game, sound works** — pick *ANGLE / DirectX* graphics on
  the Performance page, restart Android, and update GPU drivers.
- **Low FPS** — Extreme preset, 720p, close browser/overlay apps, make sure
  the Windows power plan is High Performance and the game uses your discrete GPU.
- **Mouse aim feels wrong** — raise/lower sensitivity on the Keymapping page;
  enable *drag* aim mode if your game has a dedicated fire button you prefer
  tapping with a key instead of LMB.
- **Can't type chat in game** — press **F9** to suspend keymapping, type, F9 again.
- **Stuck booting** — Performance → Low preset + ANGLE graphics, then Start again.

## Project layout

```
app/
  main.py               entry point (Windows AppUserModelId, icon, filters)
  core/                 pure-Python logic (unit-tested, no Qt)
    paths.py            per-user data layout (%LOCALAPPDATA%\ExtremeAppPlayer)
    config.py           settings JSON
    performance.py      presets, launch flags, AVD tuning, guest tweaks
    sdk_manager.py      JDK + cmdline-tools + SDK packages + first-run install
    avd_manager.py      AVD create / config.ini merging
    emulator_runner.py  spawn/stop emulator.exe (logs to file)
    adb.py              ADB client + persistent shell for sendevent
    fps_monitor.py      gfxinfo framestats → FPS / frame time
    keymap.py           profile schema, storage, key/scancode mapping
    presets.py          Free Fire / PUBG / CODM starting layouts
    input_engine.py     WASD/aim/buttons → multitouch slots state machine
    raw_input_windows.py  Raw Input sink thread (mouse deltas, pointer lock)
    gaming_profile.py     hide stock apps + gaming device setup
    home_launcher.py      build Extreme Game Center home app (javac/aapt2/d8)
    _proc.py              cmd /c wrapping for SDK .bat tools on Windows
    system_check.py     Windows capability checks + DISM repair command
  ui/
    main_window.py      Dashboard / Performance / Games / Setup + wiring
    keymap_editor.py    drag-and-bind canvas + profile panel
    theme.py workers.py dark gaming theme, background-thread helpers
    win32_window.py     find/focus/fit the game window (Win32)
packaging/windows/      Inno Setup installer + build_installer.bat
.github/workflows/      test + Windows .exe build on every push
tests/                  pytest suite for the core logic
assets/                 icon.svg (master) + extreme.ico / .png renders
tools/make_icon.py      regenerate icons (python tools/make_icon.py)
docs/ORIGIN.md          where this Windows build came from (SwagPlayer Linux)
```

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -v     # core logic tests (no Windows needed)
python -m app.main             # dev-run (Windows recommended for UI/input)
```

## Disclaimer

ExtremeAppPlayer is an independent Windows project inspired by the Linux
SwagPlayer emulator. It is not affiliated with Google, BlueStacks, MSI,
Garena, Tencent/Krafton or Activision. Android, Google Play and all game
titles are trademarks of their respective owners. Performance varies by
hardware and game; FPS figures are measured live, not guaranteed.

License: MIT (see `LICENSE`) — covers this repository's code only. The
Android SDK/emulator/images are Google's, under Google's terms.

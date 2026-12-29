# Origin

ExtremeAppPlayer (this Windows project) started from the Linux emulator at
<https://swagplayer.com>, installed on Linux with:

```bash
curl -fsSL https://swagplayer.com/install.sh | bash
```

That script adds SwagPlayer's Linux package repository
(`swagplayer.com/repo/deb|rpm|arch`) and installs the `swagplayer` package
(v3.3.x): a Linux-native Android player (redroid-based Android container,
DMA-BUF display path, binderfs/uinput) distributed as `.deb` / `.rpm` /
Arch packages. There is no Windows build of it, and its Linux-specific
display/input mechanisms do not exist on Windows.

So instead of renaming the Linux binary, ExtremeAppPlayer was built for
Windows from scratch on Google's official Android Emulator
(Windows Hypervisor Platform + host-GPU gfxstream rendering) with a
BlueStacks-style keymapping layer, reusing **no** SwagPlayer binaries or
code. The name, branding and Windows implementation are new; the idea —
fast, low-latency Android gaming with proper keyboard/mouse controls —
is the same.

The original Linux project remains at <https://swagplayer.com> under its
own terms.

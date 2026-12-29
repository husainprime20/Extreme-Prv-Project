"""Turn the stock Android guest into a gaming device.

The official emulator boots a stock Android image (Pixel-style launcher,
Gmail/Maps/YouTube clutter...). MSI/BlueStacks hide all of that behind
their game shell. We do the same from the host side with best-effort ADB
commands after every boot:

* hide the stock Google apps the user will never launch from a game
  player (Play Store, Settings, Files/Phone are never touched);
* skip the immersive-fullscreen confirmation nag;
* keep the screen awake while plugged in (charging/cabled play);
* no haptic buzz on a desktop-called virtual device;
* name the device ExtremeAppPlayer instead of "Android Emulator".

Every command is best-effort: failure (e.g. a package that does not
exist in a given image) is logged and ignored.
"""
from __future__ import annotations

# Apps hidden when "Hide stock Android apps" is on. Deliberately excludes
# anything needed to install/use games: Play Store (vending), Settings,
# Files, Phone/Dialer, Chrome (some games use webviews/account flows),
# and Google Play services / framework packages.
STOCK_APPS_TO_HIDE = [
    "com.google.android.apps.maps",
    "com.google.android.gmail",
    "com.google.android.apps.photos",
    "com.google.android.apps.youtube.music",
    "com.google.android.youtube",
    "com.google.android.apps.docs",
    "com.google.android.apps.sheets",
    "com.google.android.apps.slides",
    "com.google.android.apps.drive",
    "com.google.android.apps.calendar",
    "com.google.android.deskclock",
    "com.google.android.calculator",
    "com.google.android.videos",
    "com.google.android.apps.news",
    "com.google.android.apps.wellbeing",
    "com.google.android.apps.subscriptions.red",
]

ESSENTIAL_PACKAGES = {
    "com.android.vending",           # Play Store
    "com.android.settings",
    "com.google.android.packageinstaller",
    "com.google.android.gms",
    "com.android.phone",
    "com.google.android.documentsui",
    "android",
}


def hide_stock_commands(hide: bool = True) -> list[str]:
    verb = "disable-user --user 0" if hide else "enable --user 0"
    return [f"pm {verb} {pkg}" for pkg in STOCK_APPS_TO_HIDE]


def gaming_shell_commands(device_name: str = "ExtremeAppPlayer") -> list[str]:
    return [
        # Don't show "immersive mode" confirmation when a game goes fullscreen.
        "settings put secure immersive_mode_confirmations 1",
        # Stay awake on AC power while playing.
        "settings put global stay_on_while_plugged_in 3",
        # No vibration motor on a desktop - saves nothing, annoys nobody.
        "settings put system haptic_feedback_enabled 0",
        # Friendly device name everywhere Android shows it.
        f"settings put global device_name {device_name}",
    ]


def apply_gaming_profile(adb, *, hide_stock: bool = True,
                         device_name: str = "ExtremeAppPlayer",
                         on_log=None) -> None:
    """Apply gaming tweaks + optional stock-app hiding via ADB (best-effort)."""
    commands = gaming_shell_commands(device_name) + hide_stock_commands(hide_stock)
    applied = 0
    for cmd in commands:
        try:
            adb.shell(cmd, timeout=20)
            applied += 1
        except Exception as exc:  # never fail a boot over cosmetic tweaks
            if on_log:
                on_log(f"Gaming tweak skipped ({cmd}): {exc}")
    if on_log:
        action = "hid stock apps" if hide_stock else "restored stock apps"
        on_log(f"Gaming profile applied ({applied} commands, {action}).")

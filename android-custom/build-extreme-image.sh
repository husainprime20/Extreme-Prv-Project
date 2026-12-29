#!/usr/bin/env bash
# ExtremeAppPlayer custom Android image builder (Linux PC).
#
# Builds a lean AOSP x86_64 emulator image (userdebug, rootable) that
# ExtremeAppPlayer on Windows can boot directly:
#   Performance & Customize -> "Our own Android image" -> pick ~/extreme-image
#
# REQUIREMENTS (this is a real AOSP build, there is no shortcut):
#   * 64-bit Linux (Ubuntu 22.04+ recommended), kernel with KVM (for tests)
#   * >= 32 GB RAM (16 GB absolute min, slow), >= 250 GB free SSD
#   * >= 8 CPU cores recommended; full sync+build takes 2-8 HOURS
#   * Internet access to android.googlesource.com
#
# Usage:
#   ./build-extreme-image.sh            # sync (if needed) + build + collect
#   SKIP_SYNC=1 ./build-extreme-image.sh  # rebuild only, reuse the tree
#
# Env overrides:
#   ANDROID_BRANCH   AOSP branch          (default android-14.0.0_r17)
#   WORK_DIR         checkout location    (default ~/extreme-aosp)
#   OUT_DIR          collected image      (default ~/extreme-image)
#   JOBS             parallel make jobs   (default: nproc)
set -euo pipefail

ANDROID_BRANCH="${ANDROID_BRANCH:-android-14.0.0_r17}"
WORK_DIR="${WORK_DIR:-$HOME/extreme-aosp}"
OUT_DIR="${OUT_DIR:-$HOME/extreme-image}"
JOBS="${JOBS:-$(nproc)}"
TARGET="sdk_phone64_x86_64-userdebug"

echo "== Extreme Android image build =="
echo "branch=$ANDROID_BRANCH  work=$WORK_DIR  out=$OUT_DIR  jobs=$JOBS"
df -h "$HOME" | tail -1
free -h | head -2

# --- 0. Host dependencies (Ubuntu/Debian) -----------------------------------
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y \
    git git-lfs curl wget repo \
    build-essential u-boot-tools zipdetails \
    libncurses5 libncurses-dev libssl-dev \
    bison flex gperf ccache \
    python3 python-is-python3 \
    rsync unzip xz-utils zstd \
    libxml2-utils xsltproc squashfs-tools \
    openjdk-17-jdk || true
fi

# --- 1. Fetch AOSP (skipped with SKIP_SYNC=1) --------------------------------
mkdir -p "$WORK_DIR"
cd "$WORK_DIR"
if [ -z "${SKIP_SYNC:-}" ]; then
  if [ ! -d .repo ]; then
    repo init -u https://android.googlesource.com/platform/manifest \
              -b "$ANDROID_BRANCH" --depth=1
  fi
  echo "== Syncing AOSP (this is the long part: ~200 GB) =="
  repo sync -j"$JOBS" --force-sync || repo sync -j4 --force-sync
fi

# --- 2. Extreme customizations ----------------------------------------------
# (a) Extreme props appended to the emulator product props.
EXTREME_PROP="$WORK_DIR/device/generic/goldfish/extreme.prop"
if [ -f "$EXTREME_PROP" ]; then
  echo "applying Extreme props from $EXTREME_PROP"
fi
mkdir -p "$WORK_DIR/device/generic/goldfish"
cat > "$EXTREME_PROP" <<'EOF'
# ExtremeAppPlayer custom image
ro.extreme.player=1
ro.extreme.refresh=120
persist.sys.ui.hw=true
debug.hwui.render_dirty_regions=false
EOF

# (b) Doc hook: to bake the Extreme Game Center home INTO the image
#     (instead of ExtremeAppPlayer installing it at first boot), build
#     android-home/ (repo root) as a priv-app module and add it to the
#     sdk_phone64 product packages. See android-custom/README.md.

# --- 3. Build -----------------------------------------------------------------
source build/envsetup.sh
lunch "$TARGET"
echo "== Building $TARGET with $JOBS jobs (hours, not minutes) =="
m -j"$JOBS"

# --- 4. Collect the emulator image ------------------------------------------
PRODUCT_DIR="out/target/product/emulator_x86_64"
if [ ! -d "$PRODUCT_DIR" ]; then
  PRODUCT_DIR="$(find out/target/product -maxdepth 1 -type d | head -1)"
fi
echo "== Collecting images from $PRODUCT_DIR -> $OUT_DIR =="
mkdir -p "$OUT_DIR"
for f in system.img vendor.img ramdisk.img userdata.img build.prop kernel-ranchu; do
  if [ -f "$PRODUCT_DIR/$f" ]; then
    cp -v "$PRODUCT_DIR/$f" "$OUT_DIR/"
  else
    echo "WARNING: $f not produced by this build (check the target)"
  fi
done

echo
echo "DONE. On Windows: ExtremeAppPlayer -> Performance & Customize ->"
echo "  'Our own Android image' -> Pick folder -> $OUT_DIR"
echo "Then Setup & System -> Download & install Android (registers it)."
ls -lh "$OUT_DIR"

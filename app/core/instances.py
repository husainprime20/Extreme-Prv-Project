"""Multi-instance management (BlueStacks/MSI-style).

Each instance is its own AVD + console port (5554, 5556, 5558...), so
several Androids can run at once. The *primary* instance (port 5554)
is the fully-featured one ExtremeAppPlayer drives with keymapping and
FPS tracking; extra instances boot/run/stop/clone/delete here and
users switch the primary by marking an instance active in the UI
(only one instance receives keyboard/mouse at a time - same as every
other emulator; focus decides).
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .paths import AppPaths

FIRST_PORT = 5554
MAX_PORT = 5584  # emulator console ports are even numbers 5554..5584


@dataclass
class Instance:
    name: str
    avd_name: str
    port: int = FIRST_PORT
    note: str = ""

    @property
    def serial(self) -> str:
        return f"emulator-{self.port}"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Instance":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        clean = {k: v for k, v in (data or {}).items() if k in known}
        return cls(**clean)


def sanitize_instance_name(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]+", "_", (name or "").strip()).strip("_")
    return clean or "Instance"


def avd_name_for(instance_name: str) -> str:
    clean = sanitize_instance_name(instance_name)
    if clean.lower() == "main":
        return "ExtremeAppPlayer"
    return f"Extreme_{clean}"


def default_instance() -> Instance:
    return Instance(name="Main", avd_name="ExtremeAppPlayer", port=FIRST_PORT)


@dataclass
class InstanceStore:
    path: Path
    instances: list[Instance] = field(default_factory=list)

    # -- persistence --------------------------------------------------------
    @classmethod
    def load(cls, root: Path) -> "InstanceStore":
        path = Path(root) / "instances.json"
        store = cls(path=path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            store.instances = [Instance.from_dict(d) for d in data.get("instances") or []]
        except (OSError, ValueError, TypeError):
            store.instances = []
        if not store.instances:
            store.instances = [default_instance()]
            store.save()
        return store

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(
            {"instances": [i.to_dict() for i in self.instances]}, indent=1),
            encoding="utf-8")
        tmp.replace(self.path)

    # -- queries --------------------------------------------------------------
    def get(self, name: str) -> Instance | None:
        for inst in self.instances:
            if inst.name == name:
                return inst
        return None

    def primary(self) -> Instance:
        """The instance at FIRST_PORT is the primary (full-featured) one."""
        for inst in self.instances:
            if inst.port == FIRST_PORT:
                return inst
        return self.instances[0] if self.instances else default_instance()

    def allocate_port(self) -> int:
        used = {i.port for i in self.instances}
        port = FIRST_PORT
        while port <= MAX_PORT:
            if port not in used:
                return port
            port += 2
        raise RuntimeError("No free emulator ports (5554-5584) left")

    def allocate_name(self, desired: str) -> str:
        base = sanitize_instance_name(desired) or "Instance"
        name = base
        counter = 2
        while self.get(name) is not None:
            name = f"{base}{counter}"
            counter += 1
        return name

    # -- mutations ------------------------------------------------------------
    def add(self, name: str, note: str = "") -> Instance:
        inst = Instance(name=self.allocate_name(name),
                        avd_name=avd_name_for(name),
                        port=self.allocate_port(), note=note)
        # avd_name must also be unique
        existing_avds = {i.avd_name for i in self.instances}
        base = inst.avd_name
        suffix = 2
        while inst.avd_name in existing_avds:
            inst.avd_name = f"{base}_{suffix}"
            suffix += 1
        self.instances.append(inst)
        self.save()
        return inst

    def remove(self, name: str) -> Instance | None:
        inst = self.get(name)
        if inst is not None and len(self.instances) > 1:
            self.instances.remove(inst)
            self.save()
        return inst


def clone_avd(paths: AppPaths, src_avd_name: str, dst_avd_name: str,
              on_log=None) -> None:
    """Copy an AVD folder (new userdata included) under a new name."""
    src_dir = paths.avd_home / f"{src_avd_name}.avd"
    dst_dir = paths.avd_home / f"{dst_avd_name}.avd"
    if not src_dir.is_dir():
        raise RuntimeError(f"Source AVD not found: {src_dir}")
    if dst_dir.exists():
        shutil.rmtree(dst_dir, ignore_errors=True)

    def _ignore(_dir: str, names: list[str]) -> list[str]:
        # Snapshots/locks/caches are per-boot junk; userdata carries over.
        return [n for n in names if n in ("snapshots", "cache.img.lock",
                                          "hardware-qemu.ini.lock", "userdata-qemu.img.lock")]

    shutil.copytree(src_dir, dst_dir, ignore=_ignore)
    # Rewrite absolute paths inside the .ini and any config path values.
    ini_path = paths.avd_home / f"{dst_avd_name}.ini"
    ini_text = (
        "avd.ini.encoding=UTF-8\n"
        f"path={dst_dir}\n"
        f"path.rel=avd/{dst_avd_name}.avd\n"
        "target=android-35\n"
    )
    ini_path.write_text(ini_text, encoding="utf-8")
    cfg_path = dst_dir / "config.ini"
    if cfg_path.is_file():
        text = cfg_path.read_text(encoding="utf-8", errors="ignore")
        text = text.replace(str(src_dir), str(dst_dir))
        text = text.replace(src_avd_name, dst_avd_name)
        cfg_path.write_text(text, encoding="utf-8")
    if on_log:
        on_log(f"Cloned AVD {src_avd_name} -> {dst_avd_name}")


def delete_avd(paths: AppPaths, avd_name: str) -> None:
    folder = paths.avd_home / f"{avd_name}.avd"
    if folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)
    ini = paths.avd_home / f"{avd_name}.ini"
    if ini.is_file():
        ini.unlink(missing_ok=True)

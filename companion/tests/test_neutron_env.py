"""Unit tests for Linux + Neutron environment discovery and path translation."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

COMPANION_DIR = Path(__file__).resolve().parent.parent
if str(COMPANION_DIR) not in sys.path:
    sys.path.insert(0, str(COMPANION_DIR))

import neutron_env  # noqa: E402


class NeutronEnvTests(unittest.TestCase):
    def _build_fake_prefix(self, root: Path, *, user: str = "paulo", symlink_docs_to: Path | None = None) -> Path:
        prefix = root / "Neutron-Prefixes" / "Adobe"
        user_dir = prefix / "drive_c" / "users" / user
        user_dir.mkdir(parents=True)
        if symlink_docs_to is not None:
            symlink_docs_to.mkdir(parents=True, exist_ok=True)
            (user_dir / "Documents").symlink_to(symlink_docs_to)
        else:
            (user_dir / "Documents").mkdir(parents=True)
        (user_dir / "AppData" / "Roaming").mkdir(parents=True)
        install = prefix / "drive_c" / "Program Files" / "Adobe" / "Adobe Premiere Pro 2027" / "Settings" / "EveScripts"
        install.mkdir(parents=True)
        return prefix

    def test_find_neutron_prefix_from_collider_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            prefix = self._build_fake_prefix(home)
            cfg = home / ".config" / "collider" / "config.json"
            cfg.parent.mkdir(parents=True)
            cfg.write_text(json.dumps({"selected_prefix": str(prefix)}), encoding="utf-8")

            with mock.patch.object(neutron_env, "IS_WINDOWS", False):
                found = neutron_env.find_neutron_prefix(home=home, env={"USER": "paulo"})
            self.assertEqual(found, prefix)

    def test_find_neutron_prefix_env_override_wins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            default_prefix = self._build_fake_prefix(home)
            alt_prefix = home / "custom-prefix"
            (alt_prefix / "drive_c" / "users" / "paulo").mkdir(parents=True)
            self.assertNotEqual(default_prefix, alt_prefix)

            with mock.patch.object(neutron_env, "IS_WINDOWS", False):
                found = neutron_env.find_neutron_prefix(
                    home=home,
                    env={"FX_PALETTE_NEUTRON_PREFIX": str(alt_prefix), "USER": "paulo"},
                )
            self.assertEqual(found, alt_prefix)

    def test_linux_to_wine_path_maps_symlinked_documents_to_c_drive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            docs_real = home / "Documentos"
            prefix = self._build_fake_prefix(home, user="paulo", symlink_docs_to=docs_real)
            prfpset = docs_real / "Adobe" / "Premiere Pro" / "27.0" / "Profile-paulo" / "Effect Presets and Custom Items.prfpset"
            prfpset.parent.mkdir(parents=True)
            prfpset.write_text("<PremiereData/>", encoding="utf-8")

            with mock.patch.object(neutron_env, "IS_WINDOWS", False):
                wine_path = neutron_env.linux_to_wine_path(prfpset, prefix=prefix, env={"USER": "paulo"})
            self.assertEqual(
                wine_path,
                r"C:\users\paulo\Documents\Adobe\Premiere Pro\27.0\Profile-paulo\Effect Presets and Custom Items.prfpset",
            )

    def test_linux_to_wine_path_maps_drive_c_and_z_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            prefix = self._build_fake_prefix(home, user="paulo")
            inside = prefix / "drive_c" / "users" / "paulo" / "AppData" / "Roaming" / "Adobe" / "test.json"
            outside = home / "outside" / "clip.mp4"

            with mock.patch.object(neutron_env, "IS_WINDOWS", False):
                self.assertEqual(
                    neutron_env.linux_to_wine_path(inside, prefix=prefix, env={"USER": "paulo"}),
                    r"C:\users\paulo\AppData\Roaming\Adobe\test.json",
                )
                self.assertTrue(
                    neutron_env.linux_to_wine_path(outside, prefix=prefix, env={"USER": "paulo"}).startswith("Z:\\")
                )

    def test_wine_to_linux_path_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            prefix = self._build_fake_prefix(home, user="paulo")
            with mock.patch.object(neutron_env, "IS_WINDOWS", False):
                resolved = neutron_env.wine_to_linux_path(r"C:\users\paulo\Documents\foo.prfpset", prefix=prefix)
                self.assertEqual(resolved, prefix / "drive_c" / "users" / "paulo" / "Documents" / "foo.prfpset")
                self.assertEqual(neutron_env.wine_to_linux_path(r"Z:\tmp\demo.mp4", prefix=prefix), Path("/tmp/demo.mp4"))

    def test_settings_file_path_linux_vs_windows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch.object(neutron_env, "IS_WINDOWS", False):
                linux_path = neutron_env.settings_file_path(home=home, env={})
                self.assertEqual(linux_path, home / ".config" / "FX.palette" / "settings.json")
            with mock.patch.object(neutron_env, "IS_WINDOWS", True):
                win_path = neutron_env.settings_file_path(home=home, env={"APPDATA": "/fake/appdata"})
                self.assertEqual(
                    win_path,
                    Path("/fake/appdata") / "Adobe" / "CEP" / "extensions" / "EffectPalette" / "settings.json",
                )

    def test_premiere_install_roots_and_wayland_app_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            prefix = self._build_fake_prefix(home, user="paulo")
            desktop = home / ".local" / "share" / "applications" / "neutron-premiere-adobe.desktop"
            desktop.parent.mkdir(parents=True)
            desktop.write_text(
                "[Desktop Entry]\n"
                "Exec=env NEUTRON_WAYLAND_APP_ID=neutron-premiere-adobe neutron launch premiere\n"
                "StartupWMClass=neutron-premiere-adobe\n",
                encoding="utf-8",
            )
            with mock.patch.object(neutron_env, "IS_WINDOWS", False):
                installs = neutron_env.premiere_install_roots(prefix=prefix)
                self.assertEqual(len(installs), 1)
                self.assertEqual(installs[0].name, "Adobe Premiere Pro 2027")
                self.assertEqual(
                    neutron_env.premiere_wayland_app_ids(home=home, env={}),
                    ("neutron-premiere-adobe",),
                )


if __name__ == "__main__":
    unittest.main()

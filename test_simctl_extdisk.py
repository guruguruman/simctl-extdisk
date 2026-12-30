"""Offline tests. No simulator commands are sent to live devices."""

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

loader = SourceFileLoader("cli", str(Path(__file__).with_name("simctl-extdisk")))
cli = module_from_spec(spec_from_loader("cli", loader))
loader.exec_module(cli)
VOLUME = "7896BD38-C876-42BA-9947-1211E6DD61A3"
DEVICE = "DCDE6299-0662-4963-84FD-B7BE7561FB55"


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.mount = self.home / "My External Drive"
        self.mount.mkdir()
        self.folder = self.mount / cli.DEFAULT_RELATIVE
        self.folder.mkdir(parents=True)
        local = patch.multiple(cli, CONFIG=self.home / "etc/config.json", BIN=self.home / "bin/simctl-extdisk")
        local.start()
        self.addCleanup(local.stop)

    def test_android_registration(self):
        with patch.object(cli, "volume_info", return_value=(self.mount, VOLUME)):
            cli.android(["setup", str(self.mount)])
            self.assertFalse(cli.CONFIG.exists())
            path = cli.CONFIG.with_name("android.json")
            self.assertEqual(cli.target(path), self.mount / "dev/runtime/android-avd")
            with self.assertRaises(cli.Error):
                cli.android(["setup", str(self.mount), "--relative", "other"])
        with patch.object(cli, "volume_info", return_value=(self.mount, DEVICE)):
            with self.assertRaises(cli.Error):
                cli.android(["list"])

    def test_android_boot(self):
        data = self.folder / "QA.avd"
        data.mkdir()
        (data / "config.ini").touch()
        ini = self.folder / "QA.ini"
        ini.write_text(f"path={data}")
        with patch.object(cli, "target", return_value=self.folder), patch.object(cli.os, "execve") as run:
            cli.android(["boot", "QA", "--headless"])
            _, argv, env = run.call_args.args
            self.assertEqual(argv[1:], ["-avd", "QA", "-no-window", "-no-audio"])
            self.assertEqual(env["ANDROID_AVD_HOME"], str(self.folder))
            ini.write_text(f"path={self.home}/Other.avd")
            for args in [["boot", "QA"], ["boot", "../QA"], ["boot", "QA", "-wipe-data"],
                         ["boot", "Missing"], ["create", "QA", "system-images;a;b;c"]]:
                with self.assertRaises(cli.Error):
                    cli.android(args)
            run.assert_called_once()

    def test_android_create(self):
        with patch.object(cli, "target", return_value=self.folder), patch.object(cli.subprocess, "run") as run:
            with self.assertRaises(cli.Error):
                cli.android(["create", "../QA", "system-images;a;b;c"])
            run.assert_not_called()
            with self.assertRaises(cli.Error):
                cli.android(["create", "QA", "system-images;a;b;c"])
            self.assertEqual(run.call_args.args[0][-2:], ["-p", str(self.folder / "QA.avd")])
            self.assertEqual(run.call_args.kwargs["env"]["ANDROID_AVD_HOME"], str(self.folder))

    def test_migration_and_reinstallation(self):
        cli.BIN.parent.mkdir()
        cli.BIN.write_bytes(b"old")
        (self.folder / "device_set.plist").touch()
        with patch.object(cli, "volume_info", return_value=(self.mount, VOLUME)):
            with self.assertRaises(cli.Error):
                cli.setup([str(self.mount)])
            with self.assertRaises(cli.Error):
                cli.setup([str(self.mount), "--replace"])
            self.assertEqual(cli.BIN.read_bytes(), b"old")
            cli.setup([str(self.mount), "--replace", "--adopt"])
            cli.setup([str(self.mount)])
            self.assertEqual(cli.target(), self.folder)
        self.assertEqual((cli.CONFIG.parent / "previous-command").read_bytes(), b"old")
        self.assertEqual(cli.BIN.read_bytes(), Path(cli.__file__).read_bytes())
        self.assertEqual(cli.CONFIG.stat().st_mode & 0o777, 0o600)
        self.assertEqual(cli.BIN.stat().st_mode & 0o777, 0o700)

    def test_missing_disk_wrong_uuid_and_missing_directory(self):
        with patch.object(cli, "volume_info", return_value=(self.mount, VOLUME)):
            cli.setup([str(self.mount)])
        with patch.object(cli, "volume_info", return_value=(self.mount, DEVICE)):
            with self.assertRaises(cli.Error):
                cli.target()
        with patch.object(cli.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaises(cli.Error):
                cli.target()
        self.folder.rmdir()
        with patch.object(cli, "volume_info", return_value=(self.mount, VOLUME)):
            with self.assertRaises(cli.Error):
                cli.target()
        self.assertFalse(self.folder.exists())

    def test_only_writable_external_apfs(self):
        info = dict(Internal=False, FilesystemType="apfs", Writable=True,
                    MountPoint=str(self.mount), VolumeUUID=VOLUME)
        with patch.object(Path, "is_mount", return_value=True), patch.object(cli.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, plistlib.dumps(info))
            self.assertEqual(cli.volume_info(VOLUME), (self.mount, VOLUME))
            for change in ({"Internal": True}, {"FilesystemType": "exfat"}, {"Writable": False}, {"MountPoint": ""}):
                run.return_value = subprocess.CompletedProcess([], 0, plistlib.dumps({**info, **change}))
                with self.assertRaises(cli.Error):
                    cli.volume_info(VOLUME)

    def test_path_escape_and_links(self):
        (self.mount / "linked").symlink_to(self.home)
        for name in ["", ".", "a/../internal", "x//y", "/tmp", "linked/nested"]:
            with self.assertRaises(cli.Error):
                cli.device_directory(self.mount, name, create=True)
        self.assertFalse((self.home / "nested").exists())
        (self.folder / DEVICE).mkdir()
        (self.folder / DEVICE / "data").symlink_to(self.home)
        with self.assertRaises(cli.Error):
            cli.device_directory(self.mount, cli.DEFAULT_RELATIVE)

    def test_refuse_unsafe_arguments_without_starting_simctl(self):
        with patch.object(cli, "target") as get, patch.object(cli.os, "execv") as execute:
            for args in [["--set", "/tmp", "list"], ["list", "--set=/tmp"], ["list", "--profiles", "/tmp"],
                         ["runtime", "delete", "all"], ["delete", "unavailable"], ["erase", "all"],
                         ["erase", "booted"], ["delete", DEVICE, DEVICE], ["delete", "QA"]]:
                with self.subTest(args=args), self.assertRaises(cli.Error):
                    cli.main(args)
            get.assert_not_called()
            execute.assert_not_called()

    def test_preserve_native_argv_and_output(self):
        with patch.object(cli, "target", return_value=self.folder), patch.object(cli.os, "execv") as execute:
            for args in [["list", "devices", "-j"], ["create", "QA \u2605 $HOME", "iPhone 17"],
                         ["bootstatus", DEVICE, "-b"], ["spawn", DEVICE, "echo", "hello world"]]:
                cli.main(args)
                execute.assert_called_with(cli.XCRUN, [cli.XCRUN, "simctl", "--set", str(self.folder), *args])

    def test_destructive_commands_require_external_membership(self):
        data = self.folder / DEVICE / "data"
        data.mkdir(parents=True)
        device = dict(udid=DEVICE, state="Shutdown", dataPath=str(data))
        with patch.object(cli, "target", return_value=self.folder), patch.object(cli.os, "execv") as execute, \
                patch.object(cli.subprocess, "run") as run:
            def inventory():
                run.return_value = subprocess.CompletedProcess([], 0, json.dumps({"devices": {"iOS": [device]}}))
            inventory()
            with self.assertRaises(cli.Error):
                cli.main(["delete", VOLUME])
            execute.assert_not_called()
            cli.main(["erase", DEVICE])
            execute.assert_called_once()
            device["dataPath"] = str(self.home)
            inventory()
            with self.assertRaises(cli.Error):
                cli.main(["delete", DEVICE])
            execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()

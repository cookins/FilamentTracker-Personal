"""Exercise the per-user Run entry without touching the host registry."""

import sys
import types
import unittest
from unittest.mock import patch

# Only the window API is needed to import app.py; no GUI is started by these tests.
webview = types.ModuleType("webview")
webview.OPEN_DIALOG = 1
webview.SAVE_DIALOG = 2
webview.FOLDER_DIALOG = 3
sys.modules.setdefault("webview", webview)

import app  # noqa: E402


class Key:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeRegistry(types.ModuleType):
    HKEY_CURRENT_USER = 1
    KEY_QUERY_VALUE = 1
    KEY_SET_VALUE = 2
    REG_SZ = 1

    def __init__(self):
        super().__init__("winreg")
        self.values = {}

    def OpenKey(self, hive, path, *args):
        if not self.values:
            raise FileNotFoundError
        return Key()

    def CreateKeyEx(self, *args):
        return Key()

    def QueryValueEx(self, key, name):
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        del self.values[name]


class AutostartTest(unittest.TestCase):
    def setUp(self):
        self.registry = FakeRegistry()
        self.patches = [
            patch.object(app.sys, "platform", "win32"),
            patch.dict(sys.modules, {"winreg": self.registry}),
        ]
        for item in self.patches:
            item.start()
        self.addCleanup(lambda: [item.stop() for item in reversed(self.patches)])

    def test_enable_disable_and_moved_executable(self):
        self.assertFalse(app.autostart_enabled())
        with patch.object(app.sys, "frozen", True, create=True), \
             patch.object(app.sys, "executable", r"C:\My Files\Tracker.exe"):
            app.set_autostart(True)
            self.assertEqual(self.registry.values[app.RUN_NAME],
                             '"C:\\My Files\\Tracker.exe" --minimized')
            self.assertTrue(app.autostart_enabled())
            with patch.object(self.registry, "SetValueEx", return_value=None):
                self.registry.values[app.RUN_NAME] = "not the saved command"
                with self.assertRaisesRegex(OSError, "did not save"):
                    app.set_autostart(True)
        with patch.object(app.sys, "frozen", True, create=True), \
             patch.object(app.sys, "executable", r"D:\Tracker.exe"):
            self.assertFalse(app.autostart_enabled())
            app.set_autostart(False)
            self.assertNotIn(app.RUN_NAME, self.registry.values)


if __name__ == "__main__":
    unittest.main()

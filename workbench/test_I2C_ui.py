import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import EasyMCP2221.exceptions
except ModuleNotFoundError:
    package = types.ModuleType("EasyMCP2221")
    package.__path__ = []
    exceptions = types.ModuleType("EasyMCP2221.exceptions")

    class NotAckError(Exception):
        pass

    class TimeoutError(Exception):
        pass

    class LowSCLError(Exception):
        pass

    class LowSDAError(Exception):
        pass

    exceptions.NotAckError = NotAckError
    exceptions.TimeoutError = TimeoutError
    exceptions.LowSCLError = LowSCLError
    exceptions.LowSDAError = LowSDAError
    package.exceptions = exceptions
    sys.modules["EasyMCP2221"] = package
    sys.modules["EasyMCP2221.exceptions"] = exceptions

import tkinter as tk

from I2C_terminal_frame import I2C_terminal_frame
from I2Cscan_window import I2Cscan_window
from EasyMCP2221.exceptions import NotAckError


class FakeDevice:
    def __init__(self):
        self.calls = []
        self.scanned_addresses = []

    def I2C_speed(self, speed):
        self.calls.append(("speed", speed))

    def I2C_write(self, address, data, kind="regular"):
        self.calls.append(("write", address, data, kind))

    def I2C_read(self, address, size=1, kind="regular"):
        self.calls.append(("read", address, size, kind))
        self.scanned_addresses.append(address)
        if address == 0x50:
            return b"\x2A"[:size]
        raise NotAckError("No response")


class I2CUserInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except tk.TclError as error:
            raise unittest.SkipTest(f"Tk display is unavailable: {error}")

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def test_dragging_fields_divider_resizes_both_editors(self):
        window = tk.Toplevel(self.root)
        window.geometry("1200x1100")
        frame = I2C_terminal_frame(window, FakeDevice())
        frame.pack(fill=tk.BOTH, expand=True)
        self.root.update()

        before = (frame.write_fields_text.winfo_height(), frame.write_values_text.winfo_height())
        x, y = frame.fields_panes.sash_coord(0)
        frame.fields_panes.event_generate("<ButtonPress-1>", x=x + 5, y=y + 3)
        frame.fields_panes.event_generate("<B1-Motion>", x=x + 5, y=y + 83)
        frame.fields_panes.event_generate("<ButtonRelease-1>", x=x + 5, y=y + 83)
        self.root.update()

        self.assertGreater(frame.write_fields_text.winfo_height(), before[0])
        self.assertGreater(frame.write_values_text.winfo_height(), before[1])
        self.assertTrue(frame.results.winfo_ismapped())
        window.destroy()

    def test_create_and_remove_profiles_preserves_file(self):
        frame = I2C_terminal_frame(self.root, FakeDevice())
        with tempfile.TemporaryDirectory(dir=".") as directory:
            path = Path(directory) / "profile.json"
            path.write_text("original", encoding="utf-8")
            frame.profile_paths[0] = str(path)
            frame.new_profile()
            self.assertEqual(frame.profile_combo.current(), 1)
            self.assertEqual(frame.profile_name.get(), "New Profile 1")
            self.assertIsNone(frame.profile_paths[1])
            frame.remove_profile()
            self.assertEqual(frame.profile_combo.current(), 0)
            self.assertEqual(frame.profile_paths, [str(path)])
            frame.remove_profile()
            self.assertEqual(path.read_text(encoding="utf-8"), "original")
            self.assertEqual(frame.profile_paths, [None])
            self.assertEqual(frame.profile_name.get(), "Default")
        frame.destroy()

    def test_profile_actions_respect_unsaved_cancel(self):
        frame = I2C_terminal_frame(self.root, FakeDevice())
        frame.profile_name.set("Unsaved")
        with patch("I2C_terminal_frame.askyesnocancel", return_value=None):
            frame.new_profile()
            frame.remove_profile()
        self.assertEqual(len(frame.profiles), 1)
        self.assertEqual(frame.profile_name.get(), "Unsaved")
        self.assertTrue(frame.dirty)
        frame.destroy()

    def test_terminal_sends_register_read_and_shows_scaled_field(self):
        device = FakeDevice()
        frame = I2C_terminal_frame(self.root, device)
        frame.mode.set("register")
        frame.operation.set("read")
        frame.register.set("0x10")
        frame.register_width.set("1")
        frame.read_length.set("1")
        frame.read_fields_text.delete("1.0", tk.END)
        frame.read_fields_text.insert("1.0", '{"name":"status","register":"0x10","bits":8,"unit":"flags"}')
        self.root.update()
        self.assertIn('"status"', frame.read_fields_text.get("1.0", tk.END))
        frame.update_read_field()
        self.assertEqual(frame.read_field_rows[0]["name"], "status")

        frame.execute_click()

        self.assertEqual(device.calls, [
            ("speed", 100_000),
            ("write", 0x50, b"\x10", "nonstop"),
            ("read", 0x50, 1, "restart"),
        ])
        values = frame.results.item(frame.results.get_children()[0], "values")
        self.assertEqual(values[:3], ("status", "42", "42 flags"))
        self.assertIn('"register":"0x10"', values[3])
        self.assertEqual(len(frame.history), 1)
        frame.destroy()

    def test_default_read_row_and_register_controls_follow_mode_and_persist(self):
        frame = I2C_terminal_frame(self.root, FakeDevice())
        self.assertEqual(len(frame.read_field_rows), 1)
        self.assertTrue(frame.register_entry.instate(("disabled",)))

        frame.mode.set("register")
        self.root.update()
        self.assertTrue(frame.register_entry.instate(("!disabled",)))
        frame.register.set("0x10")
        frame.read_length.set("2")
        frame.read_fields_text.delete("1.0", tk.END)
        frame.read_fields_text.insert("1.0", '{"name":"flags","register":"0x11","bits":4,"signed":false,"scale":1,"offset":0,"endian":"big","unit":"bits"}')
        self.root.update()
        frame.update_read_field()
        self.assertIn("register", frame.read_field_rows[0])

        frame.command_combo.current(1)
        frame._command_selected()
        frame.command_combo.current(0)
        frame._command_selected()
        saved = frame.profiles[frame.profile_index]["commands"][0]["read_fields"]
        self.assertEqual(saved[0]["register"], 0x11)
        self.assertEqual(saved[0]["bits"], 4)
        self.assertEqual(frame.read_field_rows[0]["name"], "flags")
        frame.destroy()

    def test_read_field_rows_can_be_added_and_removed(self):
        frame = I2C_terminal_frame(self.root, FakeDevice())
        frame.read_length.set("2")
        frame.new_read_field()
        frame.read_fields_text.delete("1.0", tk.END)
        frame.read_fields_text.insert("1.0", '{"name":"second","byte_offset":1,"bits":8,"signed":false,"scale":1,"offset":0,"endian":"big","unit":""}')
        self.root.update()

        frame.add_read_field()

        self.assertEqual([field["name"] for field in frame.read_field_rows], ["Value", "second"])
        self.assertEqual(len(frame.results.get_children()), 2)
        frame.remove_read_field()
        self.assertEqual([field["name"] for field in frame.read_field_rows], ["Value"])
        frame.destroy()

    def test_scan_skips_reserved_addresses_and_returns_found_address_on_ui_thread(self):
        device = FakeDevice()
        selected = []
        window = I2Cscan_window(self.root, device, selected.append)
        deadline = time.monotonic() + 5
        while not window.scan_finished and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)

        self.assertTrue(window.scan_finished)
        self.assertEqual(device.scanned_addresses, list(range(0x08, 0x78)))
        window.device_list.selection_set(0)
        window.select_address()
        self.assertEqual(selected, [0x50])
        self.root.update()

    def test_scan_error_notifies_app_when_worker_finishes(self):
        class DisconnectedDevice:
            def I2C_speed(self, speed):
                raise OSError("USB device disconnected")

        finished = []
        with patch("I2Cscan_window.showerror"):
            window = I2Cscan_window(
                self.root,
                DisconnectedDevice(),
                on_scan_finished=lambda: finished.append(True),
            )
            deadline = time.monotonic() + 5
            while not window.scan_finished and time.monotonic() < deadline:
                self.root.update()
                time.sleep(0.01)

        self.assertTrue(window.scan_finished)
        self.assertEqual(finished, [True])
        window.destroy()


if __name__ == "__main__":
    unittest.main()
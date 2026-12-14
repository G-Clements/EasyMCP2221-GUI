import sys
import types
import unittest
from unittest.mock import patch

try:
    import EasyMCP2221
except ModuleNotFoundError:
    package = types.ModuleType("EasyMCP2221")
    package.__path__ = []
    package.Device = object
    exceptions = types.ModuleType("EasyMCP2221.exceptions")
    constants = types.ModuleType("EasyMCP2221.Constants")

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
    sys.modules["EasyMCP2221.Constants"] = constants
    import EasyMCP2221

try:
    import EasyMCP2221.Constants
except ModuleNotFoundError:
    constants = types.ModuleType("EasyMCP2221.Constants")
    sys.modules["EasyMCP2221.Constants"] = constants
    EasyMCP2221.Constants = constants

if not hasattr(EasyMCP2221, "Device"):
    EasyMCP2221.Device = object

try:
    import serial
except ModuleNotFoundError:
    serial = types.ModuleType("serial")
    serial.tools = types.ModuleType("serial.tools")
    serial.tools.list_ports = types.ModuleType("serial.tools.list_ports")
    serial.tools.list_ports.comports = lambda: []
    sys.modules["serial"] = serial
    sys.modules["serial.tools"] = serial.tools
    sys.modules["serial.tools.list_ports"] = serial.tools.list_ports

from App import App, DeviceProxy


class FakeDevice:
    def __init__(self, flash_info=None, read_error=None, reset_error=None):
        self.flash_info = flash_info or {"device": id(self)}
        self.read_error = read_error
        self.reset_error = reset_error
        self.reset_calls = 0
        self.close_calls = 0
        self.gpio_read_calls = 0

    def read_flash_info(self):
        if self.read_error:
            raise self.read_error
        return self.flash_info

    def reset(self):
        self.reset_calls += 1
        if self.reset_error:
            raise self.reset_error

    def close(self):
        self.close_calls += 1

    def GPIO_read(self):
        self.gpio_read_calls += 1
        if self.read_error:
            raise self.read_error
        return [0, 0, 0, 0]

    def ADC_read(self):
        return [0, 0, 0]

    def IOC_read(self):
        return 0


class AppHarness:
    def __init__(self):
        self.mcp = DeviceProxy()
        self._read_after_id = None
        self._recovering = False
        self.startup_cancelled = False
        self.reading_period = 100
        self.i2c_scanning = False
        self.after_calls = []
        self.cancelled_after = []
        self.destroyed = False
        self.flash_info = None
        self.connect = lambda startup=False: App.connect(self, startup)
        self.read_mcp_loop = lambda *args: App.read_mcp_loop(self, *args)
        self._recover_connection = lambda error: App._recover_connection(self, error)
        self._schedule_read_loop = lambda: App._schedule_read_loop(self)
        self._cancel_scheduled_read = lambda: App._cancel_scheduled_read(self)

    def _apply_flash_info(self, flash_info):
        self.flash_info = flash_info

    def after(self, delay, callback):
        self.after_calls.append((delay, callback))
        return f"after-{len(self.after_calls)}"

    def after_cancel(self, after_id):
        self.cancelled_after.append(after_id)

    def destroy(self):
        self.destroyed = True


class ConnectionRecoveryTests(unittest.TestCase):
    def test_startup_retries_missing_device_then_resets_once(self):
        app = AppHarness()
        device = FakeDevice()
        with patch("App.EasyMCP2221.Device", side_effect=[OSError("not found"), device]) as open_device, \
             patch("App.askretrycancel", return_value=True) as prompt:
            self.assertTrue(App.connect(app, startup=True))

        self.assertEqual(open_device.call_count, 2)
        self.assertEqual(prompt.call_count, 1)
        self.assertEqual(device.reset_calls, 1)
        self.assertIs(app.mcp._device, device)
        self.assertEqual(app.flash_info, device.flash_info)

    def test_startup_cancel_quits_without_a_live_device(self):
        app = AppHarness()
        with patch("App.EasyMCP2221.Device", side_effect=OSError("not found")), \
             patch("App.askretrycancel", return_value=False) as prompt:
            self.assertFalse(App.connect(app, startup=True))

        prompt.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, "not connected"):
            app.mcp.GPIO_read()

    def test_startup_reset_failure_retries_before_opening_main_window(self):
        app = AppHarness()
        failed_device = FakeDevice(reset_error=OSError("reset failed"))
        connected_device = FakeDevice()
        with patch("App.EasyMCP2221.Device", side_effect=[failed_device, connected_device]), \
             patch("App.askretrycancel", return_value=True) as prompt:
            self.assertTrue(App.connect(app, startup=True))

        self.assertEqual(prompt.call_count, 1)
        self.assertEqual(failed_device.reset_calls, 1)
        self.assertEqual(failed_device.close_calls, 1)
        self.assertEqual(connected_device.reset_calls, 1)
        self.assertIs(app.mcp._device, connected_device)

    def test_reconnect_retries_and_closes_old_and_failed_handles(self):
        app = AppHarness()
        old_device = FakeDevice()
        failed_device = FakeDevice(read_error=OSError("disconnected"))
        new_device = FakeDevice(flash_info={"device": "reconnected"})
        app.mcp.set_device(old_device)
        proxy_reference = app.mcp
        with patch("App.EasyMCP2221.Device", side_effect=[failed_device, new_device]) as open_device, \
             patch("App.askretrycancel", return_value=True) as prompt:
            self.assertTrue(App.connect(app))

        self.assertEqual(open_device.call_count, 2)
        self.assertEqual(prompt.call_count, 1)
        self.assertEqual(old_device.close_calls, 1)
        self.assertEqual(failed_device.close_calls, 1)
        self.assertIs(app.mcp, proxy_reference)
        self.assertIs(proxy_reference._device, new_device)
        self.assertEqual(app.flash_info, {"device": "reconnected"})

    def test_repeated_connection_failures_can_be_cancelled(self):
        app = AppHarness()
        with patch("App.EasyMCP2221.Device", side_effect=[OSError("one"), OSError("two")]) as open_device, \
             patch("App.askretrycancel", side_effect=[True, False]) as prompt:
            self.assertFalse(App.connect(app))

        self.assertEqual(open_device.call_count, 2)
        self.assertEqual(prompt.call_count, 2)

    def test_poll_failure_reconnects_and_resumes_once_without_replaying_read(self):
        app = AppHarness()
        old_device = FakeDevice(read_error=OSError("disconnected"))
        new_device = FakeDevice()
        app.mcp.set_device(old_device)
        app.sts = {
            "in": [types.SimpleNamespace(set=lambda value: None) for _ in range(4)],
            "adc": [types.SimpleNamespace(set=lambda value: None) for _ in range(3)],
            "int": types.SimpleNamespace(set=lambda value: None),
        }
        with patch("App.EasyMCP2221.Device", return_value=new_device):
            self.assertIsNone(App.read_mcp_loop(app))

        self.assertEqual(old_device.gpio_read_calls, 1)
        self.assertEqual(new_device.gpio_read_calls, 0)
        self.assertEqual(old_device.close_calls, 1)
        self.assertIs(app.mcp._device, new_device)
        self.assertEqual(len(app.after_calls), 1)

    def test_reset_failure_recovers_without_replaying_reset(self):
        app = AppHarness()
        old_device = FakeDevice(reset_error=OSError("disconnected"))
        new_device = FakeDevice()
        app.mcp.set_device(old_device)
        app._read_after_id = "pending-read"
        with patch("App.EasyMCP2221.Device", return_value=new_device):
            App.reset_click(app)

        self.assertEqual(old_device.reset_calls, 1)
        self.assertEqual(new_device.reset_calls, 0)
        self.assertEqual(old_device.close_calls, 1)
        self.assertEqual(app.cancelled_after, ["pending-read"])
        self.assertEqual(len(app.after_calls), 1)
        self.assertIs(app.mcp._device, new_device)

    def test_runtime_cancel_destroys_app_and_does_not_restart_polling(self):
        app = AppHarness()
        app.mcp.set_device(FakeDevice(read_error=OSError("disconnected")))
        with patch("App.EasyMCP2221.Device", side_effect=OSError("still missing")), \
             patch("App.askretrycancel", return_value=False):
            self.assertIsNone(App.read_mcp_loop(app))

        self.assertTrue(app.destroyed)
        self.assertEqual(app.after_calls, [])


if __name__ == "__main__":
    unittest.main()
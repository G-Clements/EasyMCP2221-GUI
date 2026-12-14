import os
import sys
import tkinter as tk
from tkinter import ttk
from tkinter.messagebox import showinfo, showerror, showwarning, askyesno, askretrycancel

import logging
logger = logging.getLogger(__name__)

from GP_frame import GP_frame
from Device_frame import Device_frame
from Control_frame import Control_frame
from I2Cscan_window import I2Cscan_window
from I2C_terminal_frame import I2C_terminal_frame
from UART_terminal_frame import UART_terminal_frame
from Settings_frame import Settings_frame
from ADC_graph_frame import ADC_graph_frame

import EasyMCP2221


class DeviceProxy:
    def __init__(self):
        self._device = None

    def set_device(self, device):
        self._device = device

    @staticmethod
    def close_device(device):
        close = getattr(device, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                logger.warning("Could not close the MCP2221 handle", exc_info=True)

    def disconnect(self):
        device = self._device
        self._device = None
        if device is not None:
            self.close_device(device)

    def __getattr__(self, name):
        if self._device is None:
            raise RuntimeError("MCP2221 is not connected")
        return getattr(self._device, name)


class App(tk.Tk):

    def __init__(self):
        super().__init__()

        self.mcp = DeviceProxy()
        self.reading_period = 100
        self.i2c_scanning = False # ADC, GPIO and INT reading interferes with the I2C scan.
        self._read_after_id = None
        self._recovering = False
        self.startup_cancelled = False

        # Global status
        self.sts = {
            "strings" : {
                "description": tk.StringVar(self, "Not connected"),
                "serial":      tk.StringVar(self, "-"),
                "factserial":  tk.StringVar(self, "-"),
                "vendor":      tk.StringVar(self, "-"),
            },
            "dac_ref": tk.StringVar(self, "OFF"),
            "dac": tk.StringVar(self, 0),
            "pwr": tk.StringVar(),
            # Interrupt on change
            "ioc": tk.StringVar(),
            "int": tk.StringVar(),
            "clk": {
                "freq": tk.StringVar(self, "12MHz"),
                "duty": tk.StringVar(self, 0),
            },

            #Function of each pin
            "func": [
                tk.StringVar(self, "-"),
                tk.StringVar(self, "-"),
                tk.StringVar(self, "-"),
                tk.StringVar(self, "-"),
            ],

            #ADC input of each pin
            "adc_ref": tk.StringVar(self, "OFF"),
            "adc": [
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
            ],

            #Logic input of each pin
            "in": [
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
            ],

            #Logic output of each pin
            "out": [
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
                tk.StringVar(self, 0),
            ],
        }

        if ( sys.platform.startswith('win')):
            self.iconbitmap(default=self.resource_path("./assets/icon.ico"))
        else:
            logo = tk.PhotoImage(file=self.resource_path('./assets/icon.png'))
            self.call('wm', 'iconphoto', self._w, logo)


        self.title("EasyMCP2221 Workbench - Electrónica y ciencia")
        self.protocol("WM_DELETE_WINDOW", self.quit_click)
        if not self.connect(startup=True):
            self.startup_cancelled = True
            self.destroy()
            return

        self.main_window()

        # Read/update main loop
        self.read_mcp_loop()

        logger.debug("Starting APP")


    def main_window(self):
        self.title("EasyMCP2221 Workbench - Electrónica y ciencia")
        #self.geometry("680x600")

        # Create 2x4 layout and frames
        for i in (0,1,2,3):
            self.columnconfigure(i, weight=1, uniform="gpio")
        self.rowconfigure(1, weight=1)

        gridding = {
            'sticky': "nsew",
            'padx': 10,
            'pady': 10,
        }

        # Top frame and subframes
        topframe=tk.Frame(self)
        topframe.grid(row=0, column=0, columnspan=4, **gridding)

        self.device_frame = Device_frame(topframe, self.sts)
        self.device_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=0)

        self.control_frame = Control_frame(topframe, self.sts, self.mcp)
        self.control_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=5, pady=0)

        buttons_frame = ttk.Frame(topframe)
        buttons_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=5, pady=(10, 5))

        # Populate buttons frame
        options = {
            "padx": 5,
            "pady": 5,
            "ipadx": 0,
            "ipady": 5,
            "expand": True,
            "fill": tk.BOTH,
        }

        ttk.Button(buttons_frame, text="Quit",     command=self.quit_click).pack(**options)
        ttk.Button(buttons_frame, text="Reset",    command=self.reset_click).pack(**options)
        ttk.Button(buttons_frame, text="I2C Scan", command=self.i2cscan_click).pack(**options)

        # Main Notebook
        self.notebook = ttk.Notebook(self)
        self.notebook.grid(row=1, column=0, columnspan=4, sticky="nsew", padx=10, pady=10)

        # Pins Tab
        self.pins_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.pins_tab, text="Pins (GPIO/ADC/DAC)")

        for i in (0,1,2,3):
            self.pins_tab.columnconfigure(i, weight=1, uniform="gpio")

        # GPIO frames
        self.gp_frame = []

        for pin in (0,1,2,3):
            frame = GP_frame(self.pins_tab, pin, self.sts, self.mcp)
            frame.grid(row=0, column=pin, **gridding)
            self.gp_frame.append(frame)

        # Future tabs will go here
        self.i2c_tab = I2C_terminal_frame(self.notebook, self.mcp)
        self.notebook.add(self.i2c_tab, text="I2C Terminal")

        self.uart_tab = UART_terminal_frame(self.notebook)
        self.notebook.add(self.uart_tab, text="UART Terminal")

        self.settings_tab = Settings_frame(self.notebook, self.mcp, self.sts)
        self.notebook.add(self.settings_tab, text="Settings")

        self.graph_tab = ADC_graph_frame(self.notebook, self.sts)
        self.notebook.add(self.graph_tab, text="ADC Graph")


    def read_mcp_loop(self, *args):
        self._read_after_id = None
        if self._recovering:
            return
        if self.i2c_scanning:
            self._schedule_read_loop()
            return

        try:
            io_read  = self.mcp.GPIO_read()
            adc_read = self.mcp.ADC_read()
            int_read = self.mcp.IOC_read()
        except Exception as e:
            logger.critical("Read error: " + str(e))
            self._recover_connection(e)
            return

        for i in (0,1,2,3):
            self.sts["in"][i].set(io_read[i])

        for i in (0,1,2):
            self.sts["adc"][i].set(adc_read[i])

        self.sts["int"].set(int_read)

        self._schedule_read_loop()


    def _schedule_read_loop(self):
        if self._recovering or self.startup_cancelled or self._read_after_id is not None:
            return
        self._read_after_id = self.after(self.reading_period, self.read_mcp_loop)


    def _cancel_scheduled_read(self):
        if self._read_after_id is not None:
            try:
                self.after_cancel(self._read_after_id)
            except tk.TclError:
                pass
            self._read_after_id = None


    def _recover_connection(self, error):
        logger.critical("MCP2221 connection lost: %s", error)
        self._recovering = True
        self._cancel_scheduled_read()
        try:
            connected = self.connect()
        finally:
            self._recovering = False
        if not connected:
            self.destroy()
            return False
        self._schedule_read_loop()
        return True


    def connect(self, startup=False):
        self.mcp.disconnect()
        while True:
            device = None
            try:
                device = EasyMCP2221.Device()
                device_flash = device.read_flash_info()
                if startup:
                    device.reset()
                self._apply_flash_info(device_flash)
                self.mcp.set_device(device)
                return True
            except Exception as e:
                if device is not None:
                    self.mcp.close_device(device)
                logger.critical("Device connection failed: %s", e)
                if startup:
                    title = "MCP2221 not found"
                    message = "Connect an MCP2221, then choose Retry. Choose Cancel to quit."
                else:
                    title = "MCP2221 disconnected"
                    message = "Reconnect the MCP2221, then choose Retry. Choose Cancel to quit.\n\n" + str(e)
                if not askretrycancel(title, message, parent=self):
                    return False


    def quit_click(self):
        self._cancel_scheduled_read()
        self.mcp.disconnect()
        self.destroy()


    def load_flash(self):
        # For testing purposes:
        #self.sts["strings"]["description"].set("MCP2221A USB-I2C/UART Combo")
        #self.sts["strings"]["serial"].set("Serial: 01234567")
        #self.sts["strings"]["manufacturer"].set("Microchip Technology Inc.")
        #
        #self.sts["func"][0].set("LED_URX")
        #self.sts["func"][1].set("LED_UTX")
        #self.sts["func"][2].set("USBCFG")
        #self.sts["func"][3].set("LED_I2C")
        #
        #self.sts["dac_ref"].set("OFF")
        #self.sts["dac"].set("16")
        #
        #self.sts["pwr"].set("enabled")
        #
        #self.sts["in"][0].set("0")
        #self.sts["in"][1].set("1")
        #self.sts["in"][2].set("0")
        #self.sts["in"][3].set("1")
        #
        #self.sts["out"][0].set("1")
        #self.sts["out"][1].set("0")
        #self.sts["out"][2].set("1")
        #self.sts["out"][3].set("0")
        #
        #self.sts["adc_ref"].set("OFF")
        #self.sts["adc"][0].set("256")
        #self.sts["adc"][1].set("512")
        #self.sts["adc"][2].set("1023")
        #
        #self.sts["clk"]["freq"].set("24MHz")
        #self.sts["clk"]["duty"].set("25")


        self._apply_flash_info(self.mcp.read_flash_info())


    def _apply_flash_info(self, device_flash):

        self.sts["strings"]["description"].set(device_flash["USB_PRODUCT"])
        self.sts["strings"]["serial"].set("USB serial: %s" % device_flash["USB_SERIAL"])
        self.sts["strings"]["factserial"].set("Factory serial: %s" % device_flash["USB_FACT_SERIAL"])
        self.sts["strings"]["vendor"].set("Manufacturer: %s" % device_flash["USB_VENDOR"])

        self.sts["func"][0].set(device_flash["GP_SETTINGS"]["GP0"]["func"])
        self.sts["func"][1].set(device_flash["GP_SETTINGS"]["GP1"]["func"])
        self.sts["func"][2].set(device_flash["GP_SETTINGS"]["GP2"]["func"])
        self.sts["func"][3].set(device_flash["GP_SETTINGS"]["GP3"]["func"])

        self.sts["adc_ref"].set(device_flash["CHIP_SETTINGS"]["adc_ref"])
        self.sts["dac_ref"].set(device_flash["CHIP_SETTINGS"]["dac_ref"])
        self.sts["dac"].set(device_flash["CHIP_SETTINGS"]["dac_val"])

        self.sts["pwr"].set(device_flash["CHIP_SETTINGS"]["pwr"])
        self.sts["ioc"].set(device_flash["CHIP_SETTINGS"]["ioc"])

        self.sts["out"][0].set(device_flash["GP_SETTINGS"]["GP0"]["outval"])
        self.sts["out"][1].set(device_flash["GP_SETTINGS"]["GP1"]["outval"])
        self.sts["out"][2].set(device_flash["GP_SETTINGS"]["GP2"]["outval"])
        self.sts["out"][3].set(device_flash["GP_SETTINGS"]["GP3"]["outval"])

        self.sts["clk"]["freq"].set(device_flash["CHIP_SETTINGS"]["clk_freq"])
        self.sts["clk"]["duty"].set(device_flash["CHIP_SETTINGS"]["clk_duty"])


    def reset_click(self):
        logger.info("Reset")
        try:
            self.mcp.reset()
            self.load_flash()
        except Exception as e:
            logger.exception("Reset failed")
            self._recover_connection(e)
            return


    def i2cscan_click(self):
        logger.info("I2C Scan")

        if not askyesno(
            "I2C scan warning",
            "Scanning probes I2C addresses and may affect some devices. "
            "Reserved addresses are skipped. Continue?",
            parent=self,
        ):
            return

        # ADC, GPIO and INT reading interferes with the I2C scan.
        self.i2c_scanning = True
        try:
            i2cscan = I2Cscan_window(
                self,
                self.mcp,
                self.i2c_tab.set_address,
                on_scan_finished=self._i2c_scan_finished,
            )
            self.wait_window(i2cscan)
        finally:
            self.i2c_scanning = False


    def _i2c_scan_finished(self):
        self.i2c_scanning = False


    def resource_path(self, relative_path):
        """ Resource path inside a pyinstaller exe """
        try:
            base_path = sys._MEIPASS
        except Exception:
            filepath = os.path.abspath(__file__)
            base_path = os.path.dirname(filepath)
        return os.path.join(base_path, relative_path)

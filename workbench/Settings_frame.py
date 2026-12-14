import tkinter as tk
from tkinter import ttk
from tkinter.messagebox import showinfo, showerror, askyesno
import logging
from EasyMCP2221.Constants import *

logger = logging.getLogger(__name__)

class Settings_frame(ttk.Frame):
    def __init__(self, root, mcp, sts):
        super().__init__(root)
        self.mcp = mcp
        self.sts = sts

        self.vendor = tk.StringVar()
        self.product = tk.StringVar()
        self.serial = tk.StringVar()
        self.vid = tk.StringVar()
        self.pid = tk.StringVar()
        self.ma = tk.IntVar()
        self.cdc_serial = tk.BooleanVar()

        self.create_widgets()
        self.load_settings()

    def create_widgets(self):
        # Descriptors
        desc_frame = ttk.LabelFrame(self, text=" USB Descriptors ")
        desc_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(desc_frame, text="Manufacturer:").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        ttk.Entry(desc_frame, textvariable=self.vendor, width=40).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)

        ttk.Label(desc_frame, text="Product:").grid(row=1, column=0, padx=5, pady=5, sticky=tk.W)
        ttk.Entry(desc_frame, textvariable=self.product, width=40).grid(row=1, column=1, padx=5, pady=5, sticky=tk.W)

        ttk.Label(desc_frame, text="Serial:").grid(row=2, column=0, padx=5, pady=5, sticky=tk.W)
        ttk.Entry(desc_frame, textvariable=self.serial, width=40).grid(row=2, column=1, padx=5, pady=5, sticky=tk.W)

        # Hardware IDs
        hw_frame = ttk.LabelFrame(self, text=" Hardware IDs ")
        hw_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(hw_frame, text="VID (hex):").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        ttk.Entry(hw_frame, textvariable=self.vid, width=10).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)

        ttk.Label(hw_frame, text="PID (hex):").grid(row=0, column=2, padx=5, pady=5, sticky=tk.W)
        ttk.Entry(hw_frame, textvariable=self.pid, width=10).grid(row=0, column=3, padx=5, pady=5, sticky=tk.W)

        # Other Settings
        other_frame = ttk.LabelFrame(self, text=" Other Flash Settings ")
        other_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(other_frame, text="Max Current (mA):").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        ttk.Entry(other_frame, textvariable=self.ma, width=10).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)

        ttk.Checkbutton(other_frame, text="Enable CDC Serial Enumeration", variable=self.cdc_serial).grid(row=1, column=0, columnspan=2, padx=5, pady=5, sticky=tk.W)

        # Actions
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill=tk.X, padx=10, pady=10)

        ttk.Button(btn_frame, text="Reload from Flash", command=self.load_settings).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Save to Flash", command=self.save_settings).pack(side=tk.LEFT, padx=5)

    def load_settings(self):
        try:
            info = self.mcp.read_flash_info()
            self.vendor.set(info["USB_VENDOR"])
            self.product.set(info["USB_PRODUCT"])
            self.serial.set(info["USB_SERIAL"])
            self.vid.set(info["CHIP_SETTINGS"]["vid"])
            self.pid.set(info["CHIP_SETTINGS"]["pid"])
            self.ma.set(info["CHIP_SETTINGS"]["ma"])
            self.cdc_serial.set(info["CHIP_SETTINGS"]["cdcsnen"] == "enabled")
        except Exception as e:
            showerror("Error", "Could not read flash: " + str(e))

    def save_settings(self):
        if not askyesno("Confirm", "Writing to flash is permanent (until overwritten).\nChanging VID/PID may require reconnecting with different parameters.\nAre you sure?"):
            return

        try:
            # 1. Update VID/PID and other chip settings in Flash
            # We need to read raw chip settings, modify, and write back.
            chip = self.mcp._read_flash_raw(FLASH_DATA_CHIP_SETTINGS)
            # data starts at index 4 in response
            payload = list(chip[4:14])
            
            # VID/PID
            vid = int(self.vid.get(), 16)
            pid = int(self.pid.get(), 16)
            payload[FLASH_CHIP_SETTINGS_LVID-4] = vid & 0xFF
            payload[FLASH_CHIP_SETTINGS_HVID-4] = (vid >> 8) & 0xFF
            payload[FLASH_CHIP_SETTINGS_LPID-4] = pid & 0xFF
            payload[FLASH_CHIP_SETTINGS_HPID-4] = (pid >> 8) & 0xFF
            
            # Power / Current
            payload[FLASH_CHIP_SETTINGS_USBMA-4] = self.ma.get() // 2
            
            # CDC Serial
            if self.cdc_serial.get():
                payload[FLASH_CHIP_SETTINGS_CDCSEC-4] |= 0x80
            else:
                payload[FLASH_CHIP_SETTINGS_CDCSEC-4] &= 0x7F

            # Padding for password (8 bytes)
            payload.extend([0] * 8)

            self.mcp._write_flash_raw(FLASH_DATA_CHIP_SETTINGS, payload)

            # 2. Update Strings
            self.write_string(FLASH_DATA_USB_MANUFACTURER, self.vendor.get())
            self.write_string(FLASH_DATA_USB_PRODUCT, self.product.get())
            self.write_string(FLASH_DATA_USB_SERIALNUM, self.serial.get())

            showinfo("Success", "Settings saved to flash. Please reset the device for changes to take effect.")
            
        except Exception as e:
            logger.exception("Failed to save settings")
            showerror("Error", "Failed to save settings: " + str(e))

    def write_string(self, setting, string):
        if not string: return
        # Format: [total_len, 0x03, utf16le_bytes...]
        encoded = string.encode('utf-16le')
        total_len = len(encoded) + 2
        payload = [total_len, 0x03] + list(encoded)
        # Pad to 60 bytes (max payload for string is 60 because 64 - 2 cmd/set - 2 head)
        # Actually MCP2221 supports up to 30 characters (60 bytes).
        if len(payload) > 60:
            payload = payload[:60]
            payload[0] = 60
        
        self.mcp._write_flash_raw(setting, payload)

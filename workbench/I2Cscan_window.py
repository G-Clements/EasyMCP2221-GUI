import logging
import queue
import tkinter as tk
from threading import Event, Thread
from tkinter import ttk
from tkinter.messagebox import showerror

from EasyMCP2221.exceptions import NotAckError


logger = logging.getLogger(__name__)


class I2Cscan_window(tk.Toplevel):
    FIRST_ADDRESS = 0x08
    LAST_ADDRESS = 0x77

    def __init__(self, root, mcp, on_address_selected=None, on_scan_finished=None):
        super().__init__(root)
        self.title("I2C Scan")
        x = root.winfo_x() + root.winfo_width() // 2 - 360 // 2
        y = root.winfo_y() + root.winfo_height() // 3 - 180 // 2
        self.geometry(f"+{x}+{y}")
        self.mcp = mcp
        self.on_address_selected = on_address_selected
        self.on_scan_finished = on_scan_finished
        self.scan_completion_notified = False
        self.events = queue.Queue()
        self.cancel_requested = Event()
        self.scan_finished = False
        self.close_when_finished = False
        self.found_addresses = []
        self.transient(root)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.label = ttk.Label(self, text="Scanning standard 7-bit addresses...", anchor=tk.W)
        self.label.pack(padx=10, pady=(10, 3), fill=tk.X)
        self.progress = ttk.Progressbar(self, orient="horizontal", mode="determinate")
        self.progress.pack(padx=10, pady=3, fill=tk.X)
        ttk.Label(self, text="Reserved addresses 0x00–0x07 and 0x78–0x7F are skipped.").pack(anchor=tk.W, padx=10, pady=3)

        self.device_list = tk.Listbox(self, height=5, exportselection=False)
        self.device_list.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.device_list.bind("<Double-Button-1>", self.select_address)
        button_frame = ttk.Frame(self)
        button_frame.pack(fill=tk.X, padx=10, pady=(0, 8))
        self.select_button = ttk.Button(button_frame, text="Use Selected Address", command=self.select_address, state=tk.DISABLED)
        self.select_button.pack(side=tk.LEFT)
        self.close_button = ttk.Button(button_frame, text="Cancel", command=self.close)
        self.close_button.pack(side=tk.RIGHT)

        total = self.LAST_ADDRESS - self.FIRST_ADDRESS + 1
        self.progress.configure(maximum=total)
        self.worker = Thread(target=self._scan, daemon=True)
        self.worker.start()
        self.after(40, self._process_events)

    def _scan(self):
        total = self.LAST_ADDRESS - self.FIRST_ADDRESS + 1
        try:
            self.mcp.I2C_speed(100_000)
            for position, address in enumerate(range(self.FIRST_ADDRESS, self.LAST_ADDRESS + 1), start=1):
                if self.cancel_requested.is_set():
                    break
                found = False
                try:
                    self.mcp.I2C_read(address)
                    found = True
                    logger.info("I2C slave found at address 0x%02X", address)
                except NotAckError:
                    pass
                self.events.put(("progress", position, total, address, found))
        except Exception as error:
            logger.warning("Error reading I2C bus during scan: %s", error)
            self.events.put(("error", str(error)))
        finally:
            self.events.put(("done",))

    def _process_events(self):
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "progress":
                    _, position, total, address, found = event
                    self.progress["value"] = position
                    self.label["text"] = f"Trying address 0x{address:02X}... ({position}/{total})"
                    if found:
                        self.found_addresses.append(address)
                        self.device_list.insert(tk.END, f"0x{address:02X}")
                elif event[0] == "error":
                    self.label["text"] = "Scan stopped because the I2C bus reported an error."
                    showerror("I2C scan error", event[1], parent=self)
                elif event[0] == "done":
                    self.scan_finished = True
                    if not self.scan_completion_notified:
                        self.scan_completion_notified = True
                        if self.on_scan_finished is not None:
                            self.on_scan_finished()
                    if not self.cancel_requested.is_set() and self.label["text"].startswith("Trying address"):
                        self.label["text"] = f"Scan complete: {len(self.found_addresses)} device(s) found."
                    elif self.cancel_requested.is_set():
                        self.label["text"] = f"Scan cancelled: {len(self.found_addresses)} device(s) found so far."
                    self.close_button.configure(text="Close")
                    if self.found_addresses:
                        self.select_button.configure(state=tk.NORMAL)
                    if self.close_when_finished:
                        self.destroy()
                        return
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(40, self._process_events)

    def select_address(self, event=None):
        if not self.scan_finished:
            return
        selection = self.device_list.curselection()
        if not selection:
            return
        address = self.found_addresses[selection[0]]
        if self.on_address_selected is not None:
            self.on_address_selected(address)
        self.destroy()

    def close(self):
        if not self.scan_finished:
            self.cancel_requested.set()
            self.close_when_finished = True
            self.close_button.configure(state=tk.DISABLED, text="Stopping...")
            self.label["text"] = "Stopping after the current address..."
            return
        self.destroy()


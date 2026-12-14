import tkinter as tk
from tkinter import ttk
from tkinter.messagebox import showerror
import serial
import serial.tools.list_ports
import threading
import logging

logger = logging.getLogger(__name__)

class UART_terminal_frame(ttk.Frame):
    def __init__(self, root):
        super().__init__(root)
        self.ser = None
        self.running = False

        self.port = tk.StringVar()
        self.baudrate = tk.IntVar(value=9600)
        
        self.create_widgets()

    def create_widgets(self):
        # Configuration area
        cfg_frame = ttk.LabelFrame(self, text=" Configuration ")
        cfg_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(cfg_frame, text="Port:").grid(row=0, column=0, padx=5, pady=5, sticky=tk.W)
        self.port_combo = ttk.Combobox(cfg_frame, textvariable=self.port)
        self.port_combo.grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)
        self.refresh_ports()

        ttk.Button(cfg_frame, text="Refresh", command=self.refresh_ports).grid(row=0, column=2, padx=5, pady=5)

        ttk.Label(cfg_frame, text="Baudrate:").grid(row=0, column=3, padx=5, pady=5, sticky=tk.W)
        bauds = [300, 1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200]
        ttk.Combobox(cfg_frame, textvariable=self.baudrate, values=bauds, width=10).grid(row=0, column=4, padx=5, pady=5, sticky=tk.W)

        self.btn_connect = ttk.Button(cfg_frame, text="Connect", command=self.toggle_connect)
        self.btn_connect.grid(row=0, column=5, padx=10, pady=5)

        # Terminal area
        term_frame = ttk.LabelFrame(self, text=" Terminal ")
        term_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.log_text = tk.Text(term_frame, height=15, state=tk.DISABLED, bg="black", fg="lightgreen")
        self.log_text.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=5, pady=5)

        scrollbar = ttk.Scrollbar(self.log_text, orient=tk.VERTICAL, command=self.log_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text['yscrollcommand'] = scrollbar.set

        send_frame = ttk.Frame(term_frame)
        send_frame.pack(fill=tk.X, padx=5, pady=5)

        self.send_entry = ttk.Entry(send_frame)
        self.send_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        self.send_entry.bind("<Return>", lambda e: self.send_data())

        ttk.Button(send_frame, text="Send", command=self.send_data).pack(side=tk.RIGHT)

    def refresh_ports(self):
        ports = serial.tools.list_ports.comports()
        self.port_combo['values'] = [p.device for p in ports]
        if ports and not self.port.get():
            self.port.set(ports[0].device)

    def toggle_connect(self):
        if self.ser and self.ser.is_open:
            self.disconnect()
        else:
            self.connect()

    def connect(self):
        try:
            self.ser = serial.Serial(self.port.get(), self.baudrate.get(), timeout=0.1)
            self.running = True
            self.btn_connect.config(text="Disconnect")
            self.log("--- Connected to " + self.port.get() + " ---")
            threading.Thread(target=self.receive_loop, daemon=True).start()
        except Exception as e:
            showerror("Error", str(e))

    def disconnect(self):
        self.running = False
        if self.ser:
            self.ser.close()
        self.btn_connect.config(text="Connect")
        self.log("--- Disconnected ---")

    def send_data(self):
        if not self.ser or not self.ser.is_open:
            showerror("Error", "Not connected")
            return
        data = self.send_entry.get() + "\r\n"
        self.ser.write(data.encode('utf-8'))
        self.send_entry.delete(0, tk.END)

    def receive_loop(self):
        while self.running:
            if self.ser and self.ser.is_open:
                try:
                    data = self.ser.read(1024)
                    if data:
                        self.log(data.decode('utf-8', errors='replace'), newline=False)
                except Exception as e:
                    logger.error("UART Receive error: " + str(e))
                    break
            else:
                break
        self.running = False

    def log(self, message, newline=True):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, message + ("\n" if newline else ""))
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

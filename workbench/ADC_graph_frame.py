import tkinter as tk
from tkinter import ttk
import logging

logger = logging.getLogger(__name__)

class ADC_graph_frame(ttk.Frame):
    def __init__(self, root, sts):
        super().__init__(root)
        self.sts = sts
        self.history_len = 100
        self.history = [[] for _ in range(3)] # 3 channels
        
        self.colors = ["red", "green", "blue"]
        self.enabled = [tk.BooleanVar(value=True) for _ in range(3)]

        self.create_widgets()
        self.update_graph()

    def create_widgets(self):
        # Control area
        ctrl_frame = ttk.Frame(self)
        ctrl_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=5)

        for i in range(3):
            ttk.Checkbutton(ctrl_frame, text=f"ADC {i+1}", variable=self.enabled[i]).pack(side=tk.LEFT, padx=10)

        # Canvas for plotting
        self.canvas = tk.Canvas(self, bg="white", height=300)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    def update_graph(self):
        # Get current values
        for i in range(3):
            try:
                val = int(self.sts["adc"][i].get())
            except:
                val = 0
            
            self.history[i].append(val)
            if len(self.history[i]) > self.history_len:
                self.history[i].pop(0)

        # Draw
        self.canvas.delete("all")
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()

        if w > 10 and h > 10:
            # Draw grid
            for i in range(0, 1025, 256):
                y = h - (i / 1024 * h)
                self.canvas.create_line(0, y, w, y, fill="lightgray", dash=(2, 4))
                self.canvas.create_text(10, y-10, text=str(i), fill="gray")

            # Draw lines
            dx = w / self.history_len
            for i in range(3):
                if not self.enabled[i].get(): continue
                
                points = []
                for j, val in enumerate(self.history[i]):
                    x = j * dx
                    y = h - (val / 1024 * h)
                    points.extend([x, y])
                
                if len(points) >= 4:
                    self.canvas.create_line(points, fill=self.colors[i], width=2)

        self.after(100, self.update_graph)

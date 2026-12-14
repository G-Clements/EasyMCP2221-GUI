import json
import logging
import tkinter as tk
from copy import deepcopy
from datetime import datetime
from tkinter import filedialog, ttk
from tkinter.messagebox import askyesnocancel, showerror

from EasyMCP2221.exceptions import NotAckError, TimeoutError, LowSCLError, LowSDAError

from I2C_model import (
    COMMAND_COUNT,
    I2CValidationError,
    default_profile,
    execute_command,
    parse_address,
    save_profile as write_profile,
    validate_profile,
    load_profile as read_profile,
)


logger = logging.getLogger(__name__)


class I2C_terminal_frame(ttk.Frame):
    def __init__(self, root, mcp):
        super().__init__(root)
        self.mcp = mcp
        initial_profile = default_profile()
        self.profiles = [initial_profile]
        self.profile_baselines = [deepcopy(initial_profile)]
        self.profile_paths = [None]
        self.profile_index = 0
        self.selected_command = 0
        self.dirty = False
        self.loading = False
        self.history = []
        self.read_field_rows = []
        self.read_field_edit_index = None
        self.read_field_editor_dirty = False
        self.read_field_editor_original = ""

        self.profile_name = tk.StringVar()
        self.address = tk.StringVar()
        self.speed = tk.StringVar()
        self.command_name = tk.StringVar()
        self.mode = tk.StringVar()
        self.operation = tk.StringVar()
        self.register = tk.StringVar()
        self.register_width = tk.StringVar()
        self.register_endian = tk.StringVar()
        self.data_write = tk.StringVar()
        self.read_length = tk.StringVar()

        self._create_widgets()
        self.mode.trace_add("write", self._update_mode_widgets)
        self._load_profile(initial_profile)

        for variable in (self.profile_name, self.address, self.speed, self.command_name,
                         self.mode, self.operation, self.register, self.register_width,
                         self.register_endian, self.data_write, self.read_length):
            variable.trace_add("write", self._mark_dirty)

    def _create_widgets(self):
        cfg_frame = ttk.LabelFrame(self, text=" Device Profile ")
        cfg_frame.pack(fill=tk.X, padx=10, pady=(8, 4))

        ttk.Label(cfg_frame, text="Profile:").grid(row=0, column=0, padx=5, pady=4, sticky=tk.W)
        self.profile_combo = ttk.Combobox(cfg_frame, state="readonly", width=22)
        self.profile_combo.grid(row=0, column=1, padx=5, pady=4, sticky=tk.W)
        self.profile_combo.bind("<<ComboboxSelected>>", self._profile_selected)
        ttk.Button(cfg_frame, text="Save Profile", command=self.save_current_profile).grid(row=0, column=2, padx=3, pady=4)
        ttk.Button(cfg_frame, text="Open File", command=self.import_profile).grid(row=0, column=3, padx=3, pady=4)
        ttk.Button(cfg_frame, text="Save As", command=self.export_profile).grid(row=0, column=4, padx=3, pady=4)
        ttk.Button(cfg_frame, text="New Profile", command=self.new_profile).grid(row=0, column=5, padx=3, pady=4)
        ttk.Button(cfg_frame, text="Remove Profile", command=self.remove_profile).grid(row=0, column=6, padx=3, pady=4)

        ttk.Label(cfg_frame, text="Name:").grid(row=1, column=0, padx=5, pady=4, sticky=tk.W)
        ttk.Entry(cfg_frame, textvariable=self.profile_name, width=24).grid(row=1, column=1, padx=5, pady=4, sticky=tk.W)
        ttk.Label(cfg_frame, text="7-bit address:").grid(row=1, column=2, padx=5, pady=4, sticky=tk.W)
        ttk.Entry(cfg_frame, textvariable=self.address, width=10).grid(row=1, column=3, padx=5, pady=4, sticky=tk.W)
        ttk.Label(cfg_frame, text="Speed (Hz):").grid(row=1, column=4, padx=5, pady=4, sticky=tk.W)
        ttk.Entry(cfg_frame, textvariable=self.speed, width=10).grid(row=1, column=5, padx=5, pady=4, sticky=tk.W)

        command_frame = ttk.LabelFrame(self, text=" Command ")
        command_frame.pack(fill=tk.X, padx=10, pady=4)
        ttk.Label(command_frame, text="Slot:").grid(row=0, column=0, padx=5, pady=4, sticky=tk.W)
        self.command_combo = ttk.Combobox(command_frame, state="readonly", width=19)
        self.command_combo.grid(row=0, column=1, padx=5, pady=4, sticky=tk.W)
        self.command_combo.bind("<<ComboboxSelected>>", self._command_selected)
        ttk.Label(command_frame, text="Label:").grid(row=0, column=2, padx=5, pady=4, sticky=tk.W)
        ttk.Entry(command_frame, textvariable=self.command_name, width=20).grid(row=0, column=3, padx=5, pady=4, sticky=tk.W)
        ttk.Label(command_frame, text="Mode:").grid(row=0, column=4, padx=5, pady=4, sticky=tk.W)
        self.mode_combo = ttk.Combobox(command_frame, textvariable=self.mode, state="readonly", values=("direct", "register"), width=10)
        self.mode_combo.grid(row=0, column=5, padx=5, pady=4, sticky=tk.W)
        ttk.Label(command_frame, text="Operation:").grid(row=1, column=0, padx=5, pady=4, sticky=tk.W)
        ttk.Combobox(command_frame, textvariable=self.operation, state="readonly", values=("write", "read", "write_read"), width=16).grid(row=1, column=1, padx=5, pady=4, sticky=tk.W)
        self.register_label = ttk.Label(command_frame, text="Register Addr:")
        self.register_label.grid(row=1, column=2, padx=5, pady=4, sticky=tk.W)
        self.register_entry = ttk.Entry(command_frame, textvariable=self.register, width=12)
        self.register_entry.grid(row=1, column=3, padx=5, pady=4, sticky=tk.W)
        self.register_width_label = ttk.Label(command_frame, text="Register Addr Size:")
        self.register_width_label.grid(row=1, column=4, padx=5, pady=4, sticky=tk.W)
        self.register_width_combo = ttk.Combobox(command_frame, textvariable=self.register_width, state="readonly", values=("1", "2", "3", "4"), width=5)
        self.register_width_combo.grid(row=1, column=5, padx=5, pady=4, sticky=tk.W)
        self.register_endian_label = ttk.Label(command_frame, text="Register endian:")
        self.register_endian_label.grid(row=1, column=6, padx=5, pady=4, sticky=tk.W)
        self.register_endian_combo = ttk.Combobox(command_frame, textvariable=self.register_endian, state="readonly", values=("big", "little"), width=8)
        self.register_endian_combo.grid(row=1, column=7, padx=5, pady=4, sticky=tk.W)
        self.register_controls = (
            self.register_label,
            self.register_entry,
            self.register_width_label,
            self.register_width_combo,
            self.register_endian_label,
            self.register_endian_combo,
        )

        io_frame = ttk.LabelFrame(self, text=" Transaction Data ")
        io_frame.pack(fill=tk.X, padx=10, pady=4)
        ttk.Label(io_frame, text="Write bytes (hex, e.g. 00 FF A1):").grid(row=0, column=0, padx=5, pady=4, sticky=tk.W)
        ttk.Entry(io_frame, textvariable=self.data_write).grid(row=0, column=1, padx=5, pady=4, sticky=tk.EW)
        ttk.Label(io_frame, text="Read bytes:").grid(row=0, column=2, padx=5, pady=4, sticky=tk.W)
        ttk.Entry(io_frame, textvariable=self.read_length, width=8).grid(row=0, column=3, padx=5, pady=4, sticky=tk.W)
        io_frame.columnconfigure(1, weight=1)

        self.fields_panes = tk.PanedWindow(self, orient=tk.VERTICAL, sashwidth=7, sashrelief=tk.RAISED)
        self.fields_panes.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        fields_frame = ttk.LabelFrame(self.fields_panes, text=" Custom Data Fields (JSON) ")
        self.fields_panes.add(fields_frame, minsize=80)
        fields_frame.rowconfigure(0, weight=1)
        self.write_fields_text = self._add_json_editor(fields_frame, "Write layout", 0)
        self.write_values_text = self._add_json_editor(fields_frame, "Physical write values", 1)
        ttk.Label(
            fields_frame,
            text='Write example: [{"name":"value","bytes":1,"signed":false,"scale":1,"offset":0,"endian":"big"}]   Values: {"value":25}   Read rows: use "register":"0x10" or "byte_offset":0, plus "bits", "signed", "scale", "offset", "unit".',
            wraplength=950,
        ).grid(row=1, column=0, columnspan=2, padx=5, pady=(0, 5), sticky=tk.W)

        lower_frame = ttk.Frame(self.fields_panes)
        self.fields_panes.add(lower_frame, minsize=100)
        ttk.Label(lower_frame, text="Register reads send the register bytes with no STOP, then read with a repeated START.").pack(anchor=tk.W, padx=5, pady=(0, 3))
        action_frame = ttk.Frame(lower_frame)
        action_frame.pack(fill=tk.X, padx=10, pady=3)
        ttk.Button(action_frame, text="Send Command", command=self.execute_click).pack(side=tk.LEFT, padx=3)
        ttk.Button(action_frame, text="Repeat Selected History", command=self.repeat_selected).pack(side=tk.LEFT, padx=3)
        ttk.Button(action_frame, text="Export History", command=self.export_history).pack(side=tk.LEFT, padx=3)
        ttk.Button(action_frame, text="Clear Log", command=self.clear_log).pack(side=tk.LEFT, padx=3)

        result_frame = ttk.LabelFrame(lower_frame, text=" Read Results ")
        result_frame.pack(fill=tk.X, padx=10, pady=3)
        result_table = ttk.Frame(result_frame)
        result_table.grid(row=0, column=0, sticky=tk.NSEW)
        result_frame.columnconfigure(0, weight=3)
        result_frame.rowconfigure(0, weight=1)
        self.results = ttk.Treeview(result_table, columns=("name", "raw", "value", "definition"), show="headings", height=5)
        self.results.heading("name", text="Field")
        self.results.heading("raw", text="Raw")
        self.results.heading("value", text="Scaled value / unit")
        self.results.heading("definition", text="JSON field definition")
        self.results.column("name", width=130, stretch=False)
        self.results.column("raw", width=90, stretch=False)
        self.results.column("value", width=160, stretch=False)
        self.results.column("definition", width=520, stretch=True)
        self.results.bind("<<TreeviewSelect>>", self._read_field_selected)
        result_scroll = ttk.Scrollbar(result_table, orient=tk.VERTICAL, command=self.results.yview)
        result_xscroll = ttk.Scrollbar(result_table, orient=tk.HORIZONTAL, command=self.results.xview)
        self.results.configure(yscrollcommand=result_scroll.set, xscrollcommand=result_xscroll.set)
        self.results.grid(row=0, column=0, sticky=tk.NSEW)
        result_scroll.grid(row=0, column=1, sticky=tk.NS)
        result_xscroll.grid(row=1, column=0, sticky=tk.EW)
        result_table.columnconfigure(0, weight=1)
        result_table.rowconfigure(0, weight=1)
        self.read_fields_text = self._add_json_editor(result_frame, "Read Field JSON (selected row)", 1)
        self.read_fields_text.configure(height=8)
        read_field_buttons = ttk.Frame(self.read_fields_text.master)
        read_field_buttons.pack(fill=tk.X, padx=3, pady=(0, 3))
        ttk.Button(read_field_buttons, text="New", command=self.new_read_field).pack(side=tk.LEFT, padx=2)
        ttk.Button(read_field_buttons, text="Add Row", command=self.add_read_field).pack(side=tk.LEFT, padx=2)
        ttk.Button(read_field_buttons, text="Update Row", command=self.update_read_field).pack(side=tk.LEFT, padx=2)
        ttk.Button(read_field_buttons, text="Remove Row", command=self.remove_read_field).pack(side=tk.LEFT, padx=2)

        history_frame = ttk.LabelFrame(lower_frame, text=" Transaction History ")
        history_frame.pack(fill=tk.X, padx=10, pady=3)
        self.history_tree = ttk.Treeview(history_frame, columns=("time", "profile", "address", "operation", "status"), show="headings", height=4)
        for column, title, width in (("time", "Timestamp", 150), ("profile", "Profile", 150), ("address", "Address", 80), ("operation", "Operation", 100), ("status", "Result", 90)):
            self.history_tree.heading(column, text=title)
            self.history_tree.column(column, width=width, stretch=column == "profile")
        history_scroll = ttk.Scrollbar(history_frame, orient=tk.VERTICAL, command=self.history_tree.yview)
        self.history_tree.configure(yscrollcommand=history_scroll.set)
        self.history_tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        history_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        log_frame = ttk.LabelFrame(lower_frame, text=" Log ")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(3, 8))
        self.log_text = tk.Text(log_frame, height=5, state=tk.DISABLED)
        log_scroll = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self._refresh_profile_choices()

    def _add_json_editor(self, parent, title, column):
        box = ttk.LabelFrame(parent, text=title)
        box.grid(row=0, column=column, padx=4, pady=4, sticky=tk.NSEW)
        editor = tk.Text(box, width=31, height=4, wrap=tk.WORD)
        editor.pack(fill=tk.BOTH, expand=True)
        editor.bind("<<Modified>>", lambda event, widget=editor: self._text_changed(event, widget))
        parent.columnconfigure(column, weight=1)
        return editor

    def _text_changed(self, event, widget):
        if widget.edit_modified():
            widget.edit_modified(False)
            if widget is getattr(self, "read_fields_text", None):
                self.read_field_editor_dirty = True
            self._mark_dirty()

    def _mark_dirty(self, *args):
        if not self.loading:
            self.dirty = True

    def _refresh_profile_choices(self):
        names = [f"{index + 1}: {profile['name']}" for index, profile in enumerate(self.profiles)]
        self.profile_combo.configure(values=names)
        self.profile_combo.current(self.profile_index)

    def _refresh_command_choices(self):
        commands = self.profiles[self.profile_index]["commands"]
        self.command_combo.configure(values=[f"{index + 1}: {command['name']}" for index, command in enumerate(commands)])
        self.command_combo.current(self.selected_command)

    def _set_editor(self, editor, value):
        editor.delete("1.0", tk.END)
        editor.insert("1.0", value)
        editor.edit_modified(False)
        if editor is self.read_fields_text:
            self.read_field_editor_dirty = False
            self.read_field_editor_original = value.strip()

    def _update_mode_widgets(self, *args):
        register_mode = self.mode.get() == "register"
        for widget in self.register_controls:
            if isinstance(widget, ttk.Combobox):
                widget.configure(state="readonly" if register_mode else "disabled")
            else:
                widget.configure(state="normal" if register_mode else "disabled")

    def _example_read_field(self):
        field = {
            "name": "Value",
            "bits": 8,
            "signed": False,
            "scale": 1,
            "offset": 0,
            "endian": "big",
            "unit": "",
        }
        if self.mode.get() == "register":
            try:
                register_text = self.register.get().strip()
                register = int(register_text, 16 if register_text.lower().startswith("0x") else 10)
            except ValueError:
                register = 0
            field["register"] = f"0x{register:X}"
        else:
            field["byte_offset"] = 0
        return field

    @staticmethod
    def _field_json_data(field):
        result = deepcopy(field)
        if "register" in result:
            result["register"] = f"0x{result['register']:X}" if isinstance(result["register"], int) else result["register"]
        result.pop("bytes", None)
        result.pop("bit_length", None)
        result["bits"] = field.get("bits", field.get("bit_length", field.get("bytes", 1) * 8))
        return result

    def _field_editor_json(self, field):
        return json.dumps(self._field_json_data(field), indent=2, ensure_ascii=False)

    def _field_table_json(self, field, index):
        result = self._field_json_data(field)
        sequential_offset = 0
        if self.mode.get() == "register":
            try:
                register_text = self.register.get().strip()
                start_register = int(register_text, 16 if register_text.lower().startswith("0x") else 10)
            except ValueError:
                start_register = 0
        for item in self.read_field_rows[:index]:
            if "register" in item:
                item_offset = item["register"] - start_register if self.mode.get() == "register" else 0
            else:
                item_offset = item.get("byte_offset", sequential_offset)
            sequential_offset = item_offset + item.get("bytes", 1)
        if self.mode.get() == "register":
            if "register" not in result:
                result["register"] = f"0x{start_register + result.get('byte_offset', sequential_offset):X}"
        elif "register" not in result and "byte_offset" not in result:
            result["byte_offset"] = sequential_offset
        return json.dumps(result, separators=(",", ":"), ensure_ascii=False)

    def _render_read_fields(self):
        for item in self.results.get_children():
            self.results.delete(item)
        decoded_by_name = {field["name"]: field for field in getattr(self, "last_decoded", [])}
        for index, field in enumerate(self.read_field_rows):
            decoded = decoded_by_name.get(field["name"], {})
            self.results.insert("", tk.END, iid=str(index), values=(
                field["name"], decoded.get("raw", ""), decoded.get("formatted", ""),
                self._field_table_json(field, index),
            ))

    def _read_field_selected(self, event=None):
        selection = self.results.selection()
        if not selection:
            return
        index = int(selection[0])
        if self.read_fields_text.get("1.0", tk.END).strip() != self.read_field_editor_original:
            try:
                rows = self._pending_read_fields()
            except I2CValidationError as error:
                showerror("Invalid read field", str(error), parent=self)
                if self.read_field_edit_index is not None:
                    self.results.selection_set(str(self.read_field_edit_index))
                return
            self.read_field_rows = rows
            self._store_read_fields(rows)
            self._render_read_fields()
            self.results.selection_set(str(index))
        self.read_field_edit_index = index
        self._set_editor(self.read_fields_text, self._field_editor_json(self.read_field_rows[index]))

    def _current_read_command(self, fields):
        command = deepcopy(self.profiles[self.profile_index]["commands"][self.selected_command])
        command.update({
            "mode": self.mode.get(),
            "operation": self.operation.get(),
            "read_length": self.read_length.get(),
            "read_fields": fields,
        })
        if self.mode.get() == "register":
            register_text = self.register.get().strip()
            try:
                command["register"] = int(register_text, 16 if register_text.lower().startswith("0x") else 10)
                command["register_width"] = int(self.register_width.get())
            except ValueError as error:
                raise I2CValidationError(f"Invalid register setting: {error}")
            command["register_endian"] = self.register_endian.get()
        profile = deepcopy(self.profiles[self.profile_index])
        profile["commands"][self.selected_command] = command
        return validate_profile(profile)["commands"][self.selected_command]

    def _validate_read_field_rows(self, rows):
        return self._current_read_command(rows)["read_fields"]

    def _pending_read_fields(self):
        rows = deepcopy(self.read_field_rows)
        text = self.read_fields_text.get("1.0", tk.END).strip()
        if text == self.read_field_editor_original:
            return rows
        if not text:
            raise I2CValidationError("Read field JSON cannot be empty")
        try:
            field = json.loads(text)
        except json.JSONDecodeError as error:
            raise I2CValidationError(f"Invalid read field JSON: {error}")
        if not isinstance(field, dict):
            raise I2CValidationError("A read field row must be a JSON object")
        if self.read_field_edit_index is None:
            rows.append(field)
        else:
            rows[self.read_field_edit_index] = field
        return self._validate_read_field_rows(rows)

    def _store_read_fields(self, rows):
        command = self.profiles[self.profile_index]["commands"][self.selected_command]
        command["read_fields"] = deepcopy(rows)

    def new_read_field(self):
        if self.read_fields_text.get("1.0", tk.END).strip() != self.read_field_editor_original:
            try:
                self.read_field_rows = self._pending_read_fields()
            except I2CValidationError as error:
                showerror("Invalid read field", str(error), parent=self)
                return
            self._store_read_fields(self.read_field_rows)
            self._render_read_fields()
        self.results.selection_remove(self.results.selection())
        self.read_field_edit_index = None
        self._set_editor(self.read_fields_text, json.dumps(self._example_read_field(), indent=2))

    def add_read_field(self):
        try:
            text = self.read_fields_text.get("1.0", tk.END).strip()
            field = json.loads(text)
            if not isinstance(field, dict):
                raise I2CValidationError("A read field row must be a JSON object")
            rows = self._validate_read_field_rows([*self.read_field_rows, field])
        except (json.JSONDecodeError, I2CValidationError) as error:
            showerror("Invalid read field", str(error), parent=self)
            return
        self.read_field_rows = rows
        self._store_read_fields(rows)
        self.dirty = True
        self.last_decoded = []
        self._render_read_fields()
        self.read_field_edit_index = len(rows) - 1
        self.results.selection_set(str(self.read_field_edit_index))
        self._set_editor(self.read_fields_text, self._field_editor_json(rows[self.read_field_edit_index]))

    def update_read_field(self):
        if self.read_field_edit_index is None:
            self.add_read_field()
            return
        try:
            rows = self._pending_read_fields()
        except I2CValidationError as error:
            showerror("Invalid read field", str(error), parent=self)
            return
        self.read_field_rows = rows
        self._store_read_fields(rows)
        self.dirty = True
        self.last_decoded = []
        index = self.read_field_edit_index
        self._render_read_fields()
        self.results.selection_set(str(index))
        self._set_editor(self.read_fields_text, self._field_editor_json(rows[index]))

    def remove_read_field(self):
        if self.read_field_edit_index is None:
            return
        rows = deepcopy(self.read_field_rows)
        rows.pop(self.read_field_edit_index)
        try:
            rows = self._validate_read_field_rows(rows)
        except I2CValidationError as error:
            showerror("Invalid read field", str(error), parent=self)
            return
        self.read_field_rows = rows
        self._store_read_fields(rows)
        self.dirty = True
        self.last_decoded = []
        self._render_read_fields()
        if rows:
            index = min(self.read_field_edit_index, len(rows) - 1)
            self.results.selection_set(str(index))
            self._read_field_selected()
        else:
            self.read_field_edit_index = None
            self._set_editor(self.read_fields_text, json.dumps(self._example_read_field(), indent=2))

    def _load_profile(self, profile):
        self.loading = True
        profile = deepcopy(profile)
        self.profile_name.set(profile["name"])
        self.address.set(f"0x{profile['address']:02X}")
        self.speed.set(str(profile["speed"]))
        self.profiles[self.profile_index] = profile
        self.selected_command = min(self.selected_command, COMMAND_COUNT - 1)
        self._refresh_profile_choices()
        self._refresh_command_choices()
        self._load_command(profile["commands"][self.selected_command])
        self.dirty = False
        self.loading = False

    def _load_command(self, command):
        self.loading = True
        self.command_name.set(command["name"])
        self.mode.set(command["mode"])
        self.operation.set(command["operation"])
        self.register.set(f"0x{command['register']:X}")
        self.register_width.set(str(command["register_width"]))
        self.register_endian.set(command["register_endian"])
        self.data_write.set(command["data_hex"])
        self.read_length.set(str(command["read_length"]))
        self._set_editor(self.write_fields_text, json.dumps(command["write_fields"], indent=2))
        self._set_editor(self.write_values_text, json.dumps(command["write_values"], indent=2))
        self.read_field_rows = deepcopy(command["read_fields"])
        self.last_decoded = []
        self.read_field_edit_index = 0 if self.read_field_rows else None
        self._render_read_fields()
        if self.read_field_rows:
            self.results.selection_set("0")
            self._set_editor(self.read_fields_text, self._field_editor_json(self.read_field_rows[0]))
        else:
            self._set_editor(self.read_fields_text, json.dumps(self._example_read_field(), indent=2))
        self.loading = False
        self._update_mode_widgets()

    def _collect_command(self):
        try:
            read_length = int(self.read_length.get().strip(), 10)
            write_fields = json.loads(self.write_fields_text.get("1.0", tk.END).strip() or "[]")
            write_values = json.loads(self.write_values_text.get("1.0", tk.END).strip() or "{}")
            read_fields = self._pending_read_fields()
        except (ValueError, json.JSONDecodeError, I2CValidationError) as error:
            raise I2CValidationError(f"Invalid command value or JSON: {error}")
        previous = self.profiles[self.profile_index]["commands"][self.selected_command]
        if self.mode.get() == "register":
            register_text = self.register.get().strip()
            try:
                register = int(register_text, 16 if register_text.lower().startswith("0x") else 10)
                register_width = int(self.register_width.get())
            except ValueError as error:
                raise I2CValidationError(f"Invalid register setting: {error}")
            register_endian = self.register_endian.get()
        else:
            register = previous["register"]
            register_width = previous["register_width"]
            register_endian = previous["register_endian"]
        command = {
            "name": self.command_name.get().strip(),
            "mode": self.mode.get(),
            "operation": self.operation.get(),
            "register": register,
            "register_width": register_width,
            "register_endian": register_endian,
            "data_hex": self.data_write.get(),
            "read_length": read_length,
            "write_fields": write_fields,
            "write_values": write_values,
            "read_fields": read_fields,
        }
        profile = deepcopy(self.profiles[self.profile_index])
        profile["commands"][self.selected_command] = command
        profile = validate_profile(profile)
        self.read_field_rows = deepcopy(profile["commands"][self.selected_command]["read_fields"])
        self._store_read_fields(self.read_field_rows)
        self.read_field_edit_index = min(self.read_field_edit_index or 0, len(self.read_field_rows) - 1) if self.read_field_rows else None
        self.last_decoded = []
        self._render_read_fields()
        if self.read_field_edit_index is not None:
            self.results.selection_set(str(self.read_field_edit_index))
            self._set_editor(self.read_fields_text, self._field_editor_json(self.read_field_rows[self.read_field_edit_index]))
        else:
            self._set_editor(self.read_fields_text, json.dumps(self._example_read_field(), indent=2))
        return profile

    def _collect_profile(self):
        profile = self._collect_command()
        profile["name"] = self.profile_name.get().strip()
        profile["address"] = parse_address(self.address.get())
        try:
            profile["speed"] = int(self.speed.get().strip(), 10)
        except ValueError:
            raise I2CValidationError("I2C speed must be an integer in Hz")
        profile = validate_profile(profile)
        self.profiles[self.profile_index] = profile
        return profile

    def new_profile(self):
        if not self._confirm_unsaved_changes():
            return
        names = {profile["name"] for profile in self.profiles}
        number = 1
        while f"New Profile {number}" in names:
            number += 1
        profile = default_profile(name=f"New Profile {number}")
        self.profiles.append(profile)
        self.profile_baselines.append(deepcopy(profile))
        self.profile_paths.append(None)
        self.profile_index = len(self.profiles) - 1
        self.selected_command = 0
        self._load_profile(profile)

    def remove_profile(self):
        if not self._confirm_unsaved_changes():
            return
        index = self.profile_index
        self.profiles.pop(index)
        self.profile_baselines.pop(index)
        self.profile_paths.pop(index)
        if not self.profiles:
            profile = default_profile()
            self.profiles.append(profile)
            self.profile_baselines.append(deepcopy(profile))
            self.profile_paths.append(None)
        self.profile_index = min(index, len(self.profiles) - 1)
        self.selected_command = 0
        self._load_profile(self.profiles[self.profile_index])

    def _profile_selected(self, event=None):
        new_index = self.profile_combo.current()
        if new_index < 0 or new_index == self.profile_index:
            return
        old_index = self.profile_index
        if not self._confirm_unsaved_changes():
            self.profile_combo.current(old_index)
            return
        self.profile_index = new_index
        self.selected_command = 0
        self._load_profile(self.profiles[new_index])

    def _command_selected(self, event=None):
        new_index = self.command_combo.current()
        if new_index < 0 or new_index == self.selected_command:
            return
        was_dirty = self.dirty
        try:
            profile = self._collect_command()
        except I2CValidationError as error:
            showerror("Invalid command", str(error), parent=self)
            self.command_combo.current(self.selected_command)
            return
        self.profiles[self.profile_index] = profile
        self.selected_command = new_index
        self._refresh_command_choices()
        self._load_command(profile["commands"][new_index])
        self.dirty = was_dirty

    def _confirm_unsaved_changes(self):
        if not self.dirty:
            return True
        answer = askyesnocancel(
            "Unsaved I2C profile",
            "Save changes before switching profiles?",
            parent=self,
        )
        if answer is None:
            return False
        if answer:
            return self.save_current_profile()
        self.profiles[self.profile_index] = deepcopy(self.profile_baselines[self.profile_index])
        return True

    def save_current_profile(self):
        try:
            profile = self._collect_profile()
        except I2CValidationError as error:
            showerror("Invalid I2C profile", str(error), parent=self)
            return False
        path = self.profile_paths[self.profile_index]
        if path is None:
            path = filedialog.asksaveasfilename(
                parent=self,
                title="Save I2C profile",
                defaultextension=".json",
                initialfile=f"{profile['name']}.json",
                filetypes=(("JSON profiles", "*.json"), ("All files", "*.*")),
            )
            if not path:
                return False
        try:
            write_profile(profile, path)
        except I2CValidationError as error:
            showerror("Could not save profile", str(error), parent=self)
            return False
        self.profiles[self.profile_index] = profile
        self.profile_baselines[self.profile_index] = deepcopy(profile)
        self.profile_paths[self.profile_index] = path
        self.dirty = False
        self._refresh_profile_choices()
        return True

    def export_profile(self):
        try:
            profile = self._collect_profile()
        except I2CValidationError as error:
            showerror("Invalid I2C profile", str(error), parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export I2C profile",
            defaultextension=".json",
            initialfile=f"{profile['name']}.json",
            filetypes=(("JSON profiles", "*.json"), ("All files", "*.*")),
        )
        if not path:
            return
        try:
            write_profile(profile, path)
        except I2CValidationError as error:
            showerror("Could not export profile", str(error), parent=self)
            return
        self.log(f"Profile exported: {path}")

    def import_profile(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Import I2C profile",
            filetypes=(("JSON profiles", "*.json"), ("All files", "*.*")),
        )
        if not path:
            return
        try:
            profile = read_profile(path)
        except I2CValidationError as error:
            showerror("Could not import profile", str(error), parent=self)
            return
        if not self._confirm_unsaved_changes():
            return
        self.profiles.append(profile)
        self.profile_baselines.append(deepcopy(profile))
        self.profile_paths.append(path)
        self.profile_index = len(self.profiles) - 1
        self.selected_command = 0
        self._load_profile(profile)
        self.log(f"Profile imported: {path}")

    def execute_click(self):
        try:
            profile = self._collect_profile()
        except I2CValidationError as error:
            self._report_validation_error(error)
            return
        self._run_command(profile, self.selected_command, profile["name"])

    def set_address(self, address):
        self.address.set(f"0x{parse_address(address):02X}")

    def _run_command(self, profile, command_index, profile_name):
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        command = profile["commands"][command_index]
        self._show_decoded([])
        entry = {
            "timestamp": timestamp,
            "profile": profile_name,
            "address": profile["address"],
            "command": command["name"],
            "operation": command["operation"],
            "status": "OK",
            "write_hex": "",
            "read_hex": "",
            "decoded": [],
            "profile_data": deepcopy(profile),
            "command_index": command_index,
        }
        try:
            result = execute_command(self.mcp, profile, command_index)
            if result["write_data"]:
                entry["write_hex"] = result["write_data"].hex(" ").upper()
                self.log(f"{timestamp} W [0x{result['address']:02X}]: {entry['write_hex']}")
            if result["read_data"] is not None:
                entry["read_hex"] = result["read_data"].hex(" ").upper()
                self.log(f"{timestamp} R [0x{result['address']:02X}]: {entry['read_hex']}")
            entry["decoded"] = result["decoded"]
            self._show_decoded(result["decoded"])
        except Exception as error:
            entry["status"] = self._diagnostic(error)
            self.log(f"{timestamp} Error: {entry['status']}")
            logger.warning("I2C transaction failed: %s", entry["status"])
            if isinstance(error, I2CValidationError):
                showerror("Invalid I2C command", str(error), parent=self)
        self.history.append(entry)
        self.history_tree.insert("", tk.END, iid=str(len(self.history) - 1), values=(
            timestamp, profile_name, f"0x{entry['address']:02X}", entry["operation"], entry["status"]
        ))
        self.history_tree.see(str(len(self.history) - 1))

    @staticmethod
    def _diagnostic(error):
        if isinstance(error, NotAckError):
            return "NACK: device did not acknowledge; check address, wiring, or device state."
        if isinstance(error, TimeoutError):
            return "Timeout: check bus speed/noise or whether the device is busy."
        if isinstance(error, LowSCLError):
            return "SCL is held low; check wiring and bus recovery."
        if isinstance(error, LowSDAError):
            return "SDA is held low; check wiring and bus recovery."
        return str(error) or error.__class__.__name__

    def _show_decoded(self, fields):
        self.last_decoded = fields
        self._render_read_fields()

    def _report_validation_error(self, error):
        self.log(f"Validation error: {error}")
        showerror("Invalid I2C settings", str(error), parent=self)

    def repeat_selected(self):
        selection = self.history_tree.selection()
        if not selection:
            showerror("Repeat transaction", "Select a transaction in the history first.", parent=self)
            return
        entry = self.history[int(selection[0])]
        self._run_command(entry["profile_data"], entry["command_index"], entry["profile"])

    def export_history(self):
        if not self.history:
            showerror("Export history", "There are no transactions to export.", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export I2C transaction history",
            defaultextension=".json",
            initialfile="i2c-history.json",
            filetypes=(("JSON history", "*.json"), ("All files", "*.*")),
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as history_file:
                json.dump(self.history, history_file, indent=2, ensure_ascii=False)
                history_file.write("\n")
        except OSError as error:
            showerror("Could not export history", str(error), parent=self)
            return
        self.log(f"Transaction history exported: {path}")

    def clear_log(self):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.config(state=tk.DISABLED)

    def log(self, message):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

# EasyMCP2221 Workbench
Graphical User Interface for EasyMCP2221 library.

EasyMCP2221 Workbench is a GUI to play with MCP2221 and MCP2221A chips. 
It is based on [EasyMCP2221 library](https://github.com/electronicayciencia/EasyMCP2221).

See full documentation on [easymcp2221.readthedocs.io](https://easymcp2221.readthedocs.io).

## Binaries

Pre-compiled binaries exists for Windows.

## Run from source

Clone the repository and install requirements.

    pip install -r requirements.txt

### Windows

Start `EasyMCP2221-workbench.pyw` script.

From command line:

    cd workbench
    python EasyMCP2221-workbench.pyw

or, to hide console:

    pythonw EasyMCP2221-workbench.pyw

Additionaly, in some Python instalations, you can double click on `EasyMCP2221-workbench.pyw`.

### Linux

On ubuntu, Tkinter library cannot be installed by `pip`. It needs to be installed from system packages.

    sudo apt-get install python3-tk

## MCP2221 connection recovery

If no MCP2221 is connected when the workbench starts, it asks you to connect one and choose **Retry**, or choose **Cancel** to quit. If the device disconnects while the workbench is running, reconnect it and choose **Retry**, or choose **Cancel** to quit. Retry reopens the device and refreshes its status; an interrupted I2C or other operation is not replayed automatically.

## Screenshots

### Main window

The main window uses a tabbed interface to organize the different functionalities.

- **Pins (GPIO/ADC/DAC)**: The classic view to control the four GP ports.
- **I2C Terminal**: Interactive terminal to read from and write to I2C slave devices.
- **UART Terminal**: Serial terminal to communicate via the built-in USB-to-UART bridge.
- **Settings**: Tool to customize the chip's internal flash settings, including USB descriptors (Manufacturer, Product, Serial) and hardware IDs (VID, PID).
- **ADC Graph**: Real-time visualization of the three ADC channels.

![screenshot](screenshots/main_window.png)

### Top frame

The top frame shows device strings and allows configuring basic chip settings like ADC and DAC references.

![screenshot](screenshots/top_frame.png)

- The **Quit** button terminates the application.
- **Reset** resets the device and reloads stored configuration.
- **I2C Scan** performs an I2C bus scanning and displays found devices.

### I2C Terminal

The I2C Terminal supports 16 named commands for each device profile. Each command can use direct or register mode and perform a write, read, or combined write/read. Profiles contain a 7-bit device address, bus speed, register width/byte order, and all 16 commands. Save a profile as JSON, import profiles, and switch between imported profiles from the profile menu; unsaved edits are confirmed before switching.

Write bytes can be entered as space- or comma-separated hexadecimal values, for example `01 0A FF`. Register addresses support 1–4 bytes and either byte order. A register read writes the register address without a STOP and then reads with a repeated START (`I2C_write(..., 'nonstop')` followed by `I2C_read(..., 'restart')`). Direct combined transfers similarly use a repeated START between the write and read phases.

Custom data fields are configured as JSON in each command. A write layout is a list of field objects and the physical write values are an object keyed by field name. For example:

```json
[
  {"name": "temperature", "bytes": 2, "signed": true, "scale": 0.1, "offset": 0, "endian": "big", "unit": "C"}
]
```

```json
{"temperature": 23.5}
```

The raw integer is calculated as `(physical value - offset) / scale` and rounded to the nearest integer; read values use `raw * scale + offset`. Write layouts are consumed in order. In Direct mode, register address, width, and byte order controls are disabled because they do not apply.

Each read-result row has one JSON field definition. The table shows its JSON, raw value, and scaled value after a read; select a row to edit it, or use **New**, **Add Row**, **Update Row**, and **Remove Row** to manage definitions. A default one-byte `Value` row is included, and the terminal displays write/read JSON examples beside the editors. For example, this definition reads an unsigned 12-bit measurement starting at register `0x10`, using two bytes:

```json
{
  "name": "measurement",
  "register": "0x10",
  "bits": 12,
  "signed": false,
  "scale": 0.1,
  "offset": 0,
  "endian": "big",
  "unit": "V"
}
```

In Register mode, `register` is the field's register address. The terminal subtracts the command's starting register to find the field's byte position within the single contiguous read; the field cannot start before that register, and its bytes must fit inside the configured read length. In Direct mode, use `byte_offset` instead, such as `"byte_offset": 0`. If neither address key is present, fields keep the legacy sequential layout. `bits` specifies the field width; use optional `bit_offset` to select a bit slice within the required bytes. Signed fields use two's-complement representation. Here `offset` is an engineering-value offset, not a byte offset. Raw hexadecimal data and custom write fields are alternatives for a command.

#### JSON field values

Write layout entries and read-field rows use the following field-definition keys. Keys marked optional can be omitted; their defaults are applied automatically.

| Key | Meaning | Default / accepted values |
|---|---|---|
| `name` | Label for the field. For a write layout, this must also be a key in the Physical write values object. Names must be unique within the layout. | Required, non-empty text |
| `bytes` | Number of bytes used to store the field. This is the container width, even when only some bits are meaningful. | `1`, or enough bytes for `bits`; integer from `1` to `8` |
| `bits` | Number of meaningful value bits. On read, this is the initial bit width; `bit_length` overrides it when supplied. | All bits in `bytes`, or `8` bits if `bytes` is omitted; integer from `1` to `64` |
| `bit_length` | Number of bits to encode or extract. Overrides `bits`; the selected range must fit inside `bytes`. | `bits`, or all bits in `bytes` |
| `bit_offset` | Number of low-order bits to skip before encoding or extracting the value. For example, `2` with a length of `3` selects bits 2–4. | `0`; the selected range must fit inside `bytes` |
| `signed` | Whether the field is a signed two's-complement integer. When true, the top selected bit is the sign bit. | `false` |
| `endian` | Byte order used to interpret the field's bytes. | `"big"` or `"little"`; defaults to `"big"` |
| `scale` | Multiplier between the stored integer and the physical value. It must not be zero. | `1` |
| `offset` | Engineering-value offset. Reads calculate `raw * scale + offset`; writes calculate `(physical value - offset) / scale` and round to an integer. It is not a byte or register offset. | `0` |
| `unit` | Descriptive unit appended to a displayed read value, such as `"C"` or `"V"`. It does not affect conversion. | Empty text |
| `register` | Read-field location as a register address. The terminal subtracts the command's starting register to get the byte position in that one contiguous read; available only in Register mode. | Optional non-negative address not before the command's start; cannot be combined with `byte_offset` |
| `byte_offset` | Read-field location as a zero-based byte position in the returned data. Use this in Direct mode. | Optional non-negative byte index; cannot be combined with `register` |

If neither `register` nor `byte_offset` is present, read fields are placed sequentially after the preceding field (the first begins at byte `0`). Explicit locations may overlap. Every read field must fit within the command's configured **Read bytes** length. These location keys do not start extra I2C transactions; they describe fields in the same read result. For writes, layout entries are encoded in list order, and the Physical write values object supplies one numeric value for each entry's `name`.

The address accepts decimal or `0x`-prefixed hexadecimal and is validated as a 7-bit address (`0x00`–`0x7F`). The terminal also validates speeds supported by EasyMCP2221 (47–400 kHz), register widths, hexadecimal bytes, read lengths, field layouts, and conversion ranges before sending a command. Transaction history includes timestamps and bus diagnostics, and can be repeated or exported as JSON.

An I2C scan requires confirmation because address probes can affect some devices. It skips reserved addresses (`0x00`–`0x07` and `0x78`–`0x7F`); after the scan completes, select a discovered address to copy it into the active terminal profile.

### UART Terminal

A simple serial terminal that uses the CDC interface of the MCP2221. It automatically lists available COM ports and supports various baud rates.

### Settings Editor

This tab allows you to customize how your MCP2221 identifies itself to the computer. You can change the Manufacturer, Product, and Serial number strings. Advanced users can also change the USB Vendor ID (VID) and Product ID (PID), as well as power consumption settings.

### ADC Graphing

The ADC Graph tab provides a real-time plot of the analog values from the 3 ADC channels, allowing you to visualize signal changes over time.

### GP function frame

Select the designated function for each of the four GP ports.

![screenshot](screenshots/gp_func.png)

#### GPIO Output

The buttons are red when the output is logic 0 and green otherwise.

![screenshot](screenshots/gp_gpio_out.png)

**Toggle** button toggle the output status.

**Push** button changes the output while it is held down.

#### GPIO input

The label is red when the output is logic 0 and green otherwise.

![screenshot](screenshots/gp_gpio_in.png)

#### ADC and DAC

MCP2221 has three channel ADC.

![screenshot](screenshots/gp_adc.png)

When the reference is VDD, the value is shown as a percentage of the VDD. *VDD (5V)* and *VDD (3.3V)* virtual references are provided for easy reading when the device is powered with 5V or 3.3V supply.

![screenshot](screenshots/vrefs.png)

MCP2221 has only one DAC.

![screenshot](screenshots/gp_dac.png)


#### Clock output

Frequency and duty cycle can be chosen from a set of predefined values.

![screenshot](screenshots/gp_clk_out.png)

#### Interrupt on change

![screenshot](screenshots/gp_ioc.png)

### I2C scan

![screenshot](screenshots/i2c_scan.png)


## Compilation

To compile:

    pyinstaller EasyMCP2221-workbench.spec


Note *pyinstaller-action-windows* requires spec file with the sources.

Command line to regenerate spec file:

    pyinstaller \
      --onefile \
      -w \
      --icon=assets/icon.ico \
      --add-data="assets/icon.ico;assets" \
      --add-data="assets/icon.png;assets" \
      -n "EasyMCP2221-workbench" \
      EasyMCP2221-workbench.pyw



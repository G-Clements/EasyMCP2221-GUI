import json
import math
from copy import deepcopy
from pathlib import Path


COMMAND_COUNT = 16
PROFILE_VERSION = 1
MIN_I2C_SPEED = 47_000
MAX_I2C_SPEED = 400_000
MAX_READ_LENGTH = 65_535


class I2CValidationError(ValueError):
    pass


def _integer(value, label, minimum=None, maximum=None):
    if isinstance(value, bool):
        raise I2CValidationError(f"{label} must be an integer")
    try:
        if isinstance(value, str):
            text = value.strip()
            value = int(text, 16 if text.lower().startswith("0x") else 10)
        else:
            original = value
            value = int(original)
            if value != original:
                raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise I2CValidationError(f"{label} must be an integer")
    if minimum is not None and value < minimum:
        raise I2CValidationError(f"{label} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise I2CValidationError(f"{label} must be no greater than {maximum}")
    return value


def _number(value, label):
    if isinstance(value, bool):
        raise I2CValidationError(f"{label} must be a number")
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        raise I2CValidationError(f"{label} must be a number")
    if not math.isfinite(value):
        raise I2CValidationError(f"{label} must be finite")
    return value


def parse_address(value):
    return _integer(value, "I2C address", 0, 0x7F)


def parse_hex_bytes(value):
    if isinstance(value, bytes):
        return value
    if not isinstance(value, str):
        raise I2CValidationError("Write data must be hexadecimal bytes")
    text = value.strip().replace(",", " ")
    if not text:
        return b""
    result = []
    for token in text.split():
        try:
            byte = int(token, 16)
        except ValueError:
            raise I2CValidationError(f"Invalid hexadecimal byte: {token}")
        if not 0 <= byte <= 0xFF:
            raise I2CValidationError(f"Hexadecimal byte is out of range: {token}")
        result.append(byte)
    return bytes(result)


def _default_command(index):
    return {
        "name": f"Command {index + 1}",
        "mode": "direct",
        "operation": "read",
        "register": 0,
        "register_width": 1,
        "register_endian": "big",
        "data_hex": "",
        "read_length": 1,
        "write_fields": [],
        "write_values": {},
        "read_fields": [{
            "name": "Value",
            "byte_offset": 0,
            "bits": 8,
            "signed": False,
            "scale": 1,
            "offset": 0,
            "endian": "big",
            "unit": "",
        }],
    }


def default_profile(name="Default", address=0x50, speed=100_000):
    return validate_profile({
        "version": PROFILE_VERSION,
        "name": name,
        "address": address,
        "speed": speed,
        "commands": [_default_command(index) for index in range(COMMAND_COUNT)],
    })


def _validate_fields(fields, label):
    if not isinstance(fields, list):
        raise I2CValidationError(f"{label} must be a list of field definitions")
    normalized = []
    names = set()
    for index, field in enumerate(fields):
        if not isinstance(field, dict):
            raise I2CValidationError(f"{label} field {index + 1} must be an object")
        name = str(field.get("name", "")).strip()
        if not name:
            raise I2CValidationError(f"{label} field {index + 1} needs a name")
        if name in names:
            raise I2CValidationError(f"{label} field names must be unique: {name}")
        names.add(name)
        bit_count = field.get("bits")
        if bit_count is not None:
            bit_count = _integer(bit_count, f"{name} bit width", 1, 64)
        default_bytes = (bit_count + 7) // 8 if bit_count is not None else 1
        size = _integer(field.get("bytes", default_bytes), f"{name} byte width", 1, 8)
        signed = field.get("signed", False)
        if not isinstance(signed, bool):
            raise I2CValidationError(f"{name} signed must be true or false")
        endian = field.get("endian", "big")
        if endian not in ("big", "little"):
            raise I2CValidationError(f"{name} endian must be 'big' or 'little'")
        scale = _number(field.get("scale", 1), f"{name} scale")
        if scale == 0:
            raise I2CValidationError(f"{name} scale cannot be zero")
        offset = _number(field.get("offset", 0), f"{name} offset")
        bit_offset = _integer(field.get("bit_offset", 0), f"{name} bit offset", 0, size * 8 - 1)
        bit_length = _integer(field.get("bit_length", bit_count or size * 8), f"{name} bit length", 1, size * 8)
        if bit_offset + bit_length > size * 8:
            raise I2CValidationError(f"{name} bit range exceeds its byte width")
        if "register" in field and "byte_offset" in field:
            raise I2CValidationError(f"{name} cannot define both register and byte_offset")
        normalized_field = {
            "name": name,
            "bytes": size,
            "bits": bit_length,
            "bit_length": bit_length,
            "signed": signed,
            "endian": endian,
            "scale": scale,
            "offset": offset,
            "unit": str(field.get("unit", "")),
            "bit_offset": bit_offset,
        }
        if "register" in field:
            normalized_field["register"] = _integer(field["register"], f"{name} register address", 0, 0xFFFFFFFF)
        if "byte_offset" in field:
            normalized_field["byte_offset"] = _integer(field["byte_offset"], f"{name} byte offset", 0, MAX_READ_LENGTH)
        normalized.append(normalized_field)
    return normalized


def _field_data_offset(field, sequential_offset, mode, start_register):
    if "register" in field:
        if mode != "register" or start_register is None:
            raise I2CValidationError(f"{field['name']} register addresses require register mode")
        offset = field["register"] - start_register
        if offset < 0:
            raise I2CValidationError(f"{field['name']} register address precedes the read start register")
        return offset
    return field.get("byte_offset", sequential_offset)


def _validate_command(command, index):
    if not isinstance(command, dict):
        raise I2CValidationError(f"Command {index + 1} must be an object")
    result = _default_command(index)
    result.update({key: deepcopy(value) for key, value in command.items() if key in result})
    result["name"] = str(result["name"]).strip() or f"Command {index + 1}"
    if result["mode"] not in ("direct", "register"):
        raise I2CValidationError(f"{result['name']}: mode must be direct or register")
    if result["operation"] not in ("write", "read", "write_read"):
        raise I2CValidationError(f"{result['name']}: operation must be write, read, or write_read")
    if result["mode"] == "register":
        result["register"] = _integer(result["register"], f"{result['name']} register", 0, 0xFFFFFFFF)
        result["register_width"] = _integer(result["register_width"], f"{result['name']} register width", 1, 4)
        if result["register_endian"] not in ("big", "little"):
            raise I2CValidationError(f"{result['name']}: register endian must be 'big' or 'little'")
        if result["register"] >= 1 << (8 * result["register_width"]):
            raise I2CValidationError(f"{result['name']}: register does not fit its configured width")
    else:
        try:
            result["register"] = _integer(result["register"], f"{result['name']} register", 0, 0xFFFFFFFF)
        except I2CValidationError:
            result["register"] = 0
        try:
            result["register_width"] = _integer(result["register_width"], f"{result['name']} register width", 1, 4)
        except I2CValidationError:
            result["register_width"] = 1
        if result["register_endian"] not in ("big", "little"):
            result["register_endian"] = "big"
    result["data_hex"] = result["data_hex"] if isinstance(result["data_hex"], str) else str(result["data_hex"])
    parse_hex_bytes(result["data_hex"])
    result["read_length"] = _integer(result["read_length"], f"{result['name']} read length", 1, MAX_READ_LENGTH)
    result["write_fields"] = _validate_fields(result["write_fields"], f"{result['name']} write")
    result["read_fields"] = _validate_fields(result["read_fields"], f"{result['name']} read")
    sequential_offset = 0
    for field in result["read_fields"]:
        data_offset = _field_data_offset(field, sequential_offset, result["mode"], result["register"])
        if data_offset + field["bytes"] > result["read_length"]:
            raise I2CValidationError(f"{result['name']}: {field['name']} extends beyond the configured read length")
        sequential_offset = data_offset + field["bytes"]
    if not isinstance(result["write_values"], dict):
        raise I2CValidationError(f"{result['name']} write values must be an object")
    if result["write_fields"] and result["data_hex"].strip():
        raise I2CValidationError(f"{result['name']}: use either raw write data or write fields, not both")
    field_names = {field["name"] for field in result["write_fields"]}
    if result["write_values"] and not field_names:
        raise I2CValidationError(f"{result['name']}: write values need a write field layout")
    for field_name, value in result["write_values"].items():
        if not isinstance(field_name, str) or field_name not in field_names:
            raise I2CValidationError(f"{result['name']}: unknown write field value: {field_name}")
        _number(value, f"{field_name} value")
    return result


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise I2CValidationError("Profile must be a JSON object")
    version = _integer(profile.get("version", PROFILE_VERSION), "Profile version", 1, PROFILE_VERSION)
    commands = profile.get("commands")
    if not isinstance(commands, list) or len(commands) != COMMAND_COUNT:
        raise I2CValidationError(f"A profile must contain exactly {COMMAND_COUNT} commands")
    name = str(profile.get("name", "")).strip()
    if not name:
        raise I2CValidationError("Profile needs a name")
    return {
        "version": version,
        "name": name,
        "address": parse_address(profile.get("address", 0x50)),
        "speed": _integer(profile.get("speed", 100_000), "I2C speed", MIN_I2C_SPEED, MAX_I2C_SPEED),
        "commands": [_validate_command(command, index) for index, command in enumerate(commands)],
    }


def encode_fields(fields, values):
    normalized = _validate_fields(fields, "Write")
    if not isinstance(values, dict):
        raise I2CValidationError("Write field values must be an object")
    expected_names = {field["name"] for field in normalized}
    unknown_names = set(values) - expected_names
    if unknown_names:
        raise I2CValidationError("Unknown write field: " + ", ".join(sorted(str(name) for name in unknown_names)))
    encoded = bytearray()
    for field in normalized:
        name = field["name"]
        if name not in values:
            raise I2CValidationError(f"Missing value for write field: {name}")
        physical = _number(values[name], f"{name} value")
        raw = round((physical - field["offset"]) / field["scale"])
        bits = field["bit_length"]
        if field["signed"]:
            minimum, maximum = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
        else:
            minimum, maximum = 0, (1 << bits) - 1
        if raw < minimum or raw > maximum:
            raise I2CValidationError(f"{name} raw value {raw} is outside the {bits}-bit range")
        raw_bits = raw & ((1 << bits) - 1)
        container = raw_bits << field["bit_offset"]
        encoded.extend(container.to_bytes(field["bytes"], field["endian"], signed=False))
    return bytes(encoded)


def decode_fields(data, fields, start_register=None, mode=None):
    normalized = _validate_fields(fields, "Read")
    if not isinstance(data, (bytes, bytearray)):
        raise I2CValidationError("Read data must be bytes")
    mode = mode or ("register" if start_register is not None else "direct")
    sequential_offset = 0
    result = []
    for field in normalized:
        size = field["bytes"]
        offset = _field_data_offset(field, sequential_offset, mode, start_register)
        if offset + size > len(data):
            raise I2CValidationError(f"Read returned {len(data)} bytes but {field['name']} needs bytes {offset}–{offset + size - 1}")
        container = int.from_bytes(data[offset:offset + size], field["endian"], signed=False)
        sequential_offset = offset + size
        raw = (container >> field["bit_offset"]) & ((1 << field["bit_length"]) - 1)
        if field["signed"] and raw & (1 << (field["bit_length"] - 1)):
            raw -= 1 << field["bit_length"]
        value = raw * field["scale"] + field["offset"]
        display_value = format(value, ".12g")
        unit = field["unit"]
        result.append({
            "name": field["name"],
            "raw": raw,
            "value": value,
            "unit": unit,
            "formatted": f"{display_value} {unit}".strip(),
        })
    return result


def _command_write_data(command):
    if command["write_fields"]:
        return encode_fields(command["write_fields"], command["write_values"])
    return parse_hex_bytes(command["data_hex"])


def execute_command(device, profile, command_index):
    profile = validate_profile(profile)
    index = _integer(command_index, "Command number", 0, COMMAND_COUNT - 1)
    command = profile["commands"][index]
    operation = command["operation"]
    address = profile["address"]
    write_data = b""
    if operation in ("write", "write_read"):
        write_data = _command_write_data(command)
        if not write_data and command["mode"] == "direct":
            raise I2CValidationError(f"{command['name']}: direct writes need at least one data byte")

    register_data = b""
    if command["mode"] == "register":
        register_data = command["register"].to_bytes(
            command["register_width"], command["register_endian"]
        )

    write_payload = register_data + write_data
    read_data = None
    decoded = []
    device.I2C_speed(profile["speed"])
    if operation == "write":
        device.I2C_write(address, write_payload)
    elif operation == "read":
        if register_data:
            device.I2C_write(address, register_data, "nonstop")
            read_data = device.I2C_read(address, command["read_length"], "restart")
        else:
            read_data = device.I2C_read(address, command["read_length"])
    else:
        if write_payload:
            device.I2C_write(address, write_payload, "nonstop")
            read_data = device.I2C_read(address, command["read_length"], "restart")
        else:
            read_data = device.I2C_read(address, command["read_length"])

    if read_data is not None and command["read_fields"]:
        decoded = decode_fields(
            read_data,
            command["read_fields"],
            command["register"] if command["mode"] == "register" else None,
            command["mode"],
        )
    return {
        "address": address,
        "mode": command["mode"],
        "operation": operation,
        "write_data": write_payload if operation in ("write", "write_read") else register_data,
        "read_data": read_data,
        "decoded": decoded,
    }


def load_profile(path):
    try:
        with Path(path).open("r", encoding="utf-8") as profile_file:
            profile = json.load(profile_file)
    except (OSError, json.JSONDecodeError) as error:
        raise I2CValidationError(f"Could not load profile: {error}")
    return validate_profile(profile)


def save_profile(profile, path):
    normalized = validate_profile(profile)
    try:
        with Path(path).open("w", encoding="utf-8") as profile_file:
            json.dump(normalized, profile_file, indent=2, ensure_ascii=False, allow_nan=False)
            profile_file.write("\n")
    except (OSError, TypeError, ValueError) as error:
        raise I2CValidationError(f"Could not save profile: {error}")
import tempfile
import unittest
from pathlib import Path

from I2C_model import (
    COMMAND_COUNT,
    I2CValidationError,
    default_profile,
    decode_fields,
    encode_fields,
    execute_command,
    load_profile,
    parse_address,
    save_profile,
    validate_profile,
)


class FakeDevice:
    def __init__(self, response=b"\x01\x02"):
        self.response = response
        self.calls = []

    def I2C_speed(self, speed):
        self.calls.append(("speed", speed))

    def I2C_write(self, address, data, kind="regular"):
        self.calls.append(("write", address, data, kind))

    def I2C_read(self, address, size=1, kind="regular"):
        self.calls.append(("read", address, size, kind))
        return self.response[:size]


class I2CModelTests(unittest.TestCase):
    def test_address_accepts_decimal_or_hex_and_rejects_out_of_range(self):
        self.assertEqual(parse_address("080"), 80)
        self.assertEqual(parse_address("0x50"), 0x50)
        with self.assertRaises(I2CValidationError):
            parse_address("128")

    def test_default_profile_has_sixteen_valid_commands_and_round_trips(self):
        profile = default_profile()
        self.assertEqual(len(profile["commands"]), COMMAND_COUNT)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sensor.json"
            save_profile(profile, path)
            self.assertEqual(load_profile(path), profile)

    def test_register_row_definitions_round_trip_in_profiles(self):
        profile = default_profile()
        profile["commands"][0]["mode"] = "register"
        profile["commands"][0]["register"] = 0x10
        profile["commands"][0]["read_length"] = 2
        profile["commands"][0]["read_fields"] = [
            {"name": "flags", "register": "0x11", "bits": 4, "signed": False, "scale": 1, "offset": 0},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sensor.json"
            save_profile(profile, path)
            loaded = load_profile(path)

        self.assertEqual(loaded["commands"][0]["read_fields"][0]["register"], 0x11)
        self.assertEqual(loaded["commands"][0]["read_fields"][0]["bits"], 4)

    def test_legacy_empty_read_layout_is_preserved(self):
        profile = default_profile()
        profile["commands"][0]["read_fields"] = []

        loaded = validate_profile(profile)

        self.assertEqual(loaded["commands"][0]["read_fields"], [])

    def test_profile_rejects_bad_address_command_count_and_speed(self):
        profile = default_profile()
        profile["address"] = 0x80
        with self.assertRaises(I2CValidationError):
            validate_profile(profile)

        profile = default_profile()
        profile["commands"].pop()
        with self.assertRaises(I2CValidationError):
            validate_profile(profile)

        profile = default_profile()
        profile["speed"] = 10_000
        with self.assertRaises(I2CValidationError):
            validate_profile(profile)

        profile = default_profile()
        profile["speed"] = 100_000.5
        with self.assertRaises(I2CValidationError):
            validate_profile(profile)

    def test_scaled_signed_fields_encode_and_decode(self):
        layout = [
            {"name": "temperature", "bytes": 2, "signed": True, "scale": 0.1, "unit": "C", "endian": "big"}
        ]
        encoded = encode_fields(layout, {"temperature": -12.3})
        self.assertEqual(encoded, b"\xFF\x85")
        result = decode_fields(encoded, layout)[0]
        self.assertEqual(result["raw"], -123)
        self.assertAlmostEqual(result["value"], -12.3)
        self.assertEqual(result["unit"], "C")

    def test_bit_fields_are_extracted_and_invalid_values_rejected(self):
        layout = [
            {"name": "ready", "bytes": 1, "bit_offset": 7, "bit_length": 1},
            {"name": "mode", "bytes": 1, "bit_offset": 0, "bit_length": 3},
        ]
        values = decode_fields(b"\x81\x05", layout)
        self.assertEqual([field["raw"] for field in values], [1, 5])
        with self.assertRaises(I2CValidationError):
            encode_fields([{"name": "sample", "bytes": 1, "signed": True}], {"sample": 128})
        with self.assertRaises(I2CValidationError):
            decode_fields(b"", layout)

    def test_read_fields_map_registers_and_bits_within_one_contiguous_read(self):
        profile = default_profile()
        command = profile["commands"][0]
        command.update({
            "mode": "register",
            "operation": "read",
            "register": 0x10,
            "register_width": 1,
            "read_length": 4,
            "read_fields": [
                {"name": "status", "register": "0x10", "bits": 4, "scale": 0.5},
                {"name": "counter", "register": "0x12", "bits": 16, "endian": "big"},
            ],
        })
        device = FakeDevice(b"\x0B\xAA\x01\x02")

        result = execute_command(device, profile, 0)

        self.assertEqual([field["raw"] for field in result["decoded"]], [11, 258])
        self.assertEqual([field["value"] for field in result["decoded"]], [5.5, 258])
        self.assertEqual(device.calls, [
            ("speed", 100_000),
            ("write", 0x50, b"\x10", "nonstop"),
            ("read", 0x50, 4, "restart"),
        ])

    def test_register_field_outside_read_range_fails_before_hardware(self):
        profile = default_profile()
        profile["commands"][0].update({
            "mode": "register",
            "operation": "read",
            "register": 0x10,
            "register_width": 1,
            "read_length": 2,
            "read_fields": [{"name": "late", "register": "0x12", "bits": 8}],
        })
        device = FakeDevice()

        with self.assertRaises(I2CValidationError):
            execute_command(device, profile, 0)

        self.assertEqual(device.calls, [])

    def test_legacy_sequential_read_layout_remains_supported(self):
        layout = [{"name": "first", "bytes": 1}, {"name": "second", "bytes": 2}]

        result = decode_fields(b"\x01\x02\x03", layout)

        self.assertEqual([field["raw"] for field in result], [1, 0x0203])

    def test_register_read_uses_nonstop_write_then_repeated_start(self):
        profile = default_profile()
        command = profile["commands"][0]
        command.update({
            "mode": "register",
            "operation": "read",
            "register": 0x1234,
            "register_width": 2,
            "read_length": 2,
        })
        device = FakeDevice()

        result = execute_command(device, profile, 0)

        self.assertEqual(result["read_data"], b"\x01\x02")
        self.assertEqual(device.calls, [
            ("speed", 100_000),
            ("write", 0x50, b"\x12\x34", "nonstop"),
            ("read", 0x50, 2, "restart"),
        ])

    def test_register_write_combines_address_and_payload(self):
        profile = default_profile()
        profile["commands"][0].update({
            "mode": "register",
            "operation": "write",
            "register": 0x1234,
            "register_width": 2,
            "data_hex": "AA 55",
        })
        device = FakeDevice()

        result = execute_command(device, profile, 0)

        self.assertEqual(result["write_data"], b"\x12\x34\xAA\x55")
        self.assertEqual(device.calls, [
            ("speed", 100_000),
            ("write", 0x50, b"\x12\x34\xAA\x55", "regular"),
        ])

    def test_invalid_command_fails_before_touching_device(self):
        profile = default_profile()
        profile["commands"][0].update({"operation": "write", "data_hex": "100"})
        device = FakeDevice()
        with self.assertRaises(I2CValidationError):
            execute_command(device, profile, 0)
        self.assertEqual(device.calls, [])


if __name__ == "__main__":
    unittest.main()
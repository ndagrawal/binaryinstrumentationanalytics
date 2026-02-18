#!/usr/bin/env python3
"""
Unit tests for Mach-O parser.
"""

import unittest
import os
import struct
from pathlib import Path

from binary_tools.macho_parser import MachOParser, MachOError, MachOMagic, CPUType


class TestMachOParser(unittest.TestCase):

    def setUp(self):
        """Set up a dummy Mach-O file for testing."""
        self.test_dir = Path("/tmp/macho_test")
        self.test_dir.mkdir(exist_ok=True)
        self.binary_path = self.test_dir / "test_binary"

    def tearDown(self):
        """Clean up test files."""
        if self.binary_path.exists():
            self.binary_path.unlink()
        self.test_dir.rmdir()

    def create_dummy_macho(self, is_64bit=True, ncmds=2, sizeofcmds=200):
        """Creates a simplified dummy Mach-O binary for testing."""
        header_format = '<IIIIIIII' if is_64bit else '<IIIIIII'
        magic = MachOMagic.MH_MAGIC_64 if is_64bit else MachOMagic.MH_MAGIC
        header_size = 32 if is_64bit else 28

        header = struct.pack(
            header_format,
            magic,              # magic
            CPUType.CPU_TYPE_ARM64, # cputype
            3,                  # cpusubtype
            2,                  # filetype (MH_EXECUTE)
            ncmds,              # ncmds
            sizeofcmds,         # sizeofcmds
            0x200000,           # flags (MH_PIE)
            *( (0,) if is_64bit else () ) # reserved
        )

        # Create dummy load commands
        lc1 = struct.pack('<II', 1, 50) + b'\x00' * 42 # LC_SEGMENT
        lc2 = struct.pack('<II', 2, 150) + b'\x00' * 142 # LC_SYMTAB

        with open(self.binary_path, "wb") as f:
            f.write(header)
            f.write(lc1)
            f.write(lc2)
            f.write(b'\x00' * 1000) # Dummy content

    def test_parse_header_64bit(self):
        """Test parsing a 64-bit Mach-O header."""
        self.create_dummy_macho(is_64bit=True, ncmds=5, sizeofcmds=300)
        parser = MachOParser(str(self.binary_path))

        self.assertIsNotNone(parser.header)
        self.assertEqual(parser.header.magic, MachOMagic.MH_MAGIC_64)
        self.assertTrue(parser.header.is_64bit)
        self.assertEqual(parser.header.cputype, CPUType.CPU_TYPE_ARM64)
        self.assertEqual(parser.header.ncmds, 5)
        self.assertEqual(parser.header.sizeofcmds, 300)
        self.assertTrue(parser.header.is_pie)

    def test_invalid_magic(self):
        """Test that an invalid magic number raises an error."""
        with open(self.binary_path, "wb") as f:
            f.write(b'\xDE\xAD\xBE\xEF' * 8)

        with self.assertRaises(MachOError):
            MachOParser(str(self.binary_path))

    def test_file_too_small(self):
        """Test that a file smaller than the header raises an error."""
        with open(self.binary_path, "wb") as f:
            f.write(b'\x00' * 20)

        with self.assertRaises(MachOError):
            MachOParser(str(self.binary_path))

    def test_parse_load_commands(self):
        """Test parsing of load commands."""
        self.create_dummy_macho(ncmds=2, sizeofcmds=160)
        # Overwrite with more specific LC data
        header = struct.pack('<IIIIIIII', MachOMagic.MH_MAGIC_64, CPUType.CPU_TYPE_ARM64, 3, 2, 2, 160, 0, 0)
        lc1 = struct.pack('<II', 0x19, 72) + b'__TEXT\x00'*16 + b'\x00'*40 # LC_SEGMENT_64
        lc2 = struct.pack('<II', 0xC, 88) + b'\x00'*80 # LC_LOAD_DYLIB

        with open(self.binary_path, "wb") as f:
            f.write(header)
            f.write(lc1)
            f.write(lc2)

        parser = MachOParser(str(self.binary_path))

        self.assertEqual(len(parser.load_commands), 2)
        self.assertEqual(parser.load_commands[0].cmd, 0x19) # LC_SEGMENT_64
        self.assertEqual(parser.load_commands[0].cmdsize, 72)
        self.assertEqual(parser.load_commands[1].cmd, 0xC) # LC_LOAD_DYLIB
        self.assertEqual(parser.load_commands[1].cmdsize, 88)
        self.assertIn('__TEXT', parser.segments)


if __name__ == '__main__':
    # Add binary_tools to path to run tests directly
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
    unittest.main()

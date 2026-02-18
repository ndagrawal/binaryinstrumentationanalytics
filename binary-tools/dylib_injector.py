#!/usr/bin/env python3
"""
LC_LOAD_DYLIB Injector

Injects analytics framework into iOS binaries by inserting LC_LOAD_DYLIB
load command into the Mach-O header.

This modifies the binary to load ZTAnalytics.framework at launch time,
enabling automatic instrumentation without source code access.
"""

import struct
import shutil
from pathlib import Path
from typing import Optional
from macho_parser import MachOParser, LoadCommandType


class DylibInjector:
    """
    Inject LC_LOAD_DYLIB load command into Mach-O binary.
    
    Process:
    1. Parse existing Mach-O structure
    2. Create new LC_LOAD_DYLIB command for analytics framework
    3. Insert command after existing load commands
    4. Update header (ncmds, sizeofcmds)
    5. Adjust offsets in subsequent load commands
    6. Write modified binary
    """
    
    def __init__(self, parser: MachOParser):
        self.parser = parser
        self.data = bytearray(parser.data)
    
    def inject_dylib(self, dylib_path: str) -> bytes:
        """
        Inject LC_LOAD_DYLIB command for specified dylib path.
        
        Args:
            dylib_path: Path to dylib to load (e.g., "@executable_path/Frameworks/ZTAnalytics.framework/ZTAnalytics")
        
        Returns:
            Modified binary data
        """
        # Check if dylib already loaded
        if self._is_dylib_loaded(dylib_path):
            print(f"Warning: {dylib_path} already loaded, skipping injection")
            return bytes(self.data)
        
        # Create LC_LOAD_DYLIB command
        lc_data = self._create_load_dylib_command(dylib_path)
        lc_size = len(lc_data)
        
        # Find insertion point (after last load command)
        insert_offset = 32 + self.parser.header.sizeofcmds
        
        # Insert the load command
        self.data[insert_offset:insert_offset] = lc_data
        
        # Update header
        self._update_header(lc_size)
        
        # Adjust offsets in subsequent load commands
        self._adjust_offsets(insert_offset, lc_size)
        
        return bytes(self.data)
    
    def _is_dylib_loaded(self, dylib_path: str) -> bool:
        """Check if dylib is already in load commands"""
        for dylib in self.parser.dylibs:
            if dylib_path in dylib.name or dylib.name in dylib_path:
                return True
        return False
    
    def _create_load_dylib_command(self, dylib_path: str) -> bytes:
        """
        Create LC_LOAD_DYLIB load command structure.
        
        struct dylib_command {
            uint32_t cmd;                   // LC_LOAD_DYLIB
            uint32_t cmdsize;               // Total size
            struct dylib {
                uint32_t name_offset;       // Offset to name string
                uint32_t timestamp;         // 2 = current version
                uint32_t current_version;   // X.Y.Z packed
                uint32_t compatibility_version;
            } dylib;
            char name[];                    // Null-terminated path
        };
        """
        # Encode dylib path
        name_bytes = dylib_path.encode('utf-8') + b'\x00'
        
        # Calculate size (must be 8-byte aligned)
        base_size = 24  # cmd + cmdsize + dylib struct
        name_size = len(name_bytes)
        total_size = base_size + name_size
        
        # Align to 8 bytes
        if total_size % 8 != 0:
            padding = 8 - (total_size % 8)
            name_bytes += b'\x00' * padding
            total_size += padding
        
        # Build command
        cmd = struct.pack('<I', LoadCommandType.LC_LOAD_DYLIB)
        cmdsize = struct.pack('<I', total_size)
        name_offset = struct.pack('<I', 24)  # Offset to name string
        timestamp = struct.pack('<I', 2)     # Current version
        current_version = struct.pack('<I', 0x00010000)  # 1.0.0
        compatibility_version = struct.pack('<I', 0x00010000)  # 1.0.0
        
        return cmd + cmdsize + name_offset + timestamp + current_version + compatibility_version + name_bytes
    
    def _update_header(self, added_size: int):
        """Update Mach-O header with new load command count and size"""
        # Read current values
        ncmds = self.parser.header.ncmds
        sizeofcmds = self.parser.header.sizeofcmds
        
        # Update values
        new_ncmds = ncmds + 1
        new_sizeofcmds = sizeofcmds + added_size
        
        # Write to header (offsets 16 and 20 in 64-bit header)
        struct.pack_into('<I', self.data, 16, new_ncmds)
        struct.pack_into('<I', self.data, 20, new_sizeofcmds)
    
    def _adjust_offsets(self, insert_offset: int, added_size: int):
        """
        Adjust file offsets in load commands that come after insertion point.
        
        LC_SEGMENT_64, LC_SYMTAB, LC_DYSYMTAB, etc. contain file offsets
        that need to be incremented by added_size.
        """
        offset = 32  # Start of load commands
        
        for lc in self.parser.load_commands:
            if lc.offset >= insert_offset:
                # This load command is after insertion, skip
                offset += lc.cmdsize
                continue
            
            # Adjust offsets within this load command
            if lc.cmd == LoadCommandType.LC_SEGMENT_64:
                self._adjust_segment_offset(lc.offset, added_size)
            elif lc.cmd == LoadCommandType.LC_SYMTAB:
                self._adjust_symtab_offset(lc.offset, added_size)
            elif lc.cmd == LoadCommandType.LC_DYSYMTAB:
                self._adjust_dysymtab_offset(lc.offset, added_size)
            elif lc.cmd in (LoadCommandType.LC_CODE_SIGNATURE,
                          LoadCommandType.LC_FUNCTION_STARTS,
                          LoadCommandType.LC_DATA_IN_CODE):
                self._adjust_linkedit_data_offset(lc.offset, added_size)
            
            offset += lc.cmdsize
    
    def _adjust_segment_offset(self, lc_offset: int, added_size: int):
        """Adjust LC_SEGMENT_64 file offset"""
        # Read fileoff (offset 32 in segment_command_64)
        fileoff = struct.unpack_from('<Q', self.data, lc_offset + 32)[0]
        
        # Only adjust if fileoff is after insertion point
        if fileoff > 0:
            new_fileoff = fileoff + added_size
            struct.pack_into('<Q', self.data, lc_offset + 32, new_fileoff)
    
    def _adjust_symtab_offset(self, lc_offset: int, added_size: int):
        """Adjust LC_SYMTAB offsets"""
        # symoff at offset 8, stroff at offset 16
        symoff = struct.unpack_from('<I', self.data, lc_offset + 8)[0]
        stroff = struct.unpack_from('<I', self.data, lc_offset + 16)[0]
        
        if symoff > 0:
            struct.pack_into('<I', self.data, lc_offset + 8, symoff + added_size)
        if stroff > 0:
            struct.pack_into('<I', self.data, lc_offset + 16, stroff + added_size)
    
    def _adjust_dysymtab_offset(self, lc_offset: int, added_size: int):
        """Adjust LC_DYSYMTAB offsets"""
        # Multiple offset fields in dysymtab
        offset_fields = [
            8,   # tocoff
            16,  # modtaboff
            24,  # extrefsymoff
            32,  # indirectsymoff
            40,  # extreloff
            48   # locreloff
        ]
        
        for field_offset in offset_fields:
            value = struct.unpack_from('<I', self.data, lc_offset + field_offset)[0]
            if value > 0:
                struct.pack_into('<I', self.data, lc_offset + field_offset, value + added_size)
    
    def _adjust_linkedit_data_offset(self, lc_offset: int, added_size: int):
        """Adjust linkedit_data_command offset (code signature, etc.)"""
        # dataoff at offset 8
        dataoff = struct.unpack_from('<I', self.data, lc_offset + 8)[0]
        if dataoff > 0:
            struct.pack_into('<I', self.data, lc_offset + 8, dataoff + added_size)
    
    def save(self, output_path: str):
        """Save modified binary to file"""
        with open(output_path, 'wb') as f:
            f.write(self.data)


def inject_framework_into_ipa(
    ipa_path: str,
    framework_path: str,
    output_ipa_path: str,
    dylib_load_path: Optional[str] = None
) -> bool:
    """
    Inject analytics framework into IPA file.
    
    Process:
    1. Extract IPA (ZIP archive)
    2. Locate main executable in Payload/*.app/
    3. Inject LC_LOAD_DYLIB into executable
    4. Copy framework to Frameworks/ directory
    5. Re-package IPA
    
    Args:
        ipa_path: Path to input IPA file
        framework_path: Path to ZTAnalytics.framework directory
        output_ipa_path: Path to output IPA file
        dylib_load_path: Custom dylib path (default: @executable_path/Frameworks/ZTAnalytics.framework/ZTAnalytics)
    
    Returns:
        True if successful
    """
    import zipfile
    import tempfile
    import os
    
    # Default dylib load path
    if dylib_load_path is None:
        dylib_load_path = "@executable_path/Frameworks/ZTAnalytics.framework/ZTAnalytics"
    
    # Create temporary directory
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        
        # Extract IPA
        print(f"Extracting {ipa_path}...")
        with zipfile.ZipFile(ipa_path, 'r') as zip_ref:
            zip_ref.extractall(tmpdir_path)
        
        # Find .app directory
        payload_dir = tmpdir_path / "Payload"
        app_dirs = list(payload_dir.glob("*.app"))
        
        if not app_dirs:
            print("Error: No .app directory found in IPA")
            return False
        
        app_dir = app_dirs[0]
        app_name = app_dir.stem
        
        # Find main executable
        executable_path = app_dir / app_name
        if not executable_path.exists():
            print(f"Error: Executable not found: {executable_path}")
            return False
        
        print(f"Found executable: {executable_path}")
        
        # Parse and inject
        print("Injecting LC_LOAD_DYLIB...")
        parser = MachOParser(str(executable_path))
        injector = DylibInjector(parser)
        modified_data = injector.inject_dylib(dylib_load_path)
        
        # Write modified executable
        with open(executable_path, 'wb') as f:
            f.write(modified_data)
        
        # Copy framework to Frameworks/
        frameworks_dir = app_dir / "Frameworks"
        frameworks_dir.mkdir(exist_ok=True)
        
        framework_name = Path(framework_path).name
        dest_framework = frameworks_dir / framework_name
        
        print(f"Copying framework to {dest_framework}...")
        if dest_framework.exists():
            shutil.rmtree(dest_framework)
        shutil.copytree(framework_path, dest_framework)
        
        # Re-package IPA
        print(f"Creating {output_ipa_path}...")
        with zipfile.ZipFile(output_ipa_path, 'w', zipfile.ZIP_DEFLATED) as zip_out:
            for root, dirs, files in os.walk(tmpdir_path):
                for file in files:
                    file_path = Path(root) / file
                    arcname = file_path.relative_to(tmpdir_path)
                    zip_out.write(file_path, arcname)
        
        print("Injection complete!")
        return True


def main():
    """Example usage"""
    import sys
    
    if len(sys.argv) < 3:
        print("Usage:")
        print("  Binary injection:")
        print("    python3 dylib_injector.py <input-binary> <output-binary> <dylib-path>")
        print("  IPA injection:")
        print("    python3 dylib_injector.py <input.ipa> <output.ipa> <framework-dir>")
        sys.exit(1)
    
    input_path = sys.argv[1]
    output_path = sys.argv[2]
    
    if input_path.endswith('.ipa'):
        # IPA injection
        if len(sys.argv) < 4:
            print("Error: Framework path required for IPA injection")
            sys.exit(1)
        
        framework_path = sys.argv[3]
        success = inject_framework_into_ipa(input_path, framework_path, output_path)
        sys.exit(0 if success else 1)
    else:
        # Binary injection
        dylib_path = sys.argv[3] if len(sys.argv) >= 4 else "@executable_path/Frameworks/ZTAnalytics.framework/ZTAnalytics"
        
        parser = MachOParser(input_path)
        injector = DylibInjector(parser)
        
        print(f"Injecting {dylib_path}...")
        modified_data = injector.inject_dylib(dylib_path)
        
        with open(output_path, 'wb') as f:
            f.write(modified_data)
        
        print(f"Modified binary saved to: {output_path}")


if __name__ == '__main__':
    main()

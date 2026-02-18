#!/usr/bin/env python3
"""
Mach-O Binary Parser for iOS Applications

Parses Mach-O (Mach Object) binary format used by iOS applications.
Extracts header, load commands, segments, and Objective-C metadata sections.

Based on Apple's Mach-O format specification and the research paper:
"Zero-Tagging Mobile Analytics for Enterprise iOS Applications Without Source Access"
"""

import struct
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple
from enum import IntEnum


class MachOError(Exception):
    """Base exception for Mach-O parsing errors"""
    pass


# Mach-O Magic Numbers
class MachOMagic(IntEnum):
    MH_MAGIC = 0xFEEDFACE      # 32-bit
    MH_CIGAM = 0xCEFAEDFE      # 32-bit reverse
    MH_MAGIC_64 = 0xFEEDFACF   # 64-bit
    MH_CIGAM_64 = 0xCFFAEDFE   # 64-bit reverse
    FAT_MAGIC = 0xCAFEBABE     # Universal binary
    FAT_CIGAM = 0xBEBAFECA     # Universal binary reverse


# CPU Types
class CPUType(IntEnum):
    CPU_TYPE_ARM = 12
    CPU_TYPE_ARM64 = 0x0100000C
    CPU_TYPE_X86_64 = 0x01000007


# File Types
class MachOFileType(IntEnum):
    MH_OBJECT = 0x1      # Relocatable object file
    MH_EXECUTE = 0x2     # Demand paged executable
    MH_DYLIB = 0x6       # Dynamic library
    MH_BUNDLE = 0x8      # Bundle


# Flags
class MachOFlags(IntEnum):
    MH_PIE = 0x200000              # Position Independent Executable (ASLR)
    MH_NO_HEAP_EXECUTION = 0x1000000


# Load Command Types
class LoadCommandType(IntEnum):
    LC_SEGMENT = 0x1
    LC_SYMTAB = 0x2
    LC_DYSYMTAB = 0xB
    LC_LOAD_DYLIB = 0xC
    LC_ID_DYLIB = 0xD
    LC_LOAD_WEAK_DYLIB = 0x18
    LC_SEGMENT_64 = 0x19
    LC_UUID = 0x1B
    LC_CODE_SIGNATURE = 0x1D
    LC_ENCRYPTION_INFO = 0x21
    LC_DYLD_INFO = 0x22
    LC_DYLD_INFO_ONLY = 0x80000022
    LC_VERSION_MIN_IPHONEOS = 0x25
    LC_FUNCTION_STARTS = 0x26
    LC_MAIN = 0x80000028
    LC_DATA_IN_CODE = 0x29
    LC_SOURCE_VERSION = 0x2A
    LC_ENCRYPTION_INFO_64 = 0x2C
    LC_BUILD_VERSION = 0x32


@dataclass
class MachOHeader:
    """Mach-O header structure (mach_header_64)"""
    magic: int
    cputype: int
    cpusubtype: int
    filetype: int
    ncmds: int          # Number of load commands
    sizeofcmds: int     # Total size of load commands
    flags: int
    reserved: int = 0   # Only in 64-bit
    
    @property
    def is_64bit(self) -> bool:
        return self.magic in (MachOMagic.MH_MAGIC_64, MachOMagic.MH_CIGAM_64)
    
    @property
    def is_pie(self) -> bool:
        """Check if Position Independent Executable (ASLR enabled)"""
        return bool(self.flags & MachOFlags.MH_PIE)


@dataclass
class LoadCommand:
    """Base load command structure"""
    cmd: int
    cmdsize: int
    offset: int  # Offset in file
    data: bytes


@dataclass
class SegmentCommand64:
    """LC_SEGMENT_64 load command"""
    cmd: int
    cmdsize: int
    segname: str
    vmaddr: int
    vmsize: int
    fileoff: int
    filesize: int
    maxprot: int
    initprot: int
    nsects: int
    flags: int
    sections: List['Section64']


@dataclass
class Section64:
    """Section within a segment (section_64)"""
    sectname: str
    segname: str
    addr: int
    size: int
    offset: int
    align: int
    reloff: int
    nreloc: int
    flags: int
    reserved1: int
    reserved2: int
    reserved3: int


@dataclass
class DylibCommand:
    """LC_LOAD_DYLIB command"""
    cmd: int
    cmdsize: int
    name: str
    timestamp: int
    current_version: int
    compatibility_version: int


@dataclass
class SymtabCommand:
    """LC_SYMTAB command"""
    cmd: int
    cmdsize: int
    symoff: int      # Symbol table offset
    nsyms: int       # Number of symbols
    stroff: int      # String table offset
    strsize: int     # String table size


@dataclass
class DysymtabCommand:
    """LC_DYSYMTAB command"""
    cmd: int
    cmdsize: int
    ilocalsym: int
    nlocalsym: int
    iextdefsym: int
    nextdefsym: int
    iundefsym: int
    nundefsym: int
    tocoff: int
    ntoc: int
    modtaboff: int
    nmodtab: int
    extrefsymoff: int
    nextrefsyms: int
    indirectsymoff: int
    nindirectsyms: int
    extreloff: int
    nextrel: int
    locreloff: int
    nlocrel: int


class MachOParser:
    """
    Parser for Mach-O binary format.
    
    Supports 64-bit ARM64 binaries (iOS applications).
    Extracts header, load commands, segments, and Objective-C metadata.
    """
    
    def __init__(self, filepath: str):
        self.filepath = filepath
        with open(filepath, 'rb') as f:
            self.data = f.read()
        
        self.header: Optional[MachOHeader] = None
        self.load_commands: List[LoadCommand] = []
        self.segments: Dict[str, SegmentCommand64] = {}
        self.dylibs: List[DylibCommand] = []
        self.symtab: Optional[SymtabCommand] = None
        self.dysymtab: Optional[DysymtabCommand] = None
        
        self._parse_header()
        self._parse_load_commands()
    
    def _parse_header(self):
        """Parse Mach-O header"""
        if len(self.data) < 32:
            raise MachOError("File too small to be a valid Mach-O binary")
        
        magic = struct.unpack('<I', self.data[0:4])[0]
        
        if magic not in (MachOMagic.MH_MAGIC_64, MachOMagic.MH_CIGAM_64):
            raise MachOError(f"Invalid Mach-O magic: 0x{magic:08X}. Only 64-bit binaries supported.")
        
        # Parse 64-bit header (32 bytes)
        header_data = struct.unpack('<IIIIIIII', self.data[0:32])
        
        self.header = MachOHeader(
            magic=header_data[0],
            cputype=header_data[1],
            cpusubtype=header_data[2],
            filetype=header_data[3],
            ncmds=header_data[4],
            sizeofcmds=header_data[5],
            flags=header_data[6],
            reserved=header_data[7]
        )
        
        if self.header.cputype != CPUType.CPU_TYPE_ARM64:
            raise MachOError(f"Unsupported CPU type: {self.header.cputype}. Only ARM64 supported.")
    
    def _parse_load_commands(self):
        """Parse all load commands"""
        offset = 32  # After header
        
        for _ in range(self.header.ncmds):
            cmd, cmdsize = struct.unpack('<II', self.data[offset:offset+8])
            cmd_data = self.data[offset:offset+cmdsize]
            
            lc = LoadCommand(cmd=cmd, cmdsize=cmdsize, offset=offset, data=cmd_data)
            self.load_commands.append(lc)
            
            # Parse specific command types
            if cmd == LoadCommandType.LC_SEGMENT_64:
                self._parse_segment_64(cmd_data, offset)
            elif cmd in (LoadCommandType.LC_LOAD_DYLIB, 
                        LoadCommandType.LC_LOAD_WEAK_DYLIB,
                        LoadCommandType.LC_ID_DYLIB):
                self._parse_dylib_command(cmd_data)
            elif cmd == LoadCommandType.LC_SYMTAB:
                self._parse_symtab_command(cmd_data)
            elif cmd == LoadCommandType.LC_DYSYMTAB:
                self._parse_dysymtab_command(cmd_data)
            
            offset += cmdsize
    
    def _parse_segment_64(self, cmd_data: bytes, offset: int):
        """Parse LC_SEGMENT_64 command"""
        # segment_command_64 structure
        fields = struct.unpack('<II16sQQQQiiII', cmd_data[:72])
        
        segname = fields[2].rstrip(b'\x00').decode('utf-8', errors='ignore')
        
        segment = SegmentCommand64(
            cmd=fields[0],
            cmdsize=fields[1],
            segname=segname,
            vmaddr=fields[3],
            vmsize=fields[4],
            fileoff=fields[5],
            filesize=fields[6],
            maxprot=fields[7],
            initprot=fields[8],
            nsects=fields[9],
            flags=fields[10],
            sections=[]
        )
        
        # Parse sections
        section_offset = 72
        for i in range(segment.nsects):
            section_data = cmd_data[section_offset:section_offset+80]
            section = self._parse_section_64(section_data)
            segment.sections.append(section)
            section_offset += 80
        
        self.segments[segname] = segment
    
    def _parse_section_64(self, section_data: bytes) -> Section64:
        """Parse section_64 structure"""
        fields = struct.unpack('<16s16sQQIIIIIIII', section_data)
        
        return Section64(
            sectname=fields[0].rstrip(b'\x00').decode('utf-8', errors='ignore'),
            segname=fields[1].rstrip(b'\x00').decode('utf-8', errors='ignore'),
            addr=fields[2],
            size=fields[3],
            offset=fields[4],
            align=fields[5],
            reloff=fields[6],
            nreloc=fields[7],
            flags=fields[8],
            reserved1=fields[9],
            reserved2=fields[10],
            reserved3=fields[11]
        )
    
    def _parse_dylib_command(self, cmd_data: bytes):
        """Parse LC_LOAD_DYLIB command"""
        fields = struct.unpack('<IIIIII', cmd_data[:24])
        
        name_offset = fields[2]
        name_data = cmd_data[name_offset:]
        name = name_data.split(b'\x00')[0].decode('utf-8', errors='ignore')
        
        dylib = DylibCommand(
            cmd=fields[0],
            cmdsize=fields[1],
            name=name,
            timestamp=fields[3],
            current_version=fields[4],
            compatibility_version=fields[5]
        )
        
        self.dylibs.append(dylib)
    
    def _parse_symtab_command(self, cmd_data: bytes):
        """Parse LC_SYMTAB command"""
        fields = struct.unpack('<IIIIII', cmd_data[:24])
        
        self.symtab = SymtabCommand(
            cmd=fields[0],
            cmdsize=fields[1],
            symoff=fields[2],
            nsyms=fields[3],
            stroff=fields[4],
            strsize=fields[5]
        )
    
    def _parse_dysymtab_command(self, cmd_data: bytes):
        """Parse LC_DYSYMTAB command"""
        fields = struct.unpack('<' + 'I' * 20, cmd_data[:80])
        
        self.dysymtab = DysymtabCommand(
            cmd=fields[0],
            cmdsize=fields[1],
            ilocalsym=fields[2],
            nlocalsym=fields[3],
            iextdefsym=fields[4],
            nextdefsym=fields[5],
            iundefsym=fields[6],
            nundefsym=fields[7],
            tocoff=fields[8],
            ntoc=fields[9],
            modtaboff=fields[10],
            nmodtab=fields[11],
            extrefsymoff=fields[12],
            nextrefsyms=fields[13],
            indirectsymoff=fields[14],
            nindirectsyms=fields[15],
            extreloff=fields[16],
            nextrel=fields[17],
            locreloff=fields[18],
            nlocrel=fields[19]
        )
    
    def get_section(self, segname: str, sectname: str) -> Optional[Section64]:
        """Get a specific section by segment and section name"""
        segment = self.segments.get(segname)
        if not segment:
            return None
        
        for section in segment.sections:
            if section.sectname == sectname:
                return section
        
        return None
    
    def read_section_data(self, segname: str, sectname: str) -> Optional[bytes]:
        """Read data from a specific section"""
        section = self.get_section(segname, sectname)
        if not section or section.size == 0:
            return None
        
        return self.data[section.offset:section.offset + section.size]
    
    def read_cstring(self, offset: int) -> str:
        """Read null-terminated C string from offset"""
        end = self.data.find(b'\x00', offset)
        if end == -1:
            return ""
        return self.data[offset:end].decode('utf-8', errors='ignore')
    
    def read_pointer(self, offset: int) -> int:
        """Read 64-bit pointer from offset"""
        return struct.unpack('<Q', self.data[offset:offset+8])[0]
    
    def get_objc_classlist(self) -> List[int]:
        """
        Get list of Objective-C class pointers from __objc_classlist section.
        Returns list of file offsets to class_t structures.
        """
        classlist_data = self.read_section_data('__DATA', '__objc_classlist')
        if not classlist_data:
            classlist_data = self.read_section_data('__DATA_CONST', '__objc_classlist')
        
        if not classlist_data:
            return []
        
        # Each entry is an 8-byte pointer
        num_classes = len(classlist_data) // 8
        pointers = []
        
        for i in range(num_classes):
            ptr = struct.unpack('<Q', classlist_data[i*8:(i+1)*8])[0]
            # Convert VM address to file offset
            file_offset = self._vm_addr_to_file_offset(ptr)
            if file_offset is not None:
                pointers.append(file_offset)
        
        return pointers
    
    def get_objc_selrefs(self) -> List[str]:
        """
        Get list of Objective-C selector references from __objc_selrefs section.
        Returns list of selector strings.
        """
        selrefs_data = self.read_section_data('__DATA', '__objc_selrefs')
        if not selrefs_data:
            selrefs_data = self.read_section_data('__DATA_CONST', '__objc_selrefs')
        
        if not selrefs_data:
            return []
        
        num_selrefs = len(selrefs_data) // 8
        selectors = []
        
        for i in range(num_selrefs):
            ptr = struct.unpack('<Q', selrefs_data[i*8:(i+1)*8])[0]
            file_offset = self._vm_addr_to_file_offset(ptr)
            if file_offset is not None:
                selector = self.read_cstring(file_offset)
                if selector:
                    selectors.append(selector)
        
        return selectors
    
    def _vm_addr_to_file_offset(self, vm_addr: int) -> Optional[int]:
        """Convert virtual memory address to file offset"""
        for segment in self.segments.values():
            if segment.vmaddr <= vm_addr < segment.vmaddr + segment.vmsize:
                offset_in_segment = vm_addr - segment.vmaddr
                return segment.fileoff + offset_in_segment
        return None
    
    def _file_offset_to_vm_addr(self, file_offset: int) -> Optional[int]:
        """Convert file offset to virtual memory address"""
        for segment in self.segments.values():
            if segment.fileoff <= file_offset < segment.fileoff + segment.filesize:
                offset_in_segment = file_offset - segment.fileoff
                return segment.vmaddr + offset_in_segment
        return None
    
    def get_summary(self) -> Dict:
        """Get summary information about the binary"""
        return {
            'filepath': self.filepath,
            'magic': f"0x{self.header.magic:08X}",
            'cputype': self.header.cputype,
            'filetype': self.header.filetype,
            'is_64bit': self.header.is_64bit,
            'is_pie': self.header.is_pie,
            'num_load_commands': self.header.ncmds,
            'num_segments': len(self.segments),
            'num_dylibs': len(self.dylibs),
            'segments': list(self.segments.keys()),
            'dylibs': [d.name for d in self.dylibs]
        }


def main():
    """Example usage"""
    import sys
    import json
    
    if len(sys.argv) < 2:
        print("Usage: python3 macho_parser.py <path-to-binary>")
        sys.exit(1)
    
    parser = MachOParser(sys.argv[1])
    summary = parser.get_summary()
    
    print(json.dumps(summary, indent=2))
    
    # Print Objective-C metadata
    print("\n=== Objective-C Metadata ===")
    
    classlist = parser.get_objc_classlist()
    print(f"Classes found: {len(classlist)}")
    
    selrefs = parser.get_objc_selrefs()
    print(f"Selector references: {len(selrefs)}")
    if selrefs:
        print(f"Sample selectors: {selrefs[:10]}")


if __name__ == '__main__':
    main()

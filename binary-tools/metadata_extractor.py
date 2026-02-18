#!/usr/bin/env python3
"""
Objective-C Metadata Extractor

Extracts Objective-C class hierarchies, method lists, protocols, and ivars
from Mach-O binaries without executing the code.

Reads __objc_classlist, __objc_methnames, __objc_selrefs sections to build
a complete manifest of the application's Objective-C structure.
"""

import struct
import json
from typing import List, Dict, Optional, Set
from dataclasses import dataclass, asdict
from macho_parser import MachOParser


@dataclass
class ObjCMethod:
    """Objective-C method descriptor"""
    name: str           # Selector name
    types: str          # Type encoding
    imp: int            # Implementation address


@dataclass
class ObjCIvar:
    """Objective-C instance variable"""
    name: str
    type: str
    offset: int


@dataclass
class ObjCProperty:
    """Objective-C property"""
    name: str
    attributes: str


@dataclass
class ObjCClass:
    """Objective-C class descriptor"""
    name: str
    superclass: Optional[str]
    methods: List[ObjCMethod]
    ivars: List[ObjCIvar]
    properties: List[ObjCProperty]
    protocols: List[str]
    is_metaclass: bool = False


@dataclass
class AppMetadata:
    """Complete application metadata manifest"""
    bundle_id: str
    ui_framework: str  # "UIKit" or "SwiftUI" or "Mixed"
    total_objc_classes: int
    total_selectors: int
    view_controllers: List[Dict]
    classes: List[ObjCClass]
    all_selectors: Set[str]


class MetadataExtractor:
    """
    Extract Objective-C metadata from Mach-O binary.
    
    Walks __objc_classlist to enumerate all classes, then extracts
    methods, ivars, properties, and protocols for each class.
    """
    
    def __init__(self, parser: MachOParser):
        self.parser = parser
        self.classes: List[ObjCClass] = []
        self.all_selectors: Set[str] = set()
        
    def extract(self) -> AppMetadata:
        """Extract all metadata from the binary"""
        # Get all selector references first
        selrefs = self.parser.get_objc_selrefs()
        self.all_selectors = set(selrefs)
        
        # Get all class pointers
        classlist_offsets = self.parser.get_objc_classlist()
        
        # Extract each class
        for class_offset in classlist_offsets:
            try:
                objc_class = self._extract_class(class_offset)
                if objc_class:
                    self.classes.append(objc_class)
            except Exception as e:
                # Skip malformed classes
                print(f"Warning: Failed to extract class at offset {class_offset}: {e}")
                continue
        
        # Determine UI framework
        ui_framework = self._detect_ui_framework()
        
        # Extract view controllers
        view_controllers = self._extract_view_controllers()
        
        return AppMetadata(
            bundle_id="unknown",  # Will be filled from Info.plist
            ui_framework=ui_framework,
            total_objc_classes=len(self.classes),
            total_selectors=len(self.all_selectors),
            view_controllers=view_controllers,
            classes=self.classes,
            all_selectors=self.all_selectors
        )
    
    def _extract_class(self, offset: int) -> Optional[ObjCClass]:
        """
        Extract class information from objc_class structure.
        
        struct objc_class {
            Class isa;              // 8 bytes -> metaclass
            Class superclass;       // 8 bytes
            cache_t cache;          // 16 bytes
            class_data_bits_t bits; // 8 bytes -> class_ro_t
        };
        
        Total: 40 bytes
        """
        if offset + 40 > len(self.parser.data):
            return None
        
        # Read objc_class structure
        isa_ptr = self.parser.read_pointer(offset)
        superclass_ptr = self.parser.read_pointer(offset + 8)
        # Skip cache (16 bytes)
        bits = self.parser.read_pointer(offset + 32)
        
        # Extract class_ro_t pointer (mask off low bits used for flags)
        FAST_DATA_MASK = 0xFFFFFFFFFFFFFF8
        ro_ptr = bits & FAST_DATA_MASK
        
        # Convert to file offset
        ro_offset = self.parser._vm_addr_to_file_offset(ro_ptr)
        if ro_offset is None:
            return None
        
        # Read class_ro_t
        return self._extract_class_ro(ro_offset, superclass_ptr)
    
    def _extract_class_ro(self, offset: int, superclass_ptr: int) -> Optional[ObjCClass]:
        """
        Extract class_ro_t structure.
        
        struct class_ro_t {
            uint32_t flags;
            uint32_t instanceStart;
            uint32_t instanceSize;
            uint32_t reserved;      // Only on 64-bit
            const uint8_t *ivarLayout;
            const char *name;
            method_list_t *baseMethods;
            protocol_list_t *baseProtocols;
            const ivar_list_t *ivars;
            const uint8_t *weakIvarLayout;
            property_list_t *baseProperties;
        };
        """
        if offset + 80 > len(self.parser.data):
            return None
        
        # Read class_ro_t fields
        flags = struct.unpack('<I', self.parser.data[offset:offset+4])[0]
        instance_start = struct.unpack('<I', self.parser.data[offset+4:offset+8])[0]
        instance_size = struct.unpack('<I', self.parser.data[offset+8:offset+12])[0]
        
        # Read pointers (8 bytes each on 64-bit)
        ivar_layout_ptr = self.parser.read_pointer(offset + 16)
        name_ptr = self.parser.read_pointer(offset + 24)
        base_methods_ptr = self.parser.read_pointer(offset + 32)
        base_protocols_ptr = self.parser.read_pointer(offset + 40)
        ivars_ptr = self.parser.read_pointer(offset + 48)
        weak_ivar_layout_ptr = self.parser.read_pointer(offset + 56)
        base_properties_ptr = self.parser.read_pointer(offset + 64)
        
        # Read class name
        name_offset = self.parser._vm_addr_to_file_offset(name_ptr)
        if name_offset is None:
            return None
        class_name = self.parser.read_cstring(name_offset)
        
        # Read superclass name
        superclass_name = None
        if superclass_ptr != 0:
            superclass_offset = self.parser._vm_addr_to_file_offset(superclass_ptr)
            if superclass_offset:
                # Superclass is also an objc_class, extract its name
                superclass_name = self._get_class_name(superclass_offset)
        
        # Extract methods
        methods = []
        if base_methods_ptr != 0:
            methods_offset = self.parser._vm_addr_to_file_offset(base_methods_ptr)
            if methods_offset:
                methods = self._extract_method_list(methods_offset)
        
        # Extract ivars
        ivars = []
        if ivars_ptr != 0:
            ivars_offset = self.parser._vm_addr_to_file_offset(ivars_ptr)
            if ivars_offset:
                ivars = self._extract_ivar_list(ivars_offset)
        
        # Extract properties
        properties = []
        if base_properties_ptr != 0:
            props_offset = self.parser._vm_addr_to_file_offset(base_properties_ptr)
            if props_offset:
                properties = self._extract_property_list(props_offset)
        
        # Extract protocols
        protocols = []
        if base_protocols_ptr != 0:
            protos_offset = self.parser._vm_addr_to_file_offset(base_protocols_ptr)
            if protos_offset:
                protocols = self._extract_protocol_list(protos_offset)
        
        return ObjCClass(
            name=class_name,
            superclass=superclass_name,
            methods=methods,
            ivars=ivars,
            properties=properties,
            protocols=protocols,
            is_metaclass=(flags & 0x1) != 0
        )
    
    def _get_class_name(self, class_offset: int) -> Optional[str]:
        """Get class name from objc_class pointer"""
        if class_offset + 40 > len(self.parser.data):
            return None
        
        bits = self.parser.read_pointer(class_offset + 32)
        FAST_DATA_MASK = 0xFFFFFFFFFFFFFF8
        ro_ptr = bits & FAST_DATA_MASK
        
        ro_offset = self.parser._vm_addr_to_file_offset(ro_ptr)
        if ro_offset is None:
            return None
        
        name_ptr = self.parser.read_pointer(ro_offset + 24)
        name_offset = self.parser._vm_addr_to_file_offset(name_ptr)
        if name_offset is None:
            return None
        
        return self.parser.read_cstring(name_offset)
    
    def _extract_method_list(self, offset: int) -> List[ObjCMethod]:
        """
        Extract method_list_t.
        
        struct method_list_t {
            uint32_t entsize;  // Size of method_t
            uint32_t count;    // Number of methods
            method_t methods[]; // Array of methods
        };
        
        struct method_t {
            SEL name;      // 8 bytes (pointer to selector string)
            const char *types; // 8 bytes (type encoding)
            IMP imp;       // 8 bytes (implementation pointer)
        };
        """
        if offset + 8 > len(self.parser.data):
            return []
        
        entsize = struct.unpack('<I', self.parser.data[offset:offset+4])[0]
        count = struct.unpack('<I', self.parser.data[offset+4:offset+8])[0]
        
        methods = []
        method_offset = offset + 8
        
        for i in range(count):
            if method_offset + 24 > len(self.parser.data):
                break
            
            name_ptr = self.parser.read_pointer(method_offset)
            types_ptr = self.parser.read_pointer(method_offset + 8)
            imp = self.parser.read_pointer(method_offset + 16)
            
            # Read selector name
            name_offset = self.parser._vm_addr_to_file_offset(name_ptr)
            name = ""
            if name_offset:
                name = self.parser.read_cstring(name_offset)
            
            # Read type encoding
            types_offset = self.parser._vm_addr_to_file_offset(types_ptr)
            types = ""
            if types_offset:
                types = self.parser.read_cstring(types_offset)
            
            methods.append(ObjCMethod(name=name, types=types, imp=imp))
            method_offset += 24  # Size of method_t
        
        return methods
    
    def _extract_ivar_list(self, offset: int) -> List[ObjCIvar]:
        """Extract ivar_list_t"""
        if offset + 8 > len(self.parser.data):
            return []
        
        entsize = struct.unpack('<I', self.parser.data[offset:offset+4])[0]
        count = struct.unpack('<I', self.parser.data[offset+4:offset+8])[0]
        
        ivars = []
        ivar_offset = offset + 8
        
        for i in range(count):
            if ivar_offset + 32 > len(self.parser.data):
                break
            
            offset_ptr = self.parser.read_pointer(ivar_offset)
            name_ptr = self.parser.read_pointer(ivar_offset + 8)
            type_ptr = self.parser.read_pointer(ivar_offset + 16)
            
            name_offset = self.parser._vm_addr_to_file_offset(name_ptr)
            name = ""
            if name_offset:
                name = self.parser.read_cstring(name_offset)
            
            type_offset = self.parser._vm_addr_to_file_offset(type_ptr)
            ivar_type = ""
            if type_offset:
                ivar_type = self.parser.read_cstring(type_offset)
            
            ivars.append(ObjCIvar(name=name, type=ivar_type, offset=offset_ptr))
            ivar_offset += 32
        
        return ivars
    
    def _extract_property_list(self, offset: int) -> List[ObjCProperty]:
        """Extract property_list_t"""
        if offset + 8 > len(self.parser.data):
            return []
        
        entsize = struct.unpack('<I', self.parser.data[offset:offset+4])[0]
        count = struct.unpack('<I', self.parser.data[offset+4:offset+8])[0]
        
        properties = []
        prop_offset = offset + 8
        
        for i in range(count):
            if prop_offset + 16 > len(self.parser.data):
                break
            
            name_ptr = self.parser.read_pointer(prop_offset)
            attrs_ptr = self.parser.read_pointer(prop_offset + 8)
            
            name_offset = self.parser._vm_addr_to_file_offset(name_ptr)
            name = ""
            if name_offset:
                name = self.parser.read_cstring(name_offset)
            
            attrs_offset = self.parser._vm_addr_to_file_offset(attrs_ptr)
            attrs = ""
            if attrs_offset:
                attrs = self.parser.read_cstring(attrs_offset)
            
            properties.append(ObjCProperty(name=name, attributes=attrs))
            prop_offset += 16
        
        return properties
    
    def _extract_protocol_list(self, offset: int) -> List[str]:
        """Extract protocol_list_t"""
        if offset + 8 > len(self.parser.data):
            return []
        
        count = self.parser.read_pointer(offset)
        
        protocols = []
        proto_offset = offset + 8
        
        for i in range(count):
            if proto_offset + 8 > len(self.parser.data):
                break
            
            proto_ptr = self.parser.read_pointer(proto_offset)
            # Protocol structure is complex, just get name for now
            # This is a simplified extraction
            protocols.append(f"Protocol_{i}")
            proto_offset += 8
        
        return protocols
    
    def _detect_ui_framework(self) -> str:
        """Detect primary UI framework (UIKit, SwiftUI, or Mixed)"""
        uikit_classes = 0
        swiftui_classes = 0
        
        for cls in self.classes:
            if cls.superclass:
                if 'UIViewController' in cls.superclass or 'UIView' in cls.superclass:
                    uikit_classes += 1
                elif 'UIHostingController' in cls.superclass:
                    swiftui_classes += 1
        
        if swiftui_classes > 0 and uikit_classes > 0:
            return "Mixed"
        elif swiftui_classes > 0:
            return "SwiftUI"
        else:
            return "UIKit"
    
    def _extract_view_controllers(self) -> List[Dict]:
        """Extract all UIViewController subclasses"""
        view_controllers = []
        
        for cls in self.classes:
            if self._is_view_controller(cls):
                vc_info = {
                    'class': cls.name,
                    'superclass': cls.superclass,
                    'methods': len(cls.methods),
                    'protocols': cls.protocols,
                    'key_methods': [m.name for m in cls.methods if self._is_lifecycle_method(m.name)]
                }
                view_controllers.append(vc_info)
        
        return view_controllers
    
    def _is_view_controller(self, cls: ObjCClass) -> bool:
        """Check if class is a UIViewController subclass"""
        if not cls.superclass:
            return False
        
        # Check superclass chain
        current = cls.superclass
        while current:
            if 'ViewController' in current or current == 'UIViewController':
                return True
            # Would need to walk superclass chain, simplified here
            break
        
        return 'ViewController' in cls.name
    
    def _is_lifecycle_method(self, method_name: str) -> bool:
        """Check if method is a UIViewController lifecycle method"""
        lifecycle_methods = {
            'viewDidLoad', 'viewWillAppear:', 'viewDidAppear:',
            'viewWillDisappear:', 'viewDidDisappear:',
            'viewWillLayoutSubviews', 'viewDidLayoutSubviews'
        }
        return method_name in lifecycle_methods
    
    def to_json(self, metadata: AppMetadata, filepath: str):
        """Export metadata to JSON file"""
        # Convert to serializable format
        data = {
            'bundle_id': metadata.bundle_id,
            'ui_framework': metadata.ui_framework,
            'total_objc_classes': metadata.total_objc_classes,
            'total_selectors': metadata.total_selectors,
            'view_controllers': metadata.view_controllers,
            'all_selectors': sorted(list(metadata.all_selectors))[:100],  # Sample
            'classes_summary': [
                {
                    'name': cls.name,
                    'superclass': cls.superclass,
                    'method_count': len(cls.methods),
                    'ivar_count': len(cls.ivars),
                    'property_count': len(cls.properties)
                }
                for cls in metadata.classes[:50]  # Sample first 50 classes
            ]
        }
        
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)


def main():
    """Example usage"""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python3 metadata_extractor.py <path-to-binary> [output.json]")
        sys.exit(1)
    
    parser = MachOParser(sys.argv[1])
    extractor = MetadataExtractor(parser)
    
    print("Extracting metadata...")
    metadata = extractor.extract()
    
    print(f"\n=== Metadata Summary ===")
    print(f"UI Framework: {metadata.ui_framework}")
    print(f"Total Objective-C classes: {metadata.total_objc_classes}")
    print(f"Total selectors: {metadata.total_selectors}")
    print(f"View controllers: {len(metadata.view_controllers)}")
    
    if len(sys.argv) >= 3:
        output_file = sys.argv[2]
        extractor.to_json(metadata, output_file)
        print(f"\nMetadata exported to: {output_file}")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
Binary Preparation Pipeline

Complete end-to-end pipeline for instrumenting iOS applications:
1. Metadata extraction
2. LC_LOAD_DYLIB injection
3. Framework embedding
4. Code re-signing
5. IPA packaging

Transforms unmodified iOS binaries into instrumented binaries with
zero-tagging analytics capability.
"""

import sys
import json
import time
import argparse
from pathlib import Path
from typing import Optional, Dict
import tempfile
import zipfile
import shutil

from macho_parser import MachOParser
from metadata_extractor import MetadataExtractor
from dylib_injector import DylibInjector, inject_framework_into_ipa
from code_signer import CodeSigner


class PipelineError(Exception):
    """Pipeline execution error"""
    pass


class BinaryPreparationPipeline:
    """
    Complete binary preparation pipeline.
    
    Orchestrates all steps required to transform an unmodified iOS application
    into an instrumented binary with analytics capability.
    """
    
    def __init__(
        self,
        input_ipa: str,
        output_ipa: str,
        framework_path: str,
        certificate: str,
        provisioning_profile: Optional[str] = None,
        metadata_output: Optional[str] = None
    ):
        """
        Initialize pipeline.
        
        Args:
            input_ipa: Path to input IPA file
            output_ipa: Path to output IPA file
            framework_path: Path to ZTAnalytics.framework directory
            certificate: Code signing certificate identity
            provisioning_profile: Path to .mobileprovision file
            metadata_output: Path to save metadata JSON (optional)
        """
        self.input_ipa = Path(input_ipa)
        self.output_ipa = Path(output_ipa)
        self.framework_path = Path(framework_path)
        self.certificate = certificate
        self.provisioning_profile = provisioning_profile
        self.metadata_output = metadata_output
        
        # Validate inputs
        if not self.input_ipa.exists():
            raise PipelineError(f"Input IPA not found: {input_ipa}")
        
        if not self.framework_path.exists():
            raise PipelineError(f"Framework not found: {framework_path}")
        
        self.start_time = None
        self.metadata = None
    
    def run(self) -> bool:
        """
        Execute complete pipeline.
        
        Returns:
            True if successful
        """
        self.start_time = time.time()
        
        print("=" * 60)
        print("Zero-Tagging iOS Analytics - Binary Preparation Pipeline")
        print("=" * 60)
        print(f"Input:  {self.input_ipa}")
        print(f"Output: {self.output_ipa}")
        print(f"Framework: {self.framework_path}")
        print(f"Certificate: {self.certificate}")
        print("=" * 60)
        
        try:
            # Step 1: Extract and analyze
            print("\n[1/5] Extracting and analyzing binary...")
            app_dir, executable_path = self._extract_ipa()
            
            # Step 2: Extract metadata
            print("\n[2/5] Extracting Objective-C metadata...")
            self._extract_metadata(executable_path)
            
            # Step 3: Inject framework
            print("\n[3/5] Injecting analytics framework...")
            self._inject_framework(executable_path, app_dir)
            
            # Step 4: Re-sign
            print("\n[4/5] Re-signing with enterprise certificate...")
            self._resign_app(app_dir)
            
            # Step 5: Package IPA
            print("\n[5/5] Packaging instrumented IPA...")
            self._package_ipa(app_dir)
            
            # Success
            elapsed = time.time() - self.start_time
            print("\n" + "=" * 60)
            print(f"✓ Pipeline completed successfully in {elapsed:.1f} seconds")
            print(f"✓ Instrumented IPA: {self.output_ipa}")
            if self.metadata_output:
                print(f"✓ Metadata: {self.metadata_output}")
            print("=" * 60)
            
            return True
            
        except Exception as e:
            print(f"\n✗ Pipeline failed: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def _extract_ipa(self) -> tuple[Path, Path]:
        """Extract IPA and locate executable"""
        # Create temporary directory
        self.temp_dir = tempfile.mkdtemp(prefix='zt_analytics_')
        temp_path = Path(self.temp_dir)
        
        print(f"  Extracting to: {temp_path}")
        
        # Extract IPA
        with zipfile.ZipFile(self.input_ipa, 'r') as zip_ref:
            zip_ref.extractall(temp_path)
        
        # Find .app directory
        payload_dir = temp_path / "Payload"
        app_dirs = list(payload_dir.glob("*.app"))
        
        if not app_dirs:
            raise PipelineError("No .app directory found in IPA")
        
        app_dir = app_dirs[0]
        app_name = app_dir.stem
        
        # Find main executable
        executable_path = app_dir / app_name
        if not executable_path.exists():
            raise PipelineError(f"Executable not found: {executable_path}")
        
        print(f"  Found app: {app_name}")
        print(f"  Executable: {executable_path}")
        
        return app_dir, executable_path
    
    def _extract_metadata(self, executable_path: Path):
        """Extract Objective-C metadata from binary"""
        parser = MachOParser(str(executable_path))
        extractor = MetadataExtractor(parser)
        
        self.metadata = extractor.extract()
        
        print(f"  UI Framework: {self.metadata.ui_framework}")
        print(f"  Total classes: {self.metadata.total_objc_classes}")
        print(f"  Total selectors: {self.metadata.total_selectors}")
        print(f"  View controllers: {len(self.metadata.view_controllers)}")
        
        # Save metadata if requested
        if self.metadata_output:
            extractor.to_json(self.metadata, self.metadata_output)
            print(f"  Saved metadata: {self.metadata_output}")
    
    def _inject_framework(self, executable_path: Path, app_dir: Path):
        """Inject LC_LOAD_DYLIB and embed framework"""
        # Parse binary
        parser = MachOParser(str(executable_path))
        injector = DylibInjector(parser)
        
        # Inject LC_LOAD_DYLIB
        dylib_path = "@executable_path/Frameworks/ZTAnalytics.framework/ZTAnalytics"
        print(f"  Injecting: {dylib_path}")
        
        modified_data = injector.inject_dylib(dylib_path)
        
        # Write modified executable
        with open(executable_path, 'wb') as f:
            f.write(modified_data)
        
        print(f"  Modified executable: {executable_path}")
        
        # Copy framework to Frameworks/
        frameworks_dir = app_dir / "Frameworks"
        frameworks_dir.mkdir(exist_ok=True)
        
        dest_framework = frameworks_dir / "ZTAnalytics.framework"
        
        if dest_framework.exists():
            shutil.rmtree(dest_framework)
        
        shutil.copytree(self.framework_path, dest_framework)
        print(f"  Embedded framework: {dest_framework}")
    
    def _resign_app(self, app_dir: Path):
        """Re-sign app bundle with enterprise certificate"""
        signer = CodeSigner(self.certificate, self.provisioning_profile)
        
        print(f"  Signing with: {self.certificate}")
        
        if not signer.sign_app_bundle(str(app_dir), deep=True):
            raise PipelineError("Code signing failed")
        
        # Verify signature
        if not signer.verify_signature(str(app_dir)):
            raise PipelineError("Signature verification failed")
        
        print(f"  ✓ Signature verified")
    
    def _package_ipa(self, app_dir: Path):
        """Package modified app as IPA"""
        temp_path = Path(self.temp_dir)
        
        print(f"  Creating IPA: {self.output_ipa}")
        
        # Create ZIP archive
        with zipfile.ZipFile(self.output_ipa, 'w', zipfile.ZIP_DEFLATED) as zip_out:
            for root, dirs, files in temp_path.walk():
                for file in files:
                    file_path = root / file
                    arcname = file_path.relative_to(temp_path)
                    zip_out.write(file_path, arcname)
        
        # Cleanup temp directory
        shutil.rmtree(temp_path)
        
        file_size = self.output_ipa.stat().st_size / (1024 * 1024)
        print(f"  IPA size: {file_size:.1f} MB")
    
    def get_summary(self) -> Dict:
        """Get pipeline execution summary"""
        if not self.metadata:
            return {}
        
        elapsed = time.time() - self.start_time if self.start_time else 0
        
        return {
            'input_ipa': str(self.input_ipa),
            'output_ipa': str(self.output_ipa),
            'elapsed_seconds': elapsed,
            'ui_framework': self.metadata.ui_framework,
            'total_classes': self.metadata.total_objc_classes,
            'total_selectors': self.metadata.total_selectors,
            'view_controllers': len(self.metadata.view_controllers),
            'certificate': self.certificate
        }


def main():
    """Command-line interface"""
    parser = argparse.ArgumentParser(
        description='Zero-Tagging iOS Analytics - Binary Preparation Pipeline',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic usage
  python3 pipeline.py \\
    --input MyApp.ipa \\
    --output MyApp-instrumented.ipa \\
    --framework ./ZTAnalytics.framework \\
    --certificate "iPhone Distribution: Company Name"
  
  # With provisioning profile and metadata export
  python3 pipeline.py \\
    --input MyApp.ipa \\
    --output MyApp-instrumented.ipa \\
    --framework ./ZTAnalytics.framework \\
    --certificate "iPhone Distribution: Company Name" \\
    --provisioning-profile enterprise.mobileprovision \\
    --metadata metadata.json
        """
    )
    
    parser.add_argument(
        '--input',
        required=True,
        help='Input IPA file'
    )
    
    parser.add_argument(
        '--output',
        required=True,
        help='Output IPA file'
    )
    
    parser.add_argument(
        '--framework',
        required=True,
        help='Path to ZTAnalytics.framework directory'
    )
    
    parser.add_argument(
        '--certificate',
        required=True,
        help='Code signing certificate identity (e.g., "iPhone Distribution: Company Name")'
    )
    
    parser.add_argument(
        '--provisioning-profile',
        help='Path to .mobileprovision file (optional)'
    )
    
    parser.add_argument(
        '--metadata',
        help='Output path for metadata JSON (optional)'
    )
    
    args = parser.parse_args()
    
    # Create and run pipeline
    pipeline = BinaryPreparationPipeline(
        input_ipa=args.input,
        output_ipa=args.output,
        framework_path=args.framework,
        certificate=args.certificate,
        provisioning_profile=args.provisioning_profile,
        metadata_output=args.metadata
    )
    
    success = pipeline.run()
    
    # Print summary
    if success:
        summary = pipeline.get_summary()
        print("\nPipeline Summary:")
        print(json.dumps(summary, indent=2))
    
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()

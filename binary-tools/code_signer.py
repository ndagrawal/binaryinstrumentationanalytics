#!/usr/bin/env python3
"""
Code Signing Wrapper

Wrapper for macOS codesign utility to re-sign modified iOS binaries
with enterprise distribution certificates.

Requires macOS with Xcode Command Line Tools installed.
"""

import subprocess
import shutil
from pathlib import Path
from typing import Optional, List


class CodeSignError(Exception):
    """Code signing error"""
    pass


class CodeSigner:
    """
    Wrapper for codesign utility.
    
    Re-signs modified iOS applications with enterprise certificates
    after binary modification.
    """
    
    def __init__(self, certificate: str, provisioning_profile: Optional[str] = None):
        """
        Initialize code signer.
        
        Args:
            certificate: Certificate identity (e.g., "iPhone Distribution: Company Name")
            provisioning_profile: Path to .mobileprovision file (optional)
        """
        self.certificate = certificate
        self.provisioning_profile = provisioning_profile
        
        # Check if codesign is available
        if not shutil.which('codesign'):
            raise CodeSignError("codesign not found. Requires macOS with Xcode Command Line Tools.")
    
    def sign_binary(self, binary_path: str, entitlements: Optional[str] = None) -> bool:
        """
        Sign a single binary file.
        
        Args:
            binary_path: Path to binary to sign
            entitlements: Path to entitlements plist (optional)
        
        Returns:
            True if successful
        """
        cmd = [
            'codesign',
            '--force',
            '--sign', self.certificate,
            '--timestamp'
        ]
        
        if entitlements:
            cmd.extend(['--entitlements', entitlements])
        
        cmd.append(binary_path)
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return True
        except subprocess.CalledProcessError as e:
            print(f"Code signing failed: {e.stderr}")
            return False
    
    def sign_framework(self, framework_path: str) -> bool:
        """
        Sign a framework bundle.
        
        Args:
            framework_path: Path to .framework directory
        
        Returns:
            True if successful
        """
        framework_path = Path(framework_path)
        
        # Sign the framework binary
        framework_name = framework_path.stem
        binary_path = framework_path / framework_name
        
        if not binary_path.exists():
            print(f"Warning: Framework binary not found: {binary_path}")
            return False
        
        cmd = [
            'codesign',
            '--force',
            '--sign', self.certificate,
            '--timestamp',
            str(framework_path)
        ]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return True
        except subprocess.CalledProcessError as e:
            print(f"Framework signing failed: {e.stderr}")
            return False
    
    def sign_app_bundle(self, app_path: str, deep: bool = True) -> bool:
        """
        Sign an application bundle (.app directory).
        
        Args:
            app_path: Path to .app directory
            deep: Perform deep signing (sign all nested code)
        
        Returns:
            True if successful
        """
        app_path = Path(app_path)
        
        # Install provisioning profile if provided
        if self.provisioning_profile:
            self._install_provisioning_profile(app_path)
        
        # Extract entitlements from provisioning profile
        entitlements_path = None
        if self.provisioning_profile:
            entitlements_path = self._extract_entitlements(app_path)
        
        # Sign all frameworks first
        frameworks_dir = app_path / "Frameworks"
        if frameworks_dir.exists():
            for framework in frameworks_dir.glob("*.framework"):
                print(f"Signing framework: {framework.name}")
                if not self.sign_framework(str(framework)):
                    return False
        
        # Sign the app bundle
        cmd = [
            'codesign',
            '--force',
            '--sign', self.certificate,
            '--timestamp'
        ]
        
        if deep:
            cmd.append('--deep')
        
        if entitlements_path:
            cmd.extend(['--entitlements', str(entitlements_path)])
        
        cmd.append(str(app_path))
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            print(f"Successfully signed: {app_path}")
            return True
        except subprocess.CalledProcessError as e:
            print(f"App bundle signing failed: {e.stderr}")
            return False
    
    def _install_provisioning_profile(self, app_path: Path):
        """Install provisioning profile into app bundle"""
        dest = app_path / "embedded.mobileprovision"
        shutil.copy(self.provisioning_profile, dest)
        print(f"Installed provisioning profile: {dest}")
    
    def _extract_entitlements(self, app_path: Path) -> Optional[Path]:
        """Extract entitlements from provisioning profile"""
        if not self.provisioning_profile:
            return None
        
        entitlements_path = app_path / "entitlements.plist"
        
        # Use security command to extract entitlements
        cmd = [
            'security',
            'cms',
            '-D',
            '-i', self.provisioning_profile
        ]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            
            # Parse plist and extract Entitlements key
            # This is a simplified version - production code should use plistlib
            import plistlib
            plist_data = result.stdout.encode('utf-8')
            plist = plistlib.loads(plist_data)
            
            if 'Entitlements' in plist:
                entitlements = plist['Entitlements']
                with open(entitlements_path, 'wb') as f:
                    plistlib.dump(entitlements, f)
                return entitlements_path
        except Exception as e:
            print(f"Warning: Could not extract entitlements: {e}")
        
        return None
    
    def verify_signature(self, path: str, verbose: bool = False) -> bool:
        """
        Verify code signature.
        
        Args:
            path: Path to signed binary/bundle
            verbose: Print detailed verification output
        
        Returns:
            True if signature is valid
        """
        cmd = ['codesign', '--verify']
        
        if verbose:
            cmd.append('--verbose=4')
        
        cmd.append(path)
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            if verbose:
                print(result.stdout)
            return True
        except subprocess.CalledProcessError as e:
            print(f"Signature verification failed: {e.stderr}")
            return False
    
    def display_signature(self, path: str):
        """Display signature information"""
        cmd = ['codesign', '--display', '--verbose=4', path]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            print(result.stderr)  # codesign outputs to stderr
        except subprocess.CalledProcessError as e:
            print(f"Error displaying signature: {e.stderr}")


def list_certificates() -> List[str]:
    """List available code signing certificates"""
    cmd = ['security', 'find-identity', '-v', '-p', 'codesigning']
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print(result.stdout)
        
        # Parse certificate names
        certificates = []
        for line in result.stdout.split('\n'):
            if 'iPhone' in line or 'Apple' in line:
                # Extract certificate name
                parts = line.split('"')
                if len(parts) >= 2:
                    certificates.append(parts[1])
        
        return certificates
    except subprocess.CalledProcessError as e:
        print(f"Error listing certificates: {e.stderr}")
        return []


def main():
    """Example usage"""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage:")
        print("  List certificates:")
        print("    python3 code_signer.py --list")
        print("  Sign app bundle:")
        print("    python3 code_signer.py <app-path> <certificate> [provisioning-profile]")
        print("  Verify signature:")
        print("    python3 code_signer.py --verify <app-path>")
        sys.exit(1)
    
    if sys.argv[1] == '--list':
        print("Available code signing certificates:")
        certificates = list_certificates()
        if not certificates:
            print("No certificates found")
    elif sys.argv[1] == '--verify':
        if len(sys.argv) < 3:
            print("Error: Path required for verification")
            sys.exit(1)
        
        path = sys.argv[2]
        signer = CodeSigner("dummy")  # Certificate not needed for verification
        
        if signer.verify_signature(path, verbose=True):
            print(f"\n✓ Signature valid: {path}")
        else:
            print(f"\n✗ Signature invalid: {path}")
            sys.exit(1)
    else:
        # Sign app bundle
        if len(sys.argv) < 3:
            print("Error: Certificate required")
            sys.exit(1)
        
        app_path = sys.argv[1]
        certificate = sys.argv[2]
        provisioning_profile = sys.argv[3] if len(sys.argv) >= 4 else None
        
        signer = CodeSigner(certificate, provisioning_profile)
        
        if signer.sign_app_bundle(app_path):
            print(f"\n✓ Successfully signed: {app_path}")
            signer.display_signature(app_path)
        else:
            print(f"\n✗ Signing failed: {app_path}")
            sys.exit(1)


if __name__ == '__main__':
    main()

# Zero-Tagging Behavioral Analytics for Enterprise iOS Applications

This repository contains a complete implementation of a zero-tagging behavioral analytics system for enterprise iOS applications, designed to operate without requiring access to the application's source code. It includes a binary preparation pipeline, a runtime analytics SDK, an event processing pipeline, server-side components, and a sample iOS application to demonstrate its functionality.

## Project Overview

This system addresses the critical need for comprehensive mobile analytics in enterprise environments where traditional SDK integration is often infeasible due to proprietary binaries, legacy applications, or lack of developer cooperation. Our solution enables the collection of behavioral insights—such as screen views, navigation flows, and interaction patterns—on non-jailbroken iOS devices (16+/17+) by leveraging Mach-O binary analysis and runtime instrumentation.

### Key Features:

*   **Zero Source Access**: Operates entirely on compiled iOS application binaries.
*   **Binary Instrumentation**: Injects a custom analytics SDK into existing IPAs using `LC_LOAD_DYLIB` injection.
*   **Automatic Event Capture**: Employs method swizzling to automatically track screen views and user interactions in UIKit apps.
*   **Privacy-Preserving**: Includes PII redaction in the event pipeline.
*   **iOS Security Compatible**: Designed to work with PAC, PPL, and SSV on modern iOS versions.
*   **Enterprise-Ready**: Supports MDM distribution and remote configuration.

## Repository Structure

```
zero-tagging-ios-analytics-unified/
├── binary-tools/             # Python scripts for Mach-O analysis, injection, and re-signing
├── runtime-sdk/              # Objective-C framework for on-device analytics (ZTAnalytics.framework)
├── event-pipeline/           # Python scripts for event serialization and network transport
├── server/                   # Python/Flask implementation of the event ingestion API
├── tests/                    # Unit and integration tests for various components
├── docs/                     # Detailed documentation, research paper, and verification reports
│   ├── architecture.md
│   ├── IMPLEMENTATION_SUMMARY.md
│   ├── SampleApp_Integration_Verification.md
│   ├── iosr_paper.tex
│   └── ...
├── examples/                 # Sample applications and related files
│   └── SampleApp/            # A basic Objective-C/UIKit app for demonstration
├── README.md                 # This file
└── requirements.txt          # Top-level Python dependencies
```

## Getting Started

### Prerequisites

*   Python 3.x
*   `pip` (Python package installer)
*   `zip` and `unzip` utilities
*   (For actual deployment) macOS environment with Xcode and valid Apple Enterprise Distribution Certificates for code signing.

### Installation

1.  **Clone the repository:**
    ```bash
    git clone <repository-url>
    cd zero-tagging-ios-analytics-unified
    ```

2.  **Install Python dependencies:**
    ```bash
    pip install -r requirements.txt
    # Also install requirements for sub-components if needed
    # pip install -r binary-tools/requirements.txt
    # pip install -r event-pipeline/requirements.txt
    # pip install -r server/requirements.txt
    ```

## Usage & Demonstration

This section outlines how to use the binary instrumentation pipeline with the provided `SampleApp`.

### 1. Prepare the Sample Application

The `examples/SampleApp` directory contains a simple Objective-C iOS application. In a real-world scenario, you would obtain a compiled `.ipa` file from your enterprise application. For demonstration purposes, we simulate this by creating a dummy Mach-O binary and packaging it into an IPA.

Follow the steps in `docs/SampleApp_Integration_Verification.md` to understand how the `SampleApp` is structured and how a dummy IPA is generated for testing.

### 2. Run the Binary Preparation Pipeline

The `binary-tools/pipeline.py` script is the core of the instrumentation process. It takes an input IPA, injects the `ZTAnalytics.framework`, and re-signs the application.

**Note**: The full `pipeline.py` requires a macOS environment with valid code signing certificates. For a sandbox demonstration, we use a simulation script.

To run the **simulated pipeline** (as demonstrated in `docs/SampleApp_Integration_Verification.md`):

```bash
python3 simulate_pipeline.py
```

This simulation will:
*   Extract metadata from a dummy Mach-O binary (representing `SampleApp`).
*   Simulate the injection of `LC_LOAD_DYLIB` for `ZTAnalytics.framework`.
*   Simulate the embedding of `ZTAnalytics.framework` into the app bundle.
*   Simulate the re-signing process.
*   Generate a `metadata.json` file in the `examples/SampleApp` directory, detailing the extracted Objective-C classes and UI elements.

### 3. Verify Instrumentation

After running the simulated pipeline, you can verify the metadata extraction by inspecting the `metadata.json` file:

```bash
cat examples/SampleApp/metadata.json
```

This file will show details like identified `ViewControllers` and their UI elements, confirming that the static analysis and metadata extraction components are functioning correctly. For a detailed explanation of the verification, refer to `docs/SampleApp_Integration_Verification.md`.

## Documentation

Refer to the `docs/` directory for comprehensive documentation:

*   `architecture.md`: Detailed system architecture.
*   `IMPLEMENTATION_SUMMARY.md`: Summary of the complete system implementation.
*   `SampleApp_Integration_Verification.md`: Detailed guide on integrating and verifying the sample app.
*   `iosr_paper.tex`: The research paper in LaTeX format, ready for submission.

## Contributing

Contributions are welcome! Please refer to the `docs/` for guidelines on how to contribute.

## License

This project is licensed under the MIT License - see the LICENSE file for details. (Note: A `LICENSE` file is not included in this deliverable but should be added for a public GitHub repository.)

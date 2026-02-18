> This document is also available in a more readable format on the project's official documentation website.

# System Architecture

The Zero-Tagging iOS Analytics system is designed to provide comprehensive behavioral analytics for enterprise iOS applications where source code is not available. It achieves this through a combination of binary analysis, runtime instrumentation, and a robust data pipeline. The architecture is divided into four main components, as illustrated in the diagram below.

```mermaid
graph TD
    subgraph "A. Binary Preparation Pipeline (Offline)"
        A1[IPA Input] --> A2{Metadata Extraction};
        A2 --> A3{LC_LOAD_DYLIB Injection};
        A3 --> A4{Framework Embedding};
        A4 --> A5{Code Re-signing};
        A5 --> A6[Instrumented IPA];
    end

    subgraph "B. On-Device SDK (Runtime)"
        B1[App Launch] --> B2{ZTAnalytics.framework};
        B2 --> B3{Method Swizzling};
        B3 --> B4[Event Capture];
        B4 --> B5[Event Queue];
        B5 --> B6{Network Transport};
    end

    subgraph "C. Server-Side Processing"
        C1[Ingestion API] --> C2{Event Validation};
        C2 --> C3[Event Storage];
        C3 --> C4{Data Enrichment};
        C4 --> C5[Analytics Database];
    end

    subgraph "D. Analytics & Visualization"
        D1[Analytics Database] --> D2{Query Engine};
        D2 --> D3[Dashboards];
        D3 --> D4[User];
    end

    A6 --> B1;
    B6 --> C1;
```

## 1. Binary Preparation Pipeline

This offline pipeline transforms an unmodified IPA (iOS App Store Package) into an instrumented binary capable of automatic data collection. The entire process is automated and typically completes in under 10 minutes.

| Step | Component | Description |
| :--- | :--- | :--- |
| 1 | **Metadata Extraction** | The `metadata_extractor.py` script uses a custom `macho_parser.py` to analyze the main executable. It walks the `__objc_classlist` and `__objc_selrefs` sections of the Mach-O binary to build a complete JSON manifest of all Objective-C classes, methods, and protocols. This manifest provides a roadmap for runtime instrumentation. |
| 2 | **Dylib Injection** | The `dylib_injector.py` script inserts a new `LC_LOAD_DYLIB` load command into the Mach-O header. This command instructs the iOS dynamic linker (`dyld`) to load our `ZTAnalytics.framework` before the main application code executes. |
| 3 | **Framework Embedding** | The `ZTAnalytics.framework` bundle is copied into the `Frameworks/` directory within the application's `.app` bundle. The `@executable_path` in the `LC_LOAD_DYLIB` command points to this location. |
| 4 | **Code Re-signing** | After modification, the binary's code signature is invalidated. The `code_signer.py` script uses the standard macOS `codesign` utility to re-sign the entire `.app` bundle, including the modified executable and the newly embedded framework, with a valid enterprise distribution certificate. |
| 5 | **Packaging** | The modified `.app` bundle and its contents are re-packaged into a new IPA file, ready for distribution via an MDM (Mobile Device Management) solution. |

## 2. On-Device SDK (ZTAnalytics.framework)

This is a lightweight Objective-C framework that performs all runtime data collection. It is designed for minimal performance impact, with a measured CPU overhead of less than 3%.

- **Initialization**: The SDK is initialized automatically when loaded by `dyld` via the `+load` method. It configures itself using settings from the application's `Info.plist` or a managed AppConfig delivered via MDM.

- **Method Swizzling**: The `ZTSwizzleEngine` is the core of the runtime component. It uses the Objective-C runtime's `method_exchangeImplementations` function to intercept key UI framework methods. This technique, known as method swizzling, allows the SDK to observe events without altering the original application logic. It includes hook chaining to ensure compatibility with other SDKs that may also use swizzling.

- **Event Capture**: Specialized trackers capture different types of events:
    - `ZTScreenTracker`: Swizzles `UIViewController` lifecycle methods (`viewDidAppear:`, `viewDidDisappear:`) to automatically track screen views and transitions.
    - `ZTInteractionTracker`: Swizzles `UIControl`'s `sendAction:to:forEvent:` method to capture taps on buttons, switches, sliders, and other controls. It also hooks `UIGestureRecognizer` to capture taps and swipes on non-control views.
    - `ZTCrashReporter`: Installs an uncaught exception handler (`NSSetUncaughtExceptionHandler`) and signal handlers to capture crash information and the sequence of events (breadcrumbs) leading up to it.

- **Event Queue & Transport**: Captured events are not sent immediately. They are placed in a persistent on-disk queue (managed by `ZTEventQueue`). The `ZTNetworkTransport` module sends events in batches to the server, with exponential backoff and retry logic to handle network interruptions gracefully.

## 3. Server-Side Processing

The server-side components are responsible for ingesting, processing, and storing the data collected from devices.

- **Ingestion API**: A simple Flask-based web service (`ingestion_api.py`) provides a REST endpoint (`/v1/events`) for receiving event batches. It handles API key authentication and rate limiting.

- **Event Validation & Storage**: Upon receipt, events are validated and stored in a raw events database (e.g., SQLite for simple deployments, or a more robust system like PostgreSQL or ClickHouse in production). This provides a durable, auditable log of all incoming data.

- **Data Enrichment & Processing**: A separate background process (or a stream processing system like Kafka Streams/Flink) reads from the raw event store. It performs session reconstruction, builds navigation graphs, enriches events with geographic or device information, and aggregates data for analysis.

## 4. Analytics & Visualization

The final component is the analytics database and user-facing dashboards.

- **Analytics Database**: Processed and aggregated data is loaded into a time-series or columnar database optimized for analytical queries (e.g., ClickHouse, TimescaleDB, or a data warehouse like BigQuery/Snowflake).

- **Dashboards**: A web-based UI provides visualizations of the collected data, including:
    - Screen view and user flow funnels
    - Interaction heatmaps
    - Crash reporting and analysis
    - Performance metrics (app launch time, memory usage)

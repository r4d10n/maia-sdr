# Maia HTTPD Analysis Summary

## Web Server Framework

**Primary Framework**: Axum v0.8 (Tokio-based async web framework)

Axum was chosen for its:
- Type-safe request/response handling
- Built on Tokio async runtime
- Excellent performance
- Strong ecosystem integration (tower-http, hyper)
- Zero-cost abstractions

## API Endpoints Overview

The HTTP server exposes 20+ endpoints organized into functional groups:

### Hardware Control (8 endpoints)
- `/api/ad9361` - AD9361 transceiver configuration (GET/PUT/PATCH)
- `/api/ddc/config` - Digital down converter settings (GET/PUT/PATCH)
- `/api/ddc/design` - Automatic filter design (PUT)
- `/api/spectrometer` - Waterfall/FFT configuration (GET/PATCH)

### Recording & Playback (6 endpoints)
- `/api/recorder` - Recorder control (GET/PATCH)
- `/api/recording/metadata` - Recording metadata (GET/PUT/PATCH)
- `/recording` - Download SigMF archive (GET)
- IQEngine integration (3 endpoints for visualization)

### System Management (5 endpoints)
- `/api` - Complete system state (GET)
- `/api/time` - System time (GET/PUT/PATCH)
- `/api/geolocation` - Device location (GET/PUT)
- `/api/versions` - Version information (GET)
- `/version` - Legacy version page (GET, deprecated)

### Real-time Streaming (1 endpoint)
- `/waterfall` - WebSocket for real-time FFT data

### Static Content (3 endpoint types)
- `/` (fallback) - Serves WASM UI and static files
- `/assets/{filename}` - Compressed IQEngine assets
- `/ca.crt` - CA certificate (optional)

## Request Handling Flow

```
HTTP Request → Axum Router → Route Matching
    ↓
State Extraction (via dependency injection)
    ↓
Handler Function (async)
    ↓
Hardware Access (AD9361/FPGA via mutexes)
    ↓
Response Serialization (JSON/Binary)
    ↓
Error Handling (JsonError with status codes)
```

## Static File Serving Strategy

### Three-Tier Routing Priority

1. **API Routes** (highest priority)
   - All `/api/*` endpoints
   - `/waterfall`, `/recording` endpoints
   - Explicitly defined routes

2. **IQEngine Routes** (medium priority)
   - `/view/*` - IQEngine viewer pages
   - `/assets/*` - Decompressed .lz4 assets

3. **Fallback Static Files** (lowest priority)
   - `ServeDir::new(".")` - Serves from current directory
   - MIME types auto-detected via `mime_guess`
   - Serves WASM UI files (`index.html`, `pkg/*.js`, `pkg/*.wasm`)

### WASM UI Serving Details

The Web UI is a WebAssembly application served as static files:

```
GET /                    → index.html
GET /pkg/maia_wasm.js    → JavaScript bindings
GET /pkg/maia_wasm_bg.wasm → Compiled WASM module
```

Key features:
- Automatic MIME type detection (`.wasm` → `application/wasm`)
- Direct file serving (no preprocessing)
- Tower-HTTP TraceLayer for logging
- No caching headers (development-friendly)

### Compressed Asset Optimization

IQEngine assets use LZ4 compression to save storage:

```rust
GET /assets/main.js
    ↓
Read iqengine/main.js.lz4
    ↓
Spawn blocking task for decompression
    ↓
Return with Content-Type header
```

Benefits:
- Reduced storage footprint on embedded systems
- On-demand decompression (CPU vs storage trade-off)
- Transparent to clients

## Authentication & Security

### Current State: NO AUTHENTICATION

The server has **no built-in authentication mechanism**. All endpoints are publicly accessible.

### Security Measures Present

1. **HTTPS Support**
   - Optional TLS via rustls + aws-lc-rs
   - Requires SSL certificate and key
   - Dual HTTP/HTTPS server capability

2. **Input Validation**
   - JSON schema validation via serde
   - Range checks (latitude, longitude, frequencies)
   - Type-safe request handling

3. **Memory Safety**
   - Rust's ownership system prevents data races
   - Mutexes protect shared state
   - Safe concurrent access to hardware

4. **Resource Protection**
   - Recording buffer locks prevent conflicts
   - Graceful WebSocket client lagging handling
   - Automatic memory cleanup (RAII)

### Security Recommendations

For production deployment:
- Deploy behind reverse proxy with authentication (nginx + basic auth)
- Use network isolation / firewall rules
- Always enable HTTPS on untrusted networks
- Consider VPN for remote access
- Add rate limiting for API endpoints

## Key Architectural Patterns

### 1. Shared State via Arc + Mutex

```rust
pub struct AppState(Arc<State>);

struct State {
    ad9361: tokio::sync::Mutex<Ad9361>,
    ip_core: std::sync::Mutex<IpCore>,
    recorder: RecorderState,
    geolocation: std::sync::Mutex<Option<Geolocation>>,
    spectrometer_config: SpectrometerConfig,
}
```

Benefits:
- Thread-safe shared access
- Cheap cloning (Arc)
- Async-aware mutexes where needed

### 2. Dependency Injection

```rust
async fn get_ad9361(State(state): State<AppState>) -> Result<Json<Ad9361>, JsonError> {
    // state automatically extracted by Axum
}
```

Benefits:
- Clean handler signatures
- Type-safe state access
- No global variables

### 3. Unified Error Handling

```rust
struct JsonError(maia_json::Error);

impl IntoResponse for JsonError {
    fn into_response(self) -> Response {
        (StatusCode::from_u16(...), json).into_response()
    }
}
```

All errors return consistent JSON format:
```json
{
  "http_status_code": 400,
  "error_description": "...",
  "suggested_action": "Alert" | "Log" | "Ignore"
}
```

### 4. Async Streaming

Recording downloads use async streams:
```rust
tokio_tar::Builder → DuplexStream → ReaderStream → Body::from_stream()
```

Benefits:
- Memory efficient (no buffering entire file)
- Non-blocking I/O
- Concurrent request handling

### 5. Broadcast Channels for WebSocket

```rust
broadcast::channel(16) → Multiple receivers
```

Waterfall data shared among all connected WebSocket clients efficiently.

## Performance Optimizations

### 1. Zero-Copy Recording Playback
- Memory-mapped device buffers (`mmap`)
- Direct streaming from kernel memory
- No intermediate copies

### 2. Async Everything
- All I/O is non-blocking
- Tokio multi-threaded runtime
- Concurrent API request handling

### 3. CPU-Intensive Work Offloading
```rust
tokio::task::spawn_blocking(|| {
    // DDC filter design (pm-remez)
    // LZ4 decompression
    // mmap operations
})
```

Prevents blocking the async runtime.

### 4. Efficient Data Structures
- Bytes (Arc-based byte buffer, cheap clones)
- BytesMut for building buffers
- Stream-based responses

## Notable Implementation Details

### 1. 12-bit IQ Unpacking

The recorder supports 12-bit IQ mode, which requires unpacking:

```rust
fn unpack_12bit_to_16bit(output: &mut [u8], input: &[u8]) {
    // Converts 3 bytes → 4 bytes (two 12-bit I/Q to two 16-bit I/Q)
}
```

This is done on-the-fly during streaming.

### 2. Automatic Recording Timeout

When `maximum_duration` is set:

```rust
tokio::spawn(async move {
    tokio::select! {
        _ = token.cancelled() => return,
        _ = tokio::time::sleep(duration + 100ms) => {
            state.ip_core().lock().unwrap().recorder_stop()
        }
    }
});
```

Background task automatically stops recording after timeout.

### 3. SigMF Integration

Recordings are packaged as SigMF archives:

```
recording.sigmf (tar file)
├── recording/
│   ├── recording.sigmf-meta  (JSON metadata)
│   └── recording.sigmf-data  (binary IQ data)
```

Metadata includes:
- Sample rate, frequency, datatype
- Geolocation (if set)
- Timestamp (UTC)
- Author, description

### 4. IQEngine Protocol Compliance

The server implements the IQEngine datasource API:
- `/api/datasources/*/meta` - SigMF with traceability
- `/api/datasources/*/iq-data` - Block-based data access
- `/api/datasources/*/minimap-data` - Downsampled preview

This allows IQEngine web app to load recordings directly from the device.

## File Organization

```
maia-httpd/
├── src/
│   ├── main.rs           # Entry point
│   ├── app.rs            # Application state
│   ├── args.rs           # CLI argument parsing
│   ├── httpd.rs          # Server setup
│   ├── httpd/
│   │   ├── api.rs        # GET /api
│   │   ├── ad9361.rs     # AD9361 endpoints
│   │   ├── ddc.rs        # DDC endpoints
│   │   ├── spectrometer.rs
│   │   ├── recording.rs  # Recorder control + download
│   │   ├── recording/iqengine.rs
│   │   ├── geolocation.rs
│   │   ├── time.rs
│   │   ├── version.rs
│   │   ├── websocket.rs  # Waterfall WebSocket
│   │   └── zeros.rs      # Benchmarking
│   ├── fpga.rs           # FPGA IP core interface
│   ├── iio.rs            # AD9361 IIO interface
│   └── ...
├── maia-json/            # JSON schemas (shared with WASM UI)
└── maia-pac/             # FPGA register definitions
```

## Dependencies Analysis

### Core Web Framework Stack
- **axum** 0.8 - High-level web framework
- **axum-server** 0.7.1 - TLS-enabled server
- **tower-http** 0.6 - HTTP middleware (static files, tracing)
- **hyper** 1.1 - Low-level HTTP implementation
- **tokio** 1.x - Async runtime

### Serialization
- **serde** + **serde_json** - JSON processing
- **maia-json** (local) - Shared JSON schemas

### Cryptography & TLS
- **aws-lc-rs** 1.x - Cryptography provider (AWS libcrypto)
- Built with `bindgen` feature for ARM cross-compilation

### Hardware Interface
- **libc** 0.2 - System calls (mmap, time setting)
- **nix** 0.30 - Safe POSIX bindings (ioctl, time)
- **page_size** 0.6 - Memory page size detection

### Data Processing
- **lz4_flex** 0.11.2 - LZ4 compression/decompression
- **tokio-tar** 0.3 - Async tar archive creation
- **pm-remez** 0.2 - FIR filter design (Parks-McClellan)

### Utilities
- **anyhow** 1.0 - Error handling
- **bytes** 1.2 - Efficient byte buffers
- **chrono** 0.4 - Date/time handling
- **clap** 4.0 - CLI argument parsing
- **tracing** + **tracing-subscriber** - Logging

## Strengths

1. **Type Safety**: Rust + Axum provide compile-time guarantees
2. **Performance**: Async I/O, zero-copy streaming, efficient concurrency
3. **Clean Architecture**: Well-organized modules, dependency injection
4. **Standards Compliance**: SigMF, IQEngine, WebSocket
5. **Developer Experience**: Good error messages, structured logging
6. **Cross-Platform**: Runs on ARM (Pluto) and x86_64

## Weaknesses / Areas for Improvement

1. **No Authentication**: Open access to all endpoints
2. **No Rate Limiting**: Vulnerable to DoS
3. **Hardcoded Values**: FFT size (4096), WebSocket buffer (16)
4. **Limited Configuration**: Many parameters require recompilation
5. **No API Versioning**: Breaking changes could affect clients
6. **Documentation**: API docs not auto-generated from code

## Comparison to Alternatives

### Why Axum over alternatives?

**vs. Actix-Web**: 
- Axum has simpler API, better type safety
- Both have excellent performance
- Axum leverages tower ecosystem

**vs. Rocket**:
- Axum is more flexible, less "magical"
- Better async support
- Rocket requires nightly Rust (Axum uses stable)

**vs. warp**:
- Axum has cleaner handler signatures
- Better error handling ergonomics
- Similar performance characteristics

## Conclusion

maia-httpd is a well-architected HTTP server that effectively leverages Rust's strengths:

- **Safety**: No data races, memory leaks, or undefined behavior
- **Performance**: Async I/O, efficient streaming, minimal overhead
- **Maintainability**: Clean separation of concerns, type-safe APIs
- **Functionality**: Comprehensive REST API, WebSocket support, static serving

The choice of Axum as the web framework is well-justified, providing an excellent balance of performance, ergonomics, and type safety.

Key areas for enhancement:
- Add authentication layer
- Implement rate limiting
- Consider API versioning strategy
- Add OpenAPI/Swagger documentation generation

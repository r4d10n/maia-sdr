# Maia HTTPD - HTTP Server API Documentation

## Overview

maia-httpd is the HTTP server component of Maia SDR, implemented in Rust using the Axum web framework. It provides a RESTful API for controlling the software-defined radio, streaming waterfall data via WebSockets, and serving the Web UI.

## Web Server Framework

**Framework**: [Axum](https://github.com/tokio-rs/axum) v0.8  
**Runtime**: Tokio async runtime  
**Protocol Support**: HTTP and HTTPS  
**WebSocket Support**: Yes (for waterfall streaming)

### Key Dependencies

- **axum**: Web application framework
- **axum-server**: Server with TLS/HTTPS support via rustls
- **tower-http**: HTTP middleware (static file serving, tracing)
- **tokio**: Async runtime
- **serde/serde_json**: JSON serialization/deserialization

### Server Configuration

Default ports:
- HTTP: `0.0.0.0:8000`
- HTTPS: `0.0.0.0:443`

Command-line arguments:
```bash
maia-httpd --listen <HTTP_ADDR> --listen-https <HTTPS_ADDR> \
           --ssl-cert <CERT_PATH> --ssl-key <KEY_PATH> \
           --ca-cert <CA_CERT_PATH>
```

## Architecture

### Application State

The server uses a shared application state (`AppState`) that provides thread-safe access to:

- **AD9361 Device**: Mutex-protected IIO interface to the AD9361 transceiver
- **FPGA IP Core**: Control interface for the Maia SDR FPGA logic
- **Recorder State**: IQ recording buffer and metadata
- **Geolocation**: Optional device location
- **Spectrometer Config**: Waterfall/FFT configuration

### Request Handling Flow

1. HTTP request arrives at Axum router
2. Router matches URL path and HTTP method
3. Handler extracts application state via dependency injection
4. Handler performs operation (reads/writes hardware, processes data)
5. Response serialized as JSON or binary stream
6. Errors converted to JSON error responses with appropriate HTTP status codes

### Error Handling

All API errors return JSON responses conforming to the `maia_json::Error` schema:

```json
{
  "http_status_code": 400,
  "error_description": "Human-readable error message",
  "suggested_action": "Alert" | "Log" | "Ignore"
}
```

Error types:
- **Client errors** (400): Invalid parameters, validation failures
- **Server errors** (500): Hardware failures, internal errors

## API Endpoints

### Core API Endpoint

#### GET /api

Returns the complete system state in a single request.

**Response**: `application/json`

```json
{
  "ad9361": { ... },
  "ddc": { ... },
  "geolocation": { ... },
  "recorder": { ... },
  "recording_metadata": { ... },
  "spectrometer": { ... },
  "time": { ... },
  "versions": { ... }
}
```

**Example**:
```bash
curl http://localhost:8000/api
```

---

### AD9361 Transceiver Control

#### GET /api/ad9361

Get current AD9361 configuration.

**Response**:
```json
{
  "sampling_frequency": 61440000,
  "rx_rf_bandwidth": 56000000,
  "tx_rf_bandwidth": 56000000,
  "rx_lo_frequency": 2400000000,
  "tx_lo_frequency": 2400000000,
  "rx_gain": 73.0,
  "rx_gain_mode": "Manual",
  "tx_gain": -10.0
}
```

**Example**:
```bash
curl http://localhost:8000/api/ad9361
```

#### PUT /api/ad9361

Set all AD9361 parameters (replaces current configuration).

**Request Body**: Same as GET response

**Example**:
```bash
curl -X PUT http://localhost:8000/api/ad9361 \
  -H "Content-Type: application/json" \
  -d '{
    "sampling_frequency": 61440000,
    "rx_rf_bandwidth": 56000000,
    "tx_rf_bandwidth": 56000000,
    "rx_lo_frequency": 2450000000,
    "tx_lo_frequency": 2450000000,
    "rx_gain": 70.0,
    "rx_gain_mode": "Manual",
    "tx_gain": -10.0
  }'
```

#### PATCH /api/ad9361

Update specific AD9361 parameters (partial update).

**Request Body**: Any subset of AD9361 fields

**Example** (tune to 915 MHz):
```bash
curl -X PATCH http://localhost:8000/api/ad9361 \
  -H "Content-Type: application/json" \
  -d '{"rx_lo_frequency": 915000000}'
```

**Example** (change gain mode):
```bash
curl -X PATCH http://localhost:8000/api/ad9361 \
  -H "Content-Type: application/json" \
  -d '{"rx_gain_mode": "FastAttack"}'
```

**Gain Modes**:
- `"Manual"`: Manual gain control
- `"FastAttack"`: Fast attack AGC
- `"SlowAttack"`: Slow attack AGC
- `"Hybrid"`: Hybrid AGC

---

### Digital Down Converter (DDC)

#### GET /api/ddc/config

Get current DDC configuration including FIR filter coefficients.

**Response**:
```json
{
  "enabled": true,
  "frequency": 100000.0,
  "decimation": 8,
  "input_sampling_frequency": 61440000.0,
  "output_sampling_frequency": 7680000.0,
  "max_input_sampling_frequency": 61440000.0,
  "fir1": {
    "coefficients": [1, 2, 3, ...],
    "decimation": 2
  },
  "fir2": {
    "coefficients": [...],
    "decimation": 2
  },
  "fir3": {
    "coefficients": [...],
    "decimation": 2
  }
}
```

**Example**:
```bash
curl http://localhost:8000/api/ddc/config
```

#### PUT /api/ddc/config

Set DDC configuration with custom FIR filter coefficients.

**Request Body**:
```json
{
  "frequency": 100000.0,
  "fir1": {
    "coefficients": [1, 2, 3, ...],
    "decimation": 2
  },
  "fir2": null,
  "fir3": null
}
```

Set `fir2` or `fir3` to `null` to bypass those filter stages.

#### PATCH /api/ddc/config

Update DDC frequency without changing filter configuration.

**Example**:
```bash
curl -X PATCH http://localhost:8000/api/ddc/config \
  -H "Content-Type: application/json" \
  -d '{"frequency": 50000.0}'
```

#### PUT /api/ddc/design

Design DDC filters automatically using pm-remez algorithm.

**Request Body**:
```json
{
  "frequency": 100000.0,
  "decimation": 8,
  "transition_bandwidth": 0.2,
  "passband_ripple": 0.05,
  "stopband_attenuation_db": 60.0,
  "stopband_one_over_f": false
}
```

**Parameters**:
- `frequency`: DDC center frequency offset (Hz)
- `decimation`: Total decimation factor
- `transition_bandwidth`: Fraction of output bandwidth for transition (0-1)
- `passband_ripple`: Maximum passband ripple
- `stopband_attenuation_db`: Stopband attenuation in dB
- `stopband_one_over_f`: Use 1/f response in stopband

**Example**:
```bash
curl -X PUT http://localhost:8000/api/ddc/design \
  -H "Content-Type: application/json" \
  -d '{
    "frequency": 100000.0,
    "decimation": 8,
    "stopband_attenuation_db": 70.0
  }'
```

---

### Spectrometer (Waterfall)

#### GET /api/spectrometer

Get spectrometer configuration.

**Response**:
```json
{
  "input": "AD9361",
  "input_sampling_frequency": 61440000.0,
  "output_sampling_frequency": 30.0,
  "number_integrations": 500,
  "fft_size": 4096,
  "mode": "Average"
}
```

**Fields**:
- `input`: `"AD9361"` or `"DDC"` (spectrometer input source)
- `fft_size`: FFT size (read-only, currently hardcoded to 4096)
- `mode`: `"Average"` or `"PeakDetect"`

**Example**:
```bash
curl http://localhost:8000/api/spectrometer
```

#### PATCH /api/spectrometer

Update spectrometer configuration.

**Example** (change to DDC input):
```bash
curl -X PATCH http://localhost:8000/api/spectrometer \
  -H "Content-Type: application/json" \
  -d '{"input": "DDC"}'
```

**Example** (set output rate):
```bash
curl -X PATCH http://localhost:8000/api/spectrometer \
  -H "Content-Type: application/json" \
  -d '{"output_sampling_frequency": 50.0}'
```

**Example** (set peak detect mode):
```bash
curl -X PATCH http://localhost:8000/api/spectrometer \
  -H "Content-Type: application/json" \
  -d '{"mode": "PeakDetect"}'
```

---

### IQ Recorder

#### GET /api/recorder

Get IQ recorder status.

**Response**:
```json
{
  "state": "Stopped",
  "mode": "IQ12bit",
  "prepend_timestamp": false,
  "maximum_duration": 0.0
}
```

**Recorder States**:
- `"Stopped"`: Not recording
- `"Running"`: Currently recording
- `"Stopping"`: Stop command issued, waiting for completion

**Recorder Modes**:
- `"IQ8bit"`: 8-bit sampling (MSBs only)
- `"IQ12bit"`: 12-bit sampling (full ADC or DDC MSBs)
- `"IQ16bit"`: 16-bit sampling (DDC output only)

**Example**:
```bash
curl http://localhost:8000/api/recorder
```

#### PATCH /api/recorder

Control recorder and update settings.

**Example** (start recording):
```bash
curl -X PATCH http://localhost:8000/api/recorder \
  -H "Content-Type: application/json" \
  -d '{"state_change": "Start"}'
```

**Example** (stop recording):
```bash
curl -X PATCH http://localhost:8000/api/recorder \
  -H "Content-Type: application/json" \
  -d '{"state_change": "Stop"}'
```

**Example** (set recording mode):
```bash
curl -X PATCH http://localhost:8000/api/recorder \
  -H "Content-Type: application/json" \
  -d '{"mode": "IQ16bit"}'
```

**Example** (set maximum duration to 10 seconds):
```bash
curl -X PATCH http://localhost:8000/api/recorder \
  -H "Content-Type: application/json" \
  -d '{"maximum_duration": 10.0}'
```

**Example** (enable timestamp in filename):
```bash
curl -X PATCH http://localhost:8000/api/recorder \
  -H "Content-Type: application/json" \
  -d '{"prepend_timestamp": true}'
```

---

### Recording Metadata

#### GET /api/recording/metadata

Get metadata for the current/last recording.

**Response**:
```json
{
  "filename": "recording",
  "description": "",
  "author": "",
  "geolocation": {
    "point": null
  }
}
```

**Example**:
```bash
curl http://localhost:8000/api/recording/metadata
```

#### PUT /api/recording/metadata

Set all recording metadata.

**Example**:
```bash
curl -X PUT http://localhost:8000/api/recording/metadata \
  -H "Content-Type: application/json" \
  -d '{
    "filename": "my_recording",
    "description": "FM broadcast band capture",
    "author": "K6BSD",
    "geolocation": {
      "point": {
        "latitude": 37.7749,
        "longitude": -122.4194,
        "altitude": 10.0
      }
    }
  }'
```

#### PATCH /api/recording/metadata

Update specific metadata fields.

**Example**:
```bash
curl -X PATCH http://localhost:8000/api/recording/metadata \
  -H "Content-Type: application/json" \
  -d '{"description": "Updated description"}'
```

---

### Recording Download

#### GET /recording

Download the last IQ recording as a SigMF archive (.tar file).

**Response**: `application/x-tar`  
**Headers**:
- `Content-Disposition`: `attachment; filename="<name>.sigmf"`
- `Content-Length`: Size in bytes

The response is a tar archive containing:
- `<name>/<name>.sigmf-meta`: SigMF metadata JSON
- `<name>/<name>.sigmf-data`: Binary IQ data

**Example**:
```bash
curl http://localhost:8000/recording -o recording.sigmf
```

**Extract the archive**:
```bash
tar xvf recording.sigmf
```

---

### Geolocation

#### GET /api/geolocation

Get device geolocation.

**Response**:
```json
{
  "point": {
    "latitude": 37.7749,
    "longitude": -122.4194,
    "altitude": 10.0
  }
}
```

Or if not set:
```json
{
  "point": null
}
```

**Example**:
```bash
curl http://localhost:8000/api/geolocation
```

#### PUT /api/geolocation

Set device geolocation.

**Example**:
```bash
curl -X PUT http://localhost:8000/api/geolocation \
  -H "Content-Type: application/json" \
  -d '{
    "point": {
      "latitude": 37.7749,
      "longitude": -122.4194,
      "altitude": 10.0
    }
  }'
```

**Example** (clear geolocation):
```bash
curl -X PUT http://localhost:8000/api/geolocation \
  -H "Content-Type: application/json" \
  -d '{"point": null}'
```

**Validation**:
- Latitude: -90.0 to +90.0 degrees
- Longitude: -180.0 to +180.0 degrees
- Altitude: optional (meters)

---

### System Time

#### GET /api/time

Get system time.

**Response**:
```json
{
  "time": 1699999999999.0
}
```

The `time` field contains milliseconds since UNIX epoch (compatible with JavaScript `Date.now()`).

**Example**:
```bash
curl http://localhost:8000/api/time
```

#### PUT /api/time

Set system time (requires appropriate permissions).

**Example**:
```bash
curl -X PUT http://localhost:8000/api/time \
  -H "Content-Type: application/json" \
  -d '{"time": 1699999999999.0}'
```

#### PATCH /api/time

Same as PUT (both update the system time).

---

### Version Information

#### GET /api/versions

Get version information for all components.

**Response**:
```json
{
  "firmware_version": "v0.7",
  "maia_httpd_git": "abc123",
  "maia_httpd_version": "0.6.1",
  "maia_hdl_version": "0.5"
}
```

**Example**:
```bash
curl http://localhost:8000/api/versions
```

#### GET /version

**Deprecated** - Returns an HTML page with version information. Use `/api/versions` instead.

---

### WebSocket - Waterfall Streaming

#### GET /waterfall

Upgrade to WebSocket for real-time waterfall data streaming.

**Protocol**: WebSocket  
**Message Format**: Binary (LZ4-compressed FFT data)

**JavaScript Example**:
```javascript
const ws = new WebSocket('ws://localhost:8000/waterfall');

ws.onmessage = (event) => {
  // event.data contains compressed waterfall data
  const blob = event.data;
  // Decompress and process FFT data...
};

ws.onerror = (error) => {
  console.error('WebSocket error:', error);
};

ws.onclose = () => {
  console.log('WebSocket closed');
};
```

**Behavior**:
- Server broadcasts waterfall updates to all connected clients
- If a client lags behind, it skips frames (logged as "lagged N items")
- Connection automatically handles ping/pong for keep-alive

---

### IQEngine Integration

The server includes built-in integration with [IQEngine](https://iqengine.org/) for visualizing recordings.

#### GET /api/datasources/maiasdr/maiasdr/recording/meta

Get SigMF metadata in IQEngine format.

**Response**: JSON (SigMF metadata with IQEngine extensions)

**Example**:
```bash
curl http://localhost:8000/api/datasources/maiasdr/maiasdr/recording/meta
```

#### GET /api/datasources/maiasdr/maiasdr/recording/iq-data

Get IQ data blocks for IQEngine.

**Query Parameters**:
- `block_indexes_str`: Comma-separated block indices
- `block_size`: Samples per block

**Response**: Binary IQ data

**Example**:
```bash
curl "http://localhost:8000/api/datasources/maiasdr/maiasdr/recording/iq-data?block_indexes_str=0,1,2&block_size=4096"
```

#### GET /api/datasources/maiasdr/maiasdr/recording/minimap-data

Get minimap data for IQEngine (downsampled overview).

**Response**: Binary IQ data (64 samples × 1000 FFTs)

**Example**:
```bash
curl http://localhost:8000/api/datasources/maiasdr/maiasdr/recording/minimap-data
```

#### GET /view/api/maiasdr/maiasdr/recording

Open IQEngine viewer for the current recording.

**Response**: HTML page (IQEngine viewer)

Open this URL in a browser to visualize the recording interactively.

---

### Benchmarking Endpoint

#### GET /zeros

Stream infinite zeros for benchmarking HTTP throughput.

**Response**: Infinite binary stream of zeros (4096-byte chunks)

Useful for testing network bandwidth and HTTP performance without hardware involvement.

**Example**:
```bash
curl http://localhost:8000/zeros | pv > /dev/null
```

---

## Static File Serving

### Web UI (WASM)

The server serves the Maia SDR Web UI built with WebAssembly.

**Fallback Route**: `/*`

All requests not matching API routes are served from the current working directory as static files.

**File Structure**:
```
.
├── index.html          # Main UI entry point
├── pkg/
│   ├── maia_wasm.js    # WASM JavaScript bindings
│   └── maia_wasm_bg.wasm  # Compiled WASM module
└── ...
```

**Example**:
```
http://localhost:8000/           → index.html
http://localhost:8000/pkg/maia_wasm.js  → WASM bindings
```

### IQEngine Assets

IQEngine viewer assets are served compressed with LZ4.

**Route**: `/assets/{filename}`

**Handler**: Decompresses `.lz4` files on-the-fly and serves with correct MIME type.

**Example**:
```
http://localhost:8000/assets/main.js  → iqengine/main.js.lz4 (decompressed)
```

### CA Certificate

If configured with `--ca-cert`, the CA certificate is available for download.

**Route**: `/ca.crt`

**Example**:
```bash
curl http://localhost:8000/ca.crt -o ca.crt
```

---

## Authentication and Security

### Current Implementation

**Authentication**: None (open access)

The current implementation does not include authentication or authorization. The server trusts all clients on the network.

### Security Measures

1. **HTTPS Support**: Optional TLS/SSL via rustls
   - Requires `--ssl-cert` and `--ssl-key` parameters
   - Uses modern TLS configuration (aws-lc-rs cryptography provider)

2. **Input Validation**: 
   - JSON schema validation via serde
   - Range validation for frequencies, gains, and geolocation
   - Error handling prevents crashes from invalid input

3. **Safe Concurrency**:
   - All shared state protected by mutexes
   - No data races due to Rust's type system

4. **Resource Protection**:
   - Recording buffer locks prevent concurrent access during recording
   - Graceful handling of lagging WebSocket clients

### Recommended Deployment Practices

For production deployment:

1. **Network Isolation**: Run on isolated network or use firewall rules
2. **Reverse Proxy**: Use nginx or similar with authentication
3. **TLS**: Always enable HTTPS in untrusted networks
4. **VPN**: Consider VPN access for remote operation

---

## How HTTP Serves the WASM UI

### Serving Strategy

The server uses a **fallback routing strategy**:

1. **Priority 1**: API routes (`/api/*`, `/waterfall`, `/recording`, etc.)
2. **Priority 2**: IQEngine routes (`/view/*`, `/assets/*`)
3. **Priority 3**: Static files (everything else)

```rust
Router::new()
    // API routes (highest priority)
    .route("/api", get(api::get_api))
    .route("/api/ad9361", get(...).put(...).patch(...))
    // ... more API routes ...
    
    // IQEngine routes
    .route("/view/api/maiasdr/maiasdr/recording", 
           ServeFile::new("iqengine/index.html"))
    .route("/assets/{filename}", get(iqengine::serve_assets))
    
    // Fallback to static files (lowest priority)
    .fallback_service(ServeDir::new("."))
```

### WASM Loading Flow

1. User navigates to `http://localhost:8000/`
2. Server serves `index.html` from current directory
3. Browser parses HTML and requests JavaScript: `pkg/maia_wasm.js`
4. Server serves JavaScript from `pkg/` directory
5. JavaScript initializes and requests WASM: `pkg/maia_wasm_bg.wasm`
6. Server serves WASM binary with `application/wasm` MIME type
7. Browser instantiates WASM module
8. UI connects to `/waterfall` WebSocket for real-time data
9. UI makes API calls to control hardware

### MIME Type Handling

Static files are served with correct MIME types using the `mime_guess` crate:

- `.html` → `text/html`
- `.js` → `application/javascript`
- `.wasm` → `application/wasm`
- `.css` → `text/css`
- `.json` → `application/json`

### Compressed Asset Serving

IQEngine assets are stored compressed (`.lz4`) to reduce storage:

1. Browser requests `/assets/main.js`
2. Server reads `iqengine/main.js.lz4`
3. Server decompresses using LZ4 in a blocking thread (CPU-intensive)
4. Server infers MIME type from original filename (`main.js`)
5. Server returns decompressed content with correct headers

This reduces storage requirements while maintaining compatibility with browsers.

---

## Request/Response Examples

### Complete Workflow: Start Recording

```bash
# 1. Set recording metadata
curl -X PATCH http://localhost:8000/api/recording/metadata \
  -H "Content-Type: application/json" \
  -d '{
    "filename": "test_recording",
    "description": "Test recording at 915 MHz",
    "author": "Test User"
  }'

# 2. Configure AD9361
curl -X PATCH http://localhost:8000/api/ad9361 \
  -H "Content-Type: application/json" \
  -d '{
    "rx_lo_frequency": 915000000,
    "rx_gain": 70.0
  }'

# 3. Set recorder mode
curl -X PATCH http://localhost:8000/api/recorder \
  -H "Content-Type: application/json" \
  -d '{"mode": "IQ12bit", "maximum_duration": 5.0}'

# 4. Start recording
curl -X PATCH http://localhost:8000/api/recorder \
  -H "Content-Type: application/json" \
  -d '{"state_change": "Start"}'

# 5. Wait for recording to complete (automatic after 5 seconds)

# 6. Download recording
curl http://localhost:8000/recording -o test_recording.sigmf
```

### Complete Workflow: Configure DDC

```bash
# 1. Design DDC filter for 100 kHz offset, 8x decimation
curl -X PUT http://localhost:8000/api/ddc/design \
  -H "Content-Type: application/json" \
  -d '{
    "frequency": 100000.0,
    "decimation": 8,
    "transition_bandwidth": 0.15,
    "stopband_attenuation_db": 70.0
  }'

# 2. Verify DDC configuration
curl http://localhost:8000/api/ddc/config | jq

# 3. Configure spectrometer to use DDC output
curl -X PATCH http://localhost:8000/api/spectrometer \
  -H "Content-Type: application/json" \
  -d '{"input": "DDC"}'
```

---

## Error Responses

### Example: Invalid Parameter

**Request**:
```bash
curl -X PATCH http://localhost:8000/api/geolocation \
  -H "Content-Type: application/json" \
  -d '{"point": {"latitude": 100.0, "longitude": 0.0}}'
```

**Response** (400 Bad Request):
```json
{
  "http_status_code": 400,
  "error_description": "latitude is not between -90 and +90 degrees",
  "suggested_action": "Alert"
}
```

### Example: Recording In Progress

**Request**:
```bash
curl http://localhost:8000/recording
```

**Response** (400 Bad Request):
```json
{
  "http_status_code": 400,
  "error_description": "recording in progress",
  "suggested_action": "Alert"
}
```

### Example: Hardware Error

**Response** (500 Internal Server Error):
```json
{
  "http_status_code": 500,
  "error_description": "failed to set AD9361 frequency: device error",
  "suggested_action": "Log"
}
```

---

## Performance Considerations

### Async I/O

All I/O operations use Tokio async runtime for maximum concurrency:
- Multiple API requests handled concurrently
- WebSocket streaming doesn't block HTTP requests
- File I/O is non-blocking

### Blocking Operations

CPU-intensive operations run in dedicated blocking threads:
- DDC filter design (pm-remez algorithm)
- LZ4 decompression of assets
- Memory mapping of recording buffer

### Memory Efficiency

- **Zero-copy streaming**: Recording data streamed directly from mmap'd memory
- **Broadcast channels**: Waterfall data shared among multiple WebSocket clients
- **Chunked transfers**: Large recordings sent in 64KB chunks

### Waterfall Bandwidth

Typical waterfall update rate: 30-50 Hz  
FFT size: 4096 bins  
Data per update: ~16 KB (compressed)  
Bandwidth per client: ~500 KB/s

---

## Development and Testing

### Running Locally

```bash
cd maia-httpd
cargo run -- --listen 127.0.0.1:8000
```

### Testing API Endpoints

```bash
# Get complete system state
curl http://localhost:8000/api | jq

# Monitor waterfall in terminal
websocat ws://localhost:8000/waterfall | xxd | head

# Download and inspect recording
curl http://localhost:8000/recording -o test.sigmf
tar -tzf test.sigmf
```

### Building for Production

```bash
# Build for ARM (Pluto SDR)
cross build --release --target armv7-unknown-linux-gnueabihf

# Build for x86_64
cargo build --release
```

---

## API Schema Documentation

Complete JSON schema definitions are available in the `maia-json` crate:
- [docs.rs/maia-json](https://docs.rs/maia-json/)

All request and response types are fully documented with field descriptions and constraints.

---

## Related Documentation

- [Maia SDR Homepage](https://maia-sdr.org/)
- [Maia SDR GitHub](https://github.com/maia-sdr/maia-sdr/)
- [Axum Documentation](https://docs.rs/axum/)
- [SigMF Specification](https://github.com/gnuradio/SigMF)
- [IQEngine](https://iqengine.org/)

---

## Summary

The maia-httpd server provides a comprehensive REST API for controlling all aspects of the Maia SDR system:

- **Hardware Control**: AD9361 transceiver, DDC, spectrometer
- **Recording**: IQ data capture with SigMF metadata
- **Streaming**: Real-time waterfall via WebSocket
- **Visualization**: Built-in IQEngine integration
- **Web UI**: Serves WASM-based user interface

The server is built with modern async Rust, providing high performance, safety, and concurrent access to SDR hardware.

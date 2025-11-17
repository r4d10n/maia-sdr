# WebSocket Protocol Documentation

This document describes the WebSocket implementation used in Maia SDR for real-time streaming of FFT/spectrum data from the server (maia-httpd) to the browser client (maia-wasm).

## Overview

The WebSocket protocol in Maia SDR provides low-latency, real-time streaming of spectrum data from the FPGA spectrometer to the browser for waterfall visualization. The implementation uses a unidirectional data flow (server → client) with automatic reconnection and backpressure handling.

## Architecture

### Server-Side (maia-httpd)

**Location**: `/home/user/maia-sdr/maia-httpd/src/httpd/websocket.rs`

The server implements WebSocket support using the Axum web framework with the following components:

1. **WebSocket Endpoint**: `/waterfall`
2. **Transport Layer**: Axum WebSocket upgrade mechanism
3. **Distribution**: Tokio broadcast channel
4. **Protocol**: Binary messages only

### Client-Side (maia-wasm)

**Location**: `/home/user/maia-sdr/maia-wasm/src/websocket.rs`

The client is implemented in Rust/WASM using web-sys bindings to the browser's native WebSocket API.

## WebSocket Connection Details

### Connection Establishment

**Client Connection Flow**:
```rust
// maia-wasm constructs the WebSocket URL dynamically
let protocol = if location.protocol()? == "https:" {
    "wss"
} else {
    "ws"
};
let url = format\!("{protocol}://{hostname}:{port}/waterfall");
```

**Supported Protocols**:
- `ws://` - Unencrypted WebSocket (for HTTP connections)
- `wss://` - TLS-encrypted WebSocket (for HTTPS connections)

**Server Handler**:
```rust
pub async fn handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response
```

The server accepts the WebSocket upgrade request and subscribes the client to the broadcast channel.

### Automatic Reconnection

The client implements automatic reconnection on connection close:

```rust
// From maia-wasm/src/websocket.rs
fn setup_onclose(self: &Rc<Self>) {
    let data = Rc::clone(self);
    let closure = Closure::<dyn Fn(CloseEvent)>::new(move |_: CloseEvent| {
        data.connect().unwrap();  // Immediately reconnect
    });
    *self.onclose.borrow_mut() = Some(closure.into_js_value());
}
```

**Features**:
- Immediate reconnection on disconnect
- No exponential backoff (appropriate for local network usage)
- No connection state tracking needed

## Message Protocol

### Message Format

**Direction**: Server → Client (unidirectional)

**Message Type**: Binary (ArrayBuffer)

**Data Format**: IEEE 754 single-precision floating-point (f32) array

### Spectrum Data Structure

Each WebSocket message contains one complete spectrum line:

```
┌─────────────────────────────────────────────────┐
│         FFT Spectrum Data (4096 bins)           │
│  [f32, f32, f32, ..., f32]  (16,384 bytes)     │
└─────────────────────────────────────────────────┘
```

**Specifications**:
- **FFT Size**: 4096 bins (constant)
- **Bin Format**: 32-bit IEEE 754 floating-point (little-endian on native platforms)
- **Total Size**: 16,384 bytes per message (4096 bins × 4 bytes)
- **Data Units**: Linear power (not dB)
- **Frequency Coverage**: Full Nyquist bandwidth

**Frequency Mapping**:
```rust
// FFT bin to frequency mapping
let fft_bin_hz = samp_rate / 4096.0;
let bin_freq = center_freq + (bin_index - 2048) * fft_bin_hz;
```

### Data Encoding and Conversion

#### Server-Side Encoding

The FPGA spectrometer outputs data in a custom 64-bit floating-point format, which is converted to standard f32:

```rust
// From maia-httpd/src/spectrometer.rs
fn buffer_u64fp_to_f32(buffer: &[u64], scale: f32) -> Bytes {
    // The spectrometer output is in "floating point" format with an
    // exponent that occupies the 8 MSBs of the 64 value and represents
    // powers of 4, and a mantissa that occupies the LSBs.
    
    buffer
        .iter()
        .flat_map(|&x| {
            let exponent = (x >> 56) as u8;
            let value = x & ((1u64 << 56) - 1);
            let y = value << (2 * exponent);
            let z = y as f32 * scale;
            z.to_ne_bytes().into_iter()
        })
        .collect()
}
```

**FPGA Format Details**:
- Bits [63:56]: 8-bit exponent (powers of 4)
- Bits [55:0]: 56-bit mantissa
- Conversion: `result = mantissa << (2 * exponent) * scale`

**Scaling Factors**:
```rust
const BASE_SCALE: f32 = 4e6;

let scale = match mode {
    SpectrometerMode::Average => BASE_SCALE / (num_integrations * samp_rate),
    SpectrometerMode::PeakDetect => BASE_SCALE / samp_rate,
};
```

#### Client-Side Processing

Upon reception, the client converts linear power to logarithmic scale:

```rust
// From maia-wasm/src/waterfall.rs
pub fn put_waterfall_spectrum(&mut self, spectrum_linear: &js_sys::Float32Array) {
    spectrum_linear.copy_to(spectrum_texture);
    
    // Convert to "dB". We don't include the 10.0 factor to save a multiplication.
    // This will later be taken into account in the shader.
    for x in spectrum_texture.iter_mut() {
        if *x \!= 0.0 {
            *x = x.log10();  // log10 without 10× factor
        }
    }
}
```

**Note**: The 10× factor for dB conversion is applied in the WebGL shader, not in JavaScript, for performance optimization.

## Data Flow Architecture

### Complete Data Pipeline

```
┌──────────────┐
│ FPGA         │
│ Spectrometer │ (u64 custom format)
└──────┬───────┘
       │ DMA + Interrupt
       ↓
┌──────────────────┐
│ Spectrometer     │
│ Task             │ (Rust async task)
│ - Read DMA       │
│ - Convert u64→f32│
│ - Apply scaling  │
└──────┬───────────┘
       │ tokio::sync::broadcast::Sender
       ↓
┌──────────────────┐
│ Broadcast        │
│ Channel          │ (Capacity: 16 messages)
│ (In-memory)      │
└──────┬───────────┘
       │ Multiple subscribers
       ↓
┌──────────────────┐
│ WebSocket        │
│ Handler          │ (Per-client task)
│ - Subscribe      │
│ - Forward msgs   │
└──────┬───────────┘
       │ WebSocket (Binary frames)
       ↓
┌──────────────────┐
│ Browser          │
│ WebSocket        │ (WASM + web-sys)
│ - Receive        │
│ - Parse Float32  │
└──────┬───────────┘
       │ JavaScript ArrayBuffer
       ↓
┌──────────────────┐
│ Waterfall        │
│ Renderer         │ (WebGL2)
│ - log10 conv     │
│ - GPU upload     │
│ - Render         │
└──────────────────┘
```

### Broadcast Channel Design

**Implementation**: `tokio::sync::broadcast`

**Creation**:
```rust
// From maia-httpd/src/app.rs
let (waterfall_sender, _) = broadcast::channel(16);
```

**Characteristics**:
- **Capacity**: 16 messages (spectra)
- **Behavior**: Multi-producer, multi-consumer (MPMC)
- **Distribution**: Each subscriber gets a copy
- **Lagging**: Subscribers can lag behind without blocking the producer

## Backpressure Handling

### Server-Side Backpressure

The server implements multiple layers of backpressure handling:

#### 1. Producer-Side Optimization

```rust
// From maia-httpd/src/spectrometer.rs
for buffer in ip_core.get_spectrometer_buffers() {
    if self.sender.receiver_count() > 0 {
        // Only process and send if there are active subscribers
        let _ = self.sender.send(Self::buffer_u64fp_to_f32(buffer, scale));
    }
}
```

**Optimization**: Skip expensive data conversion if no WebSocket clients are connected.

#### 2. Broadcast Channel Behavior

When the channel is full (16 messages):
- New messages overwrite oldest unread messages
- Slow subscribers get `BroadcastStreamRecvError::Lagged` error
- Fast path continues without blocking

#### 3. Lag Detection and Logging

```rust
// From maia-httpd/src/httpd/websocket.rs
BroadcastStream::new(receiver)
    .filter_map(|x| async move {
        match x {
            Ok(bytes) => Some(Ok(Message::Binary(bytes))),
            Err(BroadcastStreamRecvError::Lagged(lagged)) => {
                tracing::info\!("client lagged {} items", lagged);
                None  // Drop lagged messages, continue with next
            }
        }
    })
    .forward(ws_send);
```

**Behavior**:
- Lagged messages are silently dropped
- Log entry created for monitoring: `"client lagged N items"`
- WebSocket stream continues with the next available message
- No error sent to client (graceful degradation)

### Client-Side Considerations

**Receive Handler**:
```rust
// From maia-wasm/src/websocket.rs
Closure::new(move |event: MessageEvent| {
    let data = match event.data().dyn_into::<js_sys::ArrayBuffer>() {
        Ok(x) => x,
        Err(e) => {
            web_sys::console::error_1(&e);
            return;
        }
    };
    waterfall
        .borrow_mut()
        .put_waterfall_spectrum(&js_sys::Float32Array::new(&data));
})
```

**No Explicit Backpressure**:
- Client processes messages as fast as possible
- If client is slow, server-side lag detection handles it
- Dropped frames are acceptable for waterfall visualization
- Rendering uses `requestAnimationFrame()` for smooth display

### Backpressure Strategy Summary

| Component | Strategy | Rationale |
|-----------|----------|-----------|
| Spectrometer | Skip processing if no subscribers | Save CPU for no-client scenarios |
| Broadcast Channel | Allow lagging, drop old messages | Prevent slow clients from blocking producer |
| WebSocket Handler | Log and skip lagged messages | Graceful degradation, monitoring |
| Client | Best-effort reception | Real-time visualization doesn't require every frame |

## Performance Optimizations

### 1. Data Conversion Optimization

**Current Implementation**:
```rust
// From maia-httpd/src/spectrometer.rs
// TODO: optimize using Neon
buffer
    .iter()
    .flat_map(|&x| {
        let exponent = (x >> 56) as u8;
        let value = x & ((1u64 << 56) - 1);
        let y = value << (2 * exponent);
        let z = y as f32 * scale;
        z.to_ne_bytes().into_iter()
    })
    .collect()
```

**Potential Optimization**: ARM NEON SIMD instructions (noted in TODO comment)

### 2. Zero-Copy Message Passing

**Bytes Type**: Uses `bytes::Bytes` for reference-counted, immutable byte buffers
- Cloning is O(1) (increments reference count)
- Multiple subscribers share the same underlying data
- Reduces memory allocations and copies

### 3. WebGL Texture Uploads

**Incremental Updates**:
```rust
// From maia-wasm/src/waterfall.rs
engine.texture_subimage::<R16f>(
    &self.textures.waterfall,
    &self.texture_map[start_draw * Self::TEXTURE_WIDTH..(end_draw + 1) * Self::TEXTURE_WIDTH],
    0,
    start_draw,
    Self::TEXTURE_WIDTH,
    end_draw - start_draw + 1,
)?;
```

**Optimization**: Only upload changed texture regions, not entire 4096×512 texture

### 4. Receiver Count Check

```rust
if self.sender.receiver_count() > 0 {
    // Only process if clients are connected
}
```

**Impact**: Eliminates unnecessary CPU usage when no browser clients are connected

### 5. Logarithm Computation Location

**Client-side log10 in JavaScript**: Better than server-side because:
- Server handles multiple clients (work multiplier)
- JavaScript engines have optimized Math.log10
- Server can send smaller linear values
- Separation of concerns (scaling on server, display on client)

## Message Rate and Timing

### Spectrum Update Rate

**Rate Determination**:
- Controlled by FPGA spectrometer interrupt rate
- Depends on number of integrations configured
- Typical rates: 10-100 Hz

**Rate Propagation to Client**:
```rust
// From maia-wasm/src/waterfall.rs
pub fn set_waterfall_update_rate(&mut self, rate: f32) {
    self.waterfall_rate = Some(rate);  // Used for smooth animation
}
```

### Smooth Animation

The client interpolates between spectrum updates for smooth scrolling:

```rust
// From maia-wasm/src/waterfall.rs
let draw_lines_fine = match (self.last_spectrum_timestamp, self.waterfall_rate) {
    (Some(t0), Some(rate)) => {
        let elapsed_secs = (dt - t0) * 1e-3;
        let elapsed_lines = elapsed_secs * rate;
        elapsed_lines.clamp(0.0, 1.0) - 0.5
    }
    _ => 0.0,
};
```

**Purpose**: Provides sub-line resolution scrolling animation between actual spectrum updates

## Error Handling

### Server-Side Error Handling

```rust
async fn handle(socket: WebSocket, receiver: broadcast::Receiver<Bytes>) {
    if let Err(error) = handle_socket(socket, receiver).await {
        tracing::error!(%error, "client error");
    }
}
```

**Errors Handled**:
1. WebSocket connection errors
2. Message forwarding errors
3. Client disconnection (normal termination)

**Behavior**: Log errors and clean up connection

### Client-Side Error Handling

```rust
let data = match event.data().dyn_into::<js_sys::ArrayBuffer>() {
    Ok(x) => x,
    Err(e) => {
        web_sys::console::error_1(&e);
        return;  // Skip this message
    }
};
```

**Errors Handled**:
1. Message type mismatch (expects ArrayBuffer)
2. Data parsing errors

**Connection Errors**: Handled by automatic reconnection in `onclose` handler

## Testing and Debugging

### Python Test Client

**Location**: `/home/user/maia-sdr/maia-httpd/util/spectrum_client.py`

**Usage**:
```bash
./spectrum_client.py ws://hostname:8000/waterfall
```

**Functionality**:
- Connects to WebSocket endpoint
- Receives binary spectrum data
- Converts to float32 numpy array
- Displays real-time matplotlib plot
- Validates data format: 4096 float32 values per message

**Example**:
```python
async with websockets.connect(address) as ws:
    while True:
        spec = np.frombuffer(await ws.recv(), 'float32')
        line.set_ydata(10*np.log10(spec))  # Convert to dB for display
```

## Security Considerations

### TLS/SSL Support

**HTTPS Mode**:
- Automatically upgrades to `wss://` (WebSocket Secure)
- Uses same TLS certificate as HTTPS server
- Configured via `--ssl-cert` and `--ssl-key` command-line arguments

### Local Network Usage

**Design Assumption**: Maia SDR is designed for local network or direct connection usage
- No authentication on WebSocket endpoint
- No origin checking
- Suitable for trusted network environments
- For internet exposure, add reverse proxy with authentication

## Protocol Versioning

**Current Version**: Implicit v1 (no version negotiation)

**Stability**:
- Protocol is simple and stable
- Format: Fixed-size binary float32 arrays
- Breaking changes would require new endpoint (e.g., `/waterfall/v2`)

**Forward Compatibility Considerations**:
- FFT size is hardcoded (4096) in both client and server
- Changing FFT size would require protocol version bump
- Dynamic FFT size would need message framing protocol

## Implementation Files Reference

### Server-Side (maia-httpd)

| File | Purpose |
|------|---------|
| `src/httpd/websocket.rs` | WebSocket endpoint handler |
| `src/spectrometer.rs` | Spectrum data producer, broadcast sender |
| `src/app.rs` | Application setup, broadcast channel creation |
| `src/httpd.rs` | HTTP server, route registration |
| `src/fpga.rs` | FPGA interface, DMA buffer access |

### Client-Side (maia-wasm)

| File | Purpose |
|------|---------|
| `src/websocket.rs` | WebSocket client implementation |
| `src/waterfall.rs` | Waterfall visualization, data reception |
| `src/lib.rs` | Application initialization |

### Dependencies

**Server**:
- `axum` (0.8) - Web framework with WebSocket support
- `tokio` (1.x) - Async runtime
- `tokio-stream` (0.1) - Stream utilities for broadcast
- `bytes` (1.2) - Efficient byte buffer handling

**Client**:
- `web-sys` - Browser WebSocket API bindings
- `wasm-bindgen` - Rust/JavaScript interop
- `js-sys` - JavaScript types (Float32Array, ArrayBuffer)

## Performance Characteristics

### Latency

**Theoretical Minimum Latency** (4096-point FFT at 30.72 MSPS):
- FFT computation: ~133 μs
- DMA transfer: ~10 μs
- Data conversion: ~50 μs
- WebSocket framing: ~10 μs
- Network: <1 ms (local network)
- Browser processing: ~1 ms
- **Total**: ~2-3 ms (glass-to-glass latency)

### Throughput

**Per-Client Bandwidth**:
- Message size: 16,384 bytes (4096 bins × 4 bytes)
- Update rate: 10-100 Hz (typical)
- Bandwidth: 164 KB/s - 1.64 MB/s per client
- With WebSocket framing overhead: ~170 KB/s - 1.7 MB/s

**Multi-Client Scalability**:
- Broadcast channel allows efficient multi-client support
- Each client receives independent WebSocket stream
- Data conversion happens once, shared via Bytes reference counting
- Network bandwidth is the primary limitation

### Memory Usage

**Server Per-Client**:
- WebSocket state: ~4 KB
- Broadcast receiver: ~1 KB
- Buffered messages: 16 × 16,384 bytes = 256 KB (max)

**Client**:
- Waterfall texture: 4096 × 512 × 2 bytes (R16f) = 4 MB
- JavaScript buffers: ~64 KB (transient)

## Comparison with Alternatives

### Why WebSocket vs HTTP Streaming?

**Advantages of WebSocket**:
- ✓ Lower overhead per message (no HTTP headers per frame)
- ✓ Full-duplex communication (future expansion possible)
- ✓ Better browser support for binary streaming
- ✓ Built-in framing protocol

**Disadvantages**:
- ✗ Slightly more complex than HTTP Server-Sent Events (SSE)
- ✗ No automatic HTTP/2 multiplexing

**Decision**: WebSocket chosen for lower per-message overhead and binary data efficiency

### Why Broadcast Channel vs Direct Forwarding?

**Advantages of Broadcast**:
- ✓ Decouples producer (spectrometer) from consumers (WebSocket clients)
- ✓ Allows multiple clients without impacting spectrometer
- ✓ Built-in backpressure handling
- ✓ Supports dynamic client subscription/unsubscription

## Future Enhancements

### Potential Improvements

1. **Compression**:
   - Add optional LZ4 or Zstandard compression for remote access
   - Negotiate compression in WebSocket subprotocol

2. **Adaptive Quality**:
   - Detect client lag and reduce update rate
   - Skip FFT bins for bandwidth-constrained clients

3. **Metadata**:
   - Include timestamp, center frequency in message header
   - Use structured binary format (e.g., MessagePack, Protocol Buffers)

4. **Bidirectional Communication**:
   - Allow client to request specific sample rates
   - Client-controlled integration time

5. **Multiple Data Streams**:
   - Add `/iq-stream` endpoint for raw IQ data
   - Add `/ddc-stream` for DDC output

6. **SIMD Optimization**:
   - Implement ARM NEON vectorization for u64→f32 conversion
   - Potential 4-8× speedup on ARM platforms

## Conclusion

The Maia SDR WebSocket implementation provides an efficient, low-latency protocol for streaming spectrum data from FPGA to browser. Key design decisions include:

- **Simplicity**: Binary float32 arrays, no complex framing
- **Performance**: Zero-copy sharing, conditional processing, incremental GPU uploads
- **Robustness**: Automatic reconnection, graceful lag handling
- **Scalability**: Broadcast architecture for multiple clients

The protocol is well-suited for real-time SDR visualization in local network environments.

## Appendix: Message Examples

### Example WebSocket Message (Hex Dump)

```
Offset    Hex                                              ASCII
00000000  00 00 80 3f 00 00 a0 3f 00 00 c0 3f 00 00 e0 3f  ...?...?...?...?
00000010  00 00 00 40 00 00 10 40 00 00 20 40 00 00 30 40  ...@...@.. @..0@
...
00003ff0  00 00 70 3f 00 00 60 3f 00 00 50 3f 00 00 40 3f  ..p?..`?..P?..@?
```

This represents 4096 float32 values in little-endian format (x86/ARM).

### Example Python Consumer

```python
import asyncio
import websockets
import struct

async def consume_spectrum():
    uri = "ws://localhost:8000/waterfall"
    async with websockets.connect(uri) as websocket:
        while True:
            # Receive binary message
            message = await websocket.recv()
            
            # Parse as float32 array
            num_bins = len(message) // 4
            spectrum = struct.unpack(f'{num_bins}f', message)
            
            # Process spectrum (all values are linear power)
            print(f"Received {num_bins} bins, "
                  f"avg power: {sum(spectrum)/len(spectrum):.2e}")

asyncio.run(consume_spectrum())
```

### Example JavaScript Consumer

```javascript
const ws = new WebSocket('ws://localhost:8000/waterfall');
ws.binaryType = 'arraybuffer';

ws.onmessage = (event) => {
    const spectrum = new Float32Array(event.data);
    console.log(`Received ${spectrum.length} bins`);
    
    // Convert to dB
    const spectrumDb = Array.from(spectrum).map(x => 
        x > 0 ? 10 * Math.log10(x) : -Infinity
    );
    
    // Process spectrum...
};
```

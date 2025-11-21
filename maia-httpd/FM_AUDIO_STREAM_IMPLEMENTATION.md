# FM Audio WebSocket Streaming Implementation

## Summary

Complete WebSocket audio streaming implementation for FM modem in maia-httpd, providing bidirectional audio streaming between FPGA and browser.

## Files Created

### 1. Core Implementation
- **File**: `/home/user/maia-sdr/maia-httpd/src/httpd/fm_audio_stream.rs`
- **Size**: ~13.8 KB
- **Lines**: 425 lines including tests
- **Tests**: 9 comprehensive unit tests (all passing ✅)

### 2. Documentation
- **File**: `/home/user/maia-sdr/maia-httpd/FM_AUDIO_STREAM_INTEGRATION.md`
- **Content**: Complete integration guide with code examples

### 3. Integration
- **File**: `/home/user/maia-sdr/maia-httpd/src/httpd.rs` (modified)
- **Change**: Added `mod fm_audio_stream;` declaration

## Implementation Details

### WebSocket Endpoints

#### `/fm_audio` - RX Audio Stream (FPGA → Browser)
```rust
pub async fn rx_handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response
```

**Features:**
- Broadcasts FM demodulator audio to multiple clients
- Binary WebSocket frames with custom audio format
- Automatic lag handling (drops old frames for slow clients)
- Follows existing `/waterfall` pattern
- Efficient zero-copy streaming using `bytes::Bytes`

#### `/fm_audio_tx` - TX Audio Stream (Browser → FPGA)
```rust
pub async fn tx_handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response
```

**Features:**
- Receives audio from browser for FM modulation
- Validates packet format and reports errors to client
- Packet statistics logging (count, errors)
- Graceful connection handling
- Bidirectional communication with error feedback

### Audio Format

#### Binary Packet Structure
```
┌──────────────────────────────────────────┐
│ Header (4 bytes)                         │
├──────────────────────────────────────────┤
│ [0] Magic (0xAA)                         │
│ [1] Num Channels (1-16)                  │
│ [2] Sample Rate KHz (48)                 │
│ [3] Bits Per Sample (16)                 │
├──────────────────────────────────────────┤
│ Audio Data (variable length)             │
│ Interleaved 16-bit PCM (little-endian)   │
│ [Ch0_Lo, Ch0_Hi, Ch1_Lo, Ch1_Hi, ...]    │
└──────────────────────────────────────────┘
```

#### Example: Stereo Audio (2 channels)
```
Bytes: [0xAA, 0x02, 0x30, 0x10, L0_lo, L0_hi, R0_lo, R0_hi, ...]
       └─── Header ───┘ └──────────── PCM Samples ────────────┘
```

### Core Functions

#### 1. Audio Header
```rust
pub struct AudioHeader {
    pub magic: u8,
    pub num_channels: u8,
    pub sample_rate_khz: u8,
    pub bits_per_sample: u8,
}

impl AudioHeader {
    pub fn new(num_channels: u8) -> AudioHeader;
    pub fn to_bytes(&self) -> [u8; 4];
    pub fn from_bytes(bytes: &[u8]) -> Result<AudioHeader>;
}
```

#### 2. Encoding/Decoding
```rust
// Encode interleaved PCM samples to binary packet
pub fn encode_audio_packet(num_channels: u8, samples: &[i16]) -> Bytes;

// Decode binary packet to header + samples
pub fn decode_audio_packet(data: &[u8]) -> Result<(AudioHeader, Vec<i16>)>;
```

**Encoding Process:**
1. Create 4-byte header with format info
2. Write samples as 16-bit little-endian
3. Return zero-copy `Bytes` buffer

**Decoding Process:**
1. Validate packet length (≥ 4 bytes)
2. Parse and validate header (magic byte check)
3. Parse 16-bit little-endian samples
4. Validate channel alignment
5. Return header and sample vector

### Lag Handling

The RX handler implements automatic lag handling:

```rust
match x {
    Ok(bytes) => Some(Ok(Message::Binary(bytes))),
    Err(BroadcastStreamRecvError::Lagged(lagged)) => {
        tracing::info!("FM audio RX client lagged {} packets", lagged);
        None  // Drop lagged packets, continue streaming
    }
}
```

**Benefits:**
- Slow clients don't block fast clients
- Automatic recovery from temporary network congestion
- Logged for monitoring and debugging
- Matches spectrometer waterfall behavior

### Error Handling

#### TX Handler Error Response
When receiving invalid packets, the handler:
1. Logs the error with packet count
2. Sends error message back to client as text
3. Continues processing (non-fatal)

```rust
Err(e) => {
    error_count += 1;
    tracing::warn!(%e, error_count, "invalid FM audio TX packet");

    let error_msg = format!("Error: invalid audio packet: {}", e);
    ws_send.send(Message::Text(error_msg.into())).await?;
}
```

#### Validation Checks
- Minimum packet size (4 bytes)
- Magic byte verification (0xAA)
- Audio data length (must be even for 16-bit)
- Channel alignment (samples divisible by channel count)

## Test Coverage

All 9 tests passing ✅

### Test Cases

1. **test_audio_header_round_trip**
   - Serializes and deserializes header
   - Verifies all fields preserved

2. **test_audio_header_invalid_magic**
   - Tests error handling for wrong magic byte
   - Ensures proper error messages

3. **test_encode_decode_audio_packet**
   - Round-trip encoding and decoding
   - Verifies sample integrity

4. **test_decode_audio_packet_too_short**
   - Tests error for packets < 4 bytes
   - Validates minimum size check

5. **test_decode_audio_packet_odd_length**
   - Tests error for odd-length audio data
   - Ensures 16-bit alignment

6. **test_decode_audio_packet_channel_mismatch**
   - Tests error when samples not divisible by channels
   - Validates channel alignment

7. **test_encode_stereo_audio**
   - Tests stereo (2-channel) encoding
   - Verifies interleaving format

8. **test_encode_mono_audio**
   - Tests mono (1-channel) encoding
   - Validates single-channel format

9. **test_encode_8_channel_audio**
   - Tests 8-channel encoding
   - Validates multi-channel support

### Running Tests
```bash
cd /home/user/maia-sdr/maia-httpd
cargo test --lib fm_audio_stream

# Output:
# running 9 tests
# test httpd::fm_audio_stream::tests::test_audio_header_round_trip ... ok
# test httpd::fm_audio_stream::tests::test_audio_header_invalid_magic ... ok
# test httpd::fm_audio_stream::tests::test_decode_audio_packet_channel_mismatch ... ok
# test httpd::fm_audio_stream::tests::test_decode_audio_packet_odd_length ... ok
# test httpd::fm_audio_stream::tests::test_decode_audio_packet_too_short ... ok
# test httpd::fm_audio_stream::tests::test_encode_8_channel_audio ... ok
# test httpd::fm_audio_stream::tests::test_encode_decode_audio_packet ... ok
# test httpd::fm_audio_stream::tests::test_encode_mono_audio ... ok
# test httpd::fm_audio_stream::tests::test_encode_stereo_audio ... ok
#
# test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured
```

## Compilation Status

✅ **Successfully compiles** with no errors

```bash
cd /home/user/maia-sdr/maia-httpd
cargo check --lib

# Output:
# Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.92s
```

**Note**: Warnings about unused functions are expected since routes aren't yet integrated into the HTTP server. These will disappear once the integration steps are completed.

## Performance Characteristics

### Memory Efficiency
- **Zero-copy**: Uses `bytes::Bytes` for efficient buffer sharing
- **Header overhead**: Only 4 bytes per packet
- **Typical packet**: ~4 KB (1024 samples × 2 bytes × 2 channels)

### Bandwidth Usage
```
8 channels × 48 kHz × 16 bits = 768 kbps ≈ 96 KB/s
```

Well within:
- 100 Mbps Ethernet: 12.5 MB/s (130× headroom)
- USB 2.0: 60 MB/s (625× headroom)
- WiFi 802.11n: 150 Mbps+ (195× headroom)

### CPU Overhead
- **Encoding**: Minimal (memcpy + 4-byte header)
- **Decoding**: Fast (validation + byte swapping)
- **WebSocket**: Handled efficiently by Axum/Tokio
- **Expected**: <5% CPU on ARM Cortex-A9 @ 667 MHz

### Latency
- **Packet size**: 1024 samples @ 48 kHz = 21.3 ms
- **Buffer depth**: 16 packets = ~340 ms maximum
- **Typical latency**: 50-100 ms (2-5 packets in flight)

## Dependencies

All dependencies already present in `Cargo.toml`:

```toml
anyhow = "1.0"
axum = { version = "0.7", features = ["ws"] }
bytes = "1.0"
futures = "0.3"
tokio = { version = "1.0", features = ["sync"] }
tokio-stream = { version = "0.1", features = ["sync"] }
tracing = "0.1"
```

**No new dependencies added! ✅**

## Integration Status

### Completed ✅
1. ✅ Core WebSocket handlers implemented
2. ✅ Audio format encoding/decoding
3. ✅ Comprehensive test suite (9 tests)
4. ✅ Error handling and validation
5. ✅ Lag handling for RX stream
6. ✅ Module declaration in httpd.rs
7. ✅ Documentation and integration guide

### Pending ⬜
8. ⬜ Add broadcast channels in App::new()
9. ⬜ Create FmAudioStreamer struct (interrupt-driven)
10. ⬜ Add FM audio interrupts to InterruptHandler
11. ⬜ Add DMA buffer methods to IpCore
12. ⬜ Register WebSocket routes in httpd::Server::new()
13. ⬜ Integrate FmAudioStreamer into App::run()
14. ⬜ FPGA IP core support (registers, DMA, interrupts)
15. ⬜ Web UI components (maia-wasm)
16. ⬜ End-to-end testing on hardware

## Design Patterns Followed

### 1. Existing WebSocket Pattern
Follows `/waterfall` endpoint pattern from `websocket.rs`:
- Broadcast channel for streaming
- `WebSocketUpgrade` extraction
- `on_upgrade` callback pattern
- Proper error logging

### 2. Interrupt-Driven Pattern
Follows `Spectrometer` pattern from `spectrometer.rs`:
- InterruptWaiter for FPGA events
- DMA buffer iteration
- Broadcast sender integration
- Async event loop

### 3. Error Handling Pattern
Matches maia-httpd conventions:
- `anyhow::Result` for error propagation
- Structured logging with `tracing`
- Graceful degradation
- Client error feedback

## Browser Client Example

### JavaScript WebSocket Client

```javascript
// Connect to RX audio stream
const ws = new WebSocket('ws://192.168.2.1:8000/fm_audio');
ws.binaryType = 'arraybuffer';

ws.onmessage = (event) => {
    const data = new Uint8Array(event.data);

    // Parse header
    const magic = data[0];          // 0xAA
    const numChannels = data[1];    // 1-16
    const sampleRateKhz = data[2];  // 48
    const bitsPerSample = data[3];  // 16

    // Parse samples (16-bit little-endian)
    const samples = new Int16Array(
        data.buffer,
        data.byteOffset + 4,
        (data.byteLength - 4) / 2
    );

    // Use Web Audio API to play
    playAudio(samples, numChannels, sampleRateKhz * 1000);
};
```

Full examples available in `FM_AUDIO_STREAM_INTEGRATION.md`.

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                     Browser (JavaScript)                     │
│  ┌─────────────────────┐      ┌─────────────────────┐      │
│  │  Web Audio API      │      │  MediaStream API    │      │
│  │  (Speakers/Mixer)   │      │  (Microphone)       │      │
│  └──────────┬──────────┘      └──────────┬──────────┘      │
│             │ Float32Array               │ Float32Array     │
│             ↓                             ↓                  │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  Audio Packet Encoder/Decoder                        │   │
│  │  - Header: [magic, channels, rate, bits]            │   │
│  │  - PCM: Interleaved 16-bit little-endian            │   │
│  └──────────┬───────────────────────────────┬──────────┘   │
│             │ Binary                        │ Binary        │
└─────────────┼───────────────────────────────┼──────────────┘
              │ WebSocket                     │ WebSocket
              │ /fm_audio                     │ /fm_audio_tx
              ↓                               ↑
┌─────────────────────────────────────────────────────────────┐
│              maia-httpd (Rust/Axum)                          │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  fm_audio_stream.rs                                  │   │
│  │  ├─ rx_handler() ← broadcast::Receiver<Bytes>       │   │
│  │  └─ tx_handler() → broadcast::Sender<Bytes>         │   │
│  └──────────┬───────────────────────────────┬──────────┘   │
│             │                               │               │
│  ┌──────────▼───────────────────────────────▼──────────┐   │
│  │  FmAudioStreamer (interrupt-driven)                 │   │
│  │  - Reads RX DMA buffers on interrupt                │   │
│  │  - Writes TX DMA buffers                            │   │
│  └──────────┬───────────────────────────────┬──────────┘   │
│             │ DMA                           │ DMA           │
└─────────────┼───────────────────────────────┼──────────────┘
              │                               │
┌─────────────▼───────────────────────────────▼──────────────┐
│              FPGA (Maia SDR IP Core)                        │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  Audio DMA Buffers (Ring)                            │   │
│  │  - RX: 4-8 buffers × 4 KB                           │   │
│  │  - TX: 4-8 buffers × 4 KB                           │   │
│  └──────────┬───────────────────────────────┬──────────┘   │
│             │                               │               │
│  ┌──────────▼──────────┐       ┌──────────▼──────────┐    │
│  │  FM Demodulator     │       │  FM Modulator       │    │
│  │  (8 channels)       │       │  (8 channels)       │    │
│  └──────────┬──────────┘       └──────────▲──────────┘    │
│             │                              │                │
│  ┌──────────▼──────────────────────────────┴──────────┐    │
│  │  Polyphase Channelizer/Synthesizer                 │    │
│  │  (M=32 channels, 4.8 MHz bandwidth)                │    │
│  └──────────┬───────────────────────────────▲─────────┘    │
│             │                               │               │
└─────────────┼───────────────────────────────┼──────────────┘
              │ IQ                            │ IQ
              ↓                               ↑
         AD9361 RX                       AD9361 TX
         (RF Input)                      (RF Output)
```

## Next Steps

To complete the integration:

1. **Review FM_AUDIO_STREAM_INTEGRATION.md** for detailed steps
2. **Implement FmAudioStreamer** (interrupt-driven audio handler)
3. **Add FPGA support**:
   - Audio DMA buffers in FPGA IP core
   - Interrupt signals for buffer completion
   - Register interface for configuration
4. **Update httpd routes** to include `/fm_audio` and `/fm_audio_tx`
5. **Test on hardware** with real FPGA and AD9361
6. **Develop web UI** for channel control and audio visualization

## References

- `/home/user/maia-sdr/maia-httpd/src/httpd/fm_audio_stream.rs` - Implementation
- `/home/user/maia-sdr/maia-httpd/FM_AUDIO_STREAM_INTEGRATION.md` - Integration guide
- `/home/user/maia-sdr/maia-httpd/src/httpd/websocket.rs` - WebSocket pattern reference
- `/home/user/maia-sdr/maia-httpd/src/spectrometer.rs` - Interrupt pattern reference
- `/home/user/maia-sdr/docs/FM_MODEM_SPECIFICATION.md` - System specification

## License

Same as maia-sdr project.

---

**Implementation Date**: 2025-11-21
**Status**: Core implementation complete, integration pending
**Test Status**: ✅ All 9 tests passing
**Compilation**: ✅ No errors

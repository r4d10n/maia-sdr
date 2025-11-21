# FM Audio WebSocket Integration Guide

## Overview

The FM audio streaming module (`src/httpd/fm_audio_stream.rs`) implements WebSocket endpoints for bidirectional audio streaming between the FPGA and browser. This document describes how to integrate it into the maia-httpd application.

## Files Created

- `/home/user/maia-sdr/maia-httpd/src/httpd/fm_audio_stream.rs` - Complete WebSocket implementation

## Implementation Features

### 1. Binary Audio Format

The audio format uses 4-byte headers followed by interleaved 16-bit PCM samples:

```
Header (4 bytes):
  [0] magic (0xAA)
  [1] num_channels (1-16)
  [2] sample_rate_khz (48)
  [3] bits_per_sample (16)

Data (variable length):
  Interleaved 16-bit PCM samples (little-endian)
  Format: [Ch0_sample0_lo, Ch0_sample0_hi, Ch1_sample0_lo, Ch1_sample0_hi, ...]
```

Example for stereo (2 channels):
```
[0xAA, 0x02, 0x30, 0x10, L0_lo, L0_hi, R0_lo, R0_hi, L1_lo, L1_hi, R1_lo, R1_hi, ...]
```

### 2. WebSocket Endpoints

#### `/fm_audio` - RX Audio Stream (FPGA → Browser)

- **Purpose**: Broadcast FM demodulator audio to multiple web clients
- **Pattern**: Similar to `/waterfall` spectrometer WebSocket
- **Features**:
  - Binary WebSocket frames
  - Broadcast to multiple clients
  - Lag handling: drops old frames if client can't keep up
  - Automatic ping/pong handling

#### `/fm_audio_tx` - TX Audio Stream (Browser → FPGA)

- **Purpose**: Receive audio from browser for FM modulation
- **Pattern**: Bidirectional WebSocket
- **Features**:
  - Binary frame validation
  - Error reporting back to client
  - Packet statistics logging
  - Graceful close handling

### 3. Core Functions

```rust
// Encoding
pub fn encode_audio_packet(num_channels: u8, samples: &[i16]) -> Bytes

// Decoding
pub fn decode_audio_packet(data: &[u8]) -> Result<(AudioHeader, Vec<i16>)>

// WebSocket handlers
pub async fn rx_handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response

pub async fn tx_handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response
```

## Integration Steps

### Step 1: Add Module Declaration (COMPLETED)

The module has been added to `src/httpd.rs`:

```rust
mod fm_audio_stream;
```

### Step 2: Create Broadcast Channels

In `src/app.rs`, add broadcast channels for FM audio in `App::new()`:

```rust
// Create broadcast channels for FM audio streaming
let (fm_audio_rx_sender, _) = broadcast::channel(16);  // RX: FPGA → browser
let (fm_audio_tx_sender, _) = broadcast::channel(16);  // TX: browser → FPGA
```

### Step 3: Add FM Modem Audio Streamer

Create a new struct similar to `Spectrometer` to handle interrupt-driven audio streaming:

```rust
// In src/fm_audio.rs (new file)
pub struct FmAudioStreamer {
    state: AppState,
    rx_sender: broadcast::Sender<Bytes>,
    tx_receiver: broadcast::Receiver<Bytes>,
    interrupt_rx: InterruptWaiter,
    interrupt_tx: InterruptWaiter,
}

impl FmAudioStreamer {
    pub fn new(
        state: AppState,
        interrupt_rx: InterruptWaiter,
        interrupt_tx: InterruptWaiter,
        rx_sender: broadcast::Sender<Bytes>,
        tx_receiver: broadcast::Receiver<Bytes>,
    ) -> FmAudioStreamer {
        FmAudioStreamer {
            state,
            rx_sender,
            tx_receiver,
            interrupt_rx,
            interrupt_tx,
        }
    }

    #[tracing::instrument(name = "fm_audio", skip_all)]
    pub async fn run(mut self) -> Result<()> {
        loop {
            tokio::select! {
                // Wait for RX audio interrupt (demodulator has data)
                _ = self.interrupt_rx.wait() => {
                    self.handle_rx_audio().await?;
                }
                // Wait for TX audio data from browser
                Ok(audio_data) = self.tx_receiver.recv() => {
                    self.handle_tx_audio(audio_data).await?;
                }
            }
        }
    }

    async fn handle_rx_audio(&self) -> Result<()> {
        let mut ip_core = self.state.ip_core().lock().unwrap();

        // Read audio from DMA buffers (similar to spectrometer)
        for buffer in ip_core.get_fm_audio_buffers() {
            if self.rx_sender.receiver_count() > 0 {
                // Convert buffer to i16 samples
                let samples = unsafe {
                    std::slice::from_raw_parts(
                        buffer.as_ptr() as *const i16,
                        buffer.len() / 2,
                    )
                };

                // Get number of channels from FM modem config
                let num_channels = ip_core.fm_modem_num_channels();

                // Encode and send
                let packet = crate::httpd::fm_audio_stream::encode_audio_packet(
                    num_channels as u8,
                    samples,
                );
                let _ = self.rx_sender.send(packet);
            }
        }
        Ok(())
    }

    async fn handle_tx_audio(&self, audio_data: Bytes) -> Result<()> {
        // Decode the packet
        let (header, samples) =
            crate::httpd::fm_audio_stream::decode_audio_packet(&audio_data)?;

        // Write to TX DMA buffers
        let mut ip_core = self.state.ip_core().lock().unwrap();
        ip_core.write_fm_audio_tx(&samples, header.num_channels)?;

        Ok(())
    }
}
```

### Step 4: Update FPGA InterruptHandler

Add FM audio interrupts to `src/fpga.rs`:

```rust
// In the impl_interrupt_handler! macro invocation
impl_interrupt_handler!(spectrometer, recorder, fm_audio_rx, fm_audio_tx);
```

### Step 5: Update IpCore

Add FM audio buffer access methods to `src/fpga.rs`:

```rust
impl IpCore {
    /// Returns the new buffers that have been written by the FM audio RX.
    pub fn get_fm_audio_buffers(&mut self) -> impl Iterator<Item = &[u8]> {
        self.fm_audio_rx
            .get_new_buffers(self.fm_audio_last_buffer())
            .map(|buff| buff)
    }

    /// Writes audio samples to the FM modulator TX buffers.
    pub fn write_fm_audio_tx(&mut self, samples: &[i16], num_channels: u8) -> Result<()> {
        // Implementation depends on DMA buffer structure
        // Similar to recorder_start() but for audio
        todo!("Write samples to FM audio TX DMA buffer")
    }

    /// Returns the number of FM channels.
    pub fn fm_modem_num_channels(&self) -> u8 {
        // Read from FM modem registers
        todo!("Read FM_CONTROL register bits [7:4]")
    }

    fn fm_audio_last_buffer(&self) -> usize {
        // Read from FM audio DMA status register
        todo!("Read AUDIO_DMA_RX_STATUS register bits [7:0]")
    }
}
```

### Step 6: Add WebSocket Routes

In `src/httpd.rs`, add the routes after the waterfall route:

```rust
pub async fn new(
    http_address: SocketAddr,
    https_address: SocketAddr,
    ssl_cert: Option<impl AsRef<Path>>,
    ssl_key: Option<impl AsRef<Path>>,
    ca_cert: Option<impl AsRef<Path>>,
    state: AppState,
    waterfall_sender: broadcast::Sender<Bytes>,
    fm_audio_rx_sender: broadcast::Sender<Bytes>,     // NEW
    fm_audio_tx_sender: broadcast::Sender<Bytes>,     // NEW
) -> Result<Server> {
    let mut app = Router::new()
        // ... existing routes ...
        .with_state(state)
        // the following routes have another (or no) state
        .route(
            "/api/time",
            get(time::get_time)
                .put(time::put_time)
                .patch(time::patch_time),
        )
        .route(
            "/waterfall",
            get(websocket::handler).with_state(waterfall_sender),
        )
        // NEW: FM audio WebSocket endpoints
        .route(
            "/fm_audio",
            get(fm_audio_stream::rx_handler).with_state(fm_audio_rx_sender),
        )
        .route(
            "/fm_audio_tx",
            get(fm_audio_stream::tx_handler).with_state(fm_audio_tx_sender),
        )
        .route("/zeros", get(zeros::get_zeros));
    // ... rest of the function ...
}
```

### Step 7: Update App::new()

In `src/app.rs`, integrate the FM audio streamer:

```rust
impl App {
    pub async fn new(args: &Args) -> Result<App> {
        // ... existing initialization ...

        // Create FM audio broadcast channels
        let (fm_audio_rx_sender, _) = broadcast::channel(16);
        let (fm_audio_tx_sender, _) = broadcast::channel(16);

        // Create FM audio streamer
        let fm_audio = FmAudioStreamer::new(
            state.clone(),
            interrupt_handler.waiter_fm_audio_rx(),
            interrupt_handler.waiter_fm_audio_tx(),
            fm_audio_rx_sender.clone(),
            fm_audio_tx_sender.subscribe(),
        );

        // Update httpd creation to include new senders
        let httpd = httpd::Server::new(
            args.listen,
            args.listen_https,
            args.ssl_cert.as_ref(),
            args.ssl_key.as_ref(),
            args.ca_cert.as_ref(),
            state,
            waterfall_sender,
            fm_audio_rx_sender,  // NEW
            fm_audio_tx_sender,  // NEW
        )
        .await?;

        Ok(App {
            httpd,
            interrupt_handler,
            recorder_finish,
            spectrometer,
            fm_audio,  // NEW
        })
    }

    pub async fn run(self) -> Result<()> {
        tokio::select! {
            ret = self.httpd.run() => ret,
            ret = self.interrupt_handler.run() => ret,
            ret = self.recorder_finish.run() => ret,
            ret = self.spectrometer.run() => ret,
            ret = self.fm_audio.run() => ret,  // NEW
        }
    }
}
```

## Client-Side Usage

### JavaScript Example (Browser)

#### Receiving Audio (RX)

```javascript
// Connect to RX audio stream
const ws = new WebSocket('ws://192.168.2.1:8000/fm_audio');
ws.binaryType = 'arraybuffer';

ws.onmessage = (event) => {
    const data = new Uint8Array(event.data);

    // Parse header
    const magic = data[0];
    const numChannels = data[1];
    const sampleRateKhz = data[2];
    const bitsPerSample = data[3];

    if (magic !== 0xAA) {
        console.error('Invalid magic byte');
        return;
    }

    // Parse audio samples (16-bit little-endian)
    const samples = new Int16Array(
        data.buffer,
        data.byteOffset + 4,
        (data.byteLength - 4) / 2
    );

    // Create audio context if needed
    if (!audioContext) {
        audioContext = new AudioContext({ sampleRate: sampleRateKhz * 1000 });
    }

    // Convert to Float32Array for Web Audio API
    const floatSamples = new Float32Array(samples.length);
    for (let i = 0; i < samples.length; i++) {
        floatSamples[i] = samples[i] / 32768.0;
    }

    // De-interleave channels
    const samplesPerChannel = floatSamples.length / numChannels;
    const audioBuffer = audioContext.createBuffer(
        numChannels,
        samplesPerChannel,
        sampleRateKhz * 1000
    );

    for (let ch = 0; ch < numChannels; ch++) {
        const channelData = audioBuffer.getChannelData(ch);
        for (let i = 0; i < samplesPerChannel; i++) {
            channelData[i] = floatSamples[i * numChannels + ch];
        }
    }

    // Play the audio buffer
    const source = audioContext.createBufferSource();
    source.buffer = audioBuffer;
    source.connect(audioContext.destination);
    source.start();
};
```

#### Sending Audio (TX)

```javascript
// Connect to TX audio stream
const ws = new WebSocket('ws://192.168.2.1:8000/fm_audio_tx');
ws.binaryType = 'arraybuffer';

// Get audio from microphone
const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
const audioContext = new AudioContext({ sampleRate: 48000 });
const source = audioContext.createMediaStreamSource(stream);

// Create audio worklet to process samples
await audioContext.audioWorklet.addModule('audio-processor.js');
const processor = new AudioWorkletNode(audioContext, 'audio-processor');

processor.port.onmessage = (event) => {
    const { samples, numChannels } = event.data;

    // Create packet: header + samples
    const packet = new Uint8Array(4 + samples.length * 2);
    packet[0] = 0xAA;  // magic
    packet[1] = numChannels;
    packet[2] = 48;    // 48 kHz
    packet[3] = 16;    // 16-bit

    // Convert Float32 to Int16 and write little-endian
    const view = new DataView(packet.buffer);
    for (let i = 0; i < samples.length; i++) {
        const sample = Math.max(-1, Math.min(1, samples[i]));
        const int16 = Math.round(sample * 32767);
        view.setInt16(4 + i * 2, int16, true);  // true = little-endian
    }

    // Send to WebSocket
    if (ws.readyState === WebSocket.OPEN) {
        ws.send(packet);
    }
};

source.connect(processor);
processor.connect(audioContext.destination);
```

## Testing

The module includes comprehensive unit tests:

```bash
cd /home/user/maia-sdr/maia-httpd
cargo test fm_audio_stream
```

Tests cover:
- Header serialization/deserialization
- Audio packet encoding/decoding
- Error handling (invalid magic, odd length, channel mismatch)
- Mono, stereo, and 8-channel audio
- Little-endian sample encoding

## Performance Considerations

### Buffer Sizes

- **Channel capacity**: 16 packets (can be tuned)
- **Packet size**: ~4KB typical (1024 samples × 2 bytes × 2 channels)
- **Latency**: ~50ms with 3-4 packets in flight
- **Bandwidth**: 768 kbps for 8 channels @ 48kHz 16-bit

### Lag Handling

The RX handler automatically drops packets if a client lags:

```rust
Err(BroadcastStreamRecvError::Lagged(lagged)) => {
    tracing::info!("FM audio RX client lagged {} packets", lagged);
    None
}
```

This ensures that slow clients don't block the stream for others.

### CPU Usage

- **Encoding overhead**: Minimal (memcpy + header)
- **WebSocket**: Handled by Axum/Tokio efficiently
- **Expected CPU**: <5% on ARM Cortex-A9 @ 667 MHz

## Dependencies

The implementation uses only existing dependencies:

- `anyhow` - Error handling
- `axum` - WebSocket support
- `bytes` - Zero-copy buffer management
- `futures` - Stream utilities
- `tokio` - Async runtime
- `tokio-stream` - Stream wrappers
- `tracing` - Logging

No additional dependencies are required.

## Next Steps

1. ✅ Implement WebSocket handlers (`fm_audio_stream.rs`)
2. ⬜ Add FPGA interrupt support for FM audio DMA
3. ⬜ Implement `FmAudioStreamer` struct
4. ⬜ Add DMA buffer methods to `IpCore`
5. ⬜ Update `InterruptHandler` macro
6. ⬜ Integrate routes in `httpd.rs`
7. ⬜ Update `App` struct
8. ⬜ Test end-to-end with real FPGA
9. ⬜ Add web UI components (maia-wasm)
10. ⬜ Performance tuning and optimization

## Related Files

- `/home/user/maia-sdr/maia-httpd/src/httpd/fm_audio_stream.rs` - WebSocket implementation
- `/home/user/maia-sdr/maia-httpd/src/httpd/websocket.rs` - Reference pattern
- `/home/user/maia-sdr/maia-httpd/src/spectrometer.rs` - Interrupt-driven pattern
- `/home/user/maia-sdr/docs/FM_MODEM_SPECIFICATION.md` - System specification

## Notes

- The implementation follows the existing maia-httpd patterns closely
- Binary format is optimized for Web Audio API compatibility
- Supports up to 16 channels (limited by u8 header field)
- Little-endian format matches x86/ARM platforms
- Graceful degradation if clients disconnect

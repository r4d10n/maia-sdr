# FM Modem Web UI Implementation

This document describes the FM Modem Web UI implementation for maia-wasm, providing multi-channel FM broadcast reception using Rust/WebAssembly and the Web Audio API.

## Overview

The FM Modem implementation provides a complete Web UI for receiving and demodulating multiple FM broadcast channels simultaneously. It leverages:

- **Rust/WebAssembly** for UI logic and state management
- **Web Audio API** for real-time audio processing
- **AudioWorklet** for multi-channel FM demodulation
- **WebSocket** for streaming FM I/Q samples from the backend
- **Type-safe UI controls** following maia-wasm patterns

## Architecture

### Components

```
┌─────────────────────────────────────────────────────────────┐
│                     Main Application                         │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  FmModem (Rust)                                        │ │
│  │  - Channel controls                                    │ │
│  │  - Global settings                                     │ │
│  │  - Status display                                      │ │
│  │  - Event handlers                                      │ │
│  └────────────────┬───────────────────────────────────────┘ │
│                   │                                          │
│  ┌────────────────▼───────────────────────────────────────┐ │
│  │  FmAudioSystem (Rust)                                  │ │
│  │  - AudioContext management                             │ │
│  │  - GainNode per channel                                │ │
│  │  - AnalyserNode for VU meters                          │ │
│  │  - AudioWorklet integration                            │ │
│  │  - WebSocket client                                    │ │
│  └────────────────┬───────────────────────────────────────┘ │
└───────────────────┼──────────────────────────────────────────┘
                    │
    ┌───────────────▼────────────────┐
    │  Web Audio API                 │
    │  ┌──────────────────────────┐  │
    │  │  AudioWorklet Processor  │  │
    │  │  - FM demodulation       │  │
    │  │  - DC blocking           │  │
    │  │  - De-emphasis           │  │
    │  │  - Multi-channel mixing  │  │
    │  └──────────────────────────┘  │
    └────────────────────────────────┘
                    │
    ┌───────────────▼────────────────┐
    │  WebSocket Stream              │
    │  wss://host:port/fm_audio      │
    │  - FM I/Q samples              │
    │  - Float32Array format         │
    └────────────────────────────────┘
```

## File Structure

```
maia-wasm/
├── src/
│   ├── fm_modem.rs           # FM Modem UI components
│   ├── fm_audio.rs           # Web Audio API integration
│   └── lib.rs                # Module registration
├── assets/
│   ├── fm_modem_example.html # Example HTML page
│   └── worklets/
│       └── fm_processor.js   # AudioWorklet processor
└── FM_MODEM_README.md        # This file
```

## Implementation Details

### 1. FM Modem UI (`fm_modem.rs`)

**Features:**
- **Channel Grid**: 8-16 configurable FM channels
- **Per-Channel Controls**:
  - Frequency input (kHz precision)
  - Volume slider (0.0 to 1.0)
  - Mute checkbox
  - Status indicator
  - VU meter display
- **Global Controls**:
  - Enable/Disable RX button
  - Number of active channels (1-16)
  - Master volume control
- **Status Display**:
  - Audio system state
  - Sample rate
  - Active channel count

**Key Types:**

```rust
pub struct FmModem {
    audio_system: Rc<RefCell<FmAudioSystem>>,
    channels: Vec<FmChannel>,
    global_controls: GlobalControls,
    status_display: StatusDisplay,
    num_channels: usize,
}

pub struct FmChannel {
    frequency_input: NumberInput<f64, KHzPresentation>,
    volume_input: NumberInput<f32>,
    mute_checkbox: CheckboxInput,
    status_span: Rc<HtmlSpanElement>,
    enabled: bool,
}
```

**Usage:**

```rust
use crate::fm_modem::FmModem;

let fm_modem = FmModem::new(window, document)?;

// Set channel frequency (in Hz)
fm_modem.set_channel_frequency(0, 100.0e6)?; // 100 MHz

// Set channel volume
fm_modem.set_channel_volume(0, 0.8)?;

// Mute/unmute channel
fm_modem.set_channel_mute(0, true)?;
```

### 2. FM Audio System (`fm_audio.rs`)

**Features:**
- **AudioContext Management**: Creation, suspension, resumption
- **Audio Graph**:
  ```
  AudioWorklet → GainNode (per-channel) → AnalyserNode → MasterGain → Destination
  ```
- **AudioWorklet Integration**: Loads FM processor from `/worklets/fm_processor.js`
- **WebSocket Streaming**: Receives FM I/Q samples at `wss://host/fm_audio`
- **VU Meters**: Real-time audio level monitoring per channel

**Key Types:**

```rust
pub struct FmAudioSystem {
    audio_context: Option<AudioContext>,
    master_gain: Option<GainNode>,
    channel_gains: Vec<Option<GainNode>>,
    channel_analyzers: Vec<Option<AnalyserNode>>,
    worklet_node: Option<AudioWorkletNode>,
    websocket: Option<WebSocket>,
    enabled: Rc<Cell<bool>>,
}

pub struct VuMeter {
    channel_id: usize,
    audio_system: Rc<RefCell<FmAudioSystem>>,
    level: Rc<Cell<f32>>,
    peak: Rc<Cell<f32>>,
}
```

**Usage:**

```rust
use crate::fm_audio::FmAudioSystem;

let mut audio_system = FmAudioSystem::new(&window)?;

// Enable audio
audio_system.enable()?;

// Set channel frequency
audio_system.set_channel_frequency(0, 100.0e6)?;

// Set channel volume
audio_system.set_channel_volume(0, 0.7)?;

// Get audio level for VU meter
let level = audio_system.get_channel_level(0)?;
```

### 3. AudioWorklet Processor (`fm_processor.js`)

**FM Demodulation Pipeline:**

1. **Input**: Interleaved I/Q samples (Float32Array)
   ```
   [I0, Q0, I1, Q1, I2, Q2, ...]
   ```

2. **Phase Discriminator**:
   ```javascript
   phase = Math.atan2(Q, I);
   phaseDiff = phase - lastPhase;
   // Unwrap phase
   while (phaseDiff > Math.PI) phaseDiff -= 2 * Math.PI;
   while (phaseDiff < -Math.PI) phaseDiff += 2 * Math.PI;
   ```

3. **DC Blocking** (High-pass filter):
   ```javascript
   // y[n] = x[n] - x[n-1] + α * y[n-1]
   output = input - x1 + 0.95 * y1;
   ```

4. **De-emphasis** (Low-pass filter, 75 μs):
   ```javascript
   // y[n] = α * x[n] + (1-α) * y[n-1]
   alpha = 1.0 / (1.0 + sampleRate * 75e-6);
   output = alpha * input + (1 - alpha) * y1;
   ```

5. **Multi-channel Mixing**:
   ```javascript
   // Mix all active channels with normalization
   normFactor = 1.0 / Math.sqrt(activeChannels);
   output[ch][i] += audio * gain * normFactor;
   ```

6. **Soft Clipping**:
   ```javascript
   output = Math.tanh(sample); // Prevent harsh distortion
   ```

**Message Protocol:**

```javascript
// Set channel frequency
port.postMessage({
    type: 'setFrequency',
    channel: 0,
    frequency: 100e6
});

// Send I/Q data
port.postMessage({
    type: 'audioData',
    data: float32Array
});

// Get statistics
port.postMessage({ type: 'getStats' });
```

## Integration with Maia SDR

### Backend Requirements

The backend (maia-httpd) must provide:

1. **WebSocket Endpoint**: `/fm_audio`
   - Streams FM I/Q samples as Float32Array
   - Interleaved format: [I, Q, I, Q, ...]
   - Sample rate: Configurable (default 48 kHz)

2. **REST API Endpoints** (optional):
   - `GET /api/fm_modem` - Get FM modem state
   - `PATCH /api/fm_modem` - Update FM modem settings
   - `POST /api/fm_modem/channel` - Configure channel

### WebSocket Data Format

```javascript
// Message structure
{
    "type": "fm_iq_samples",
    "timestamp": 1234567890,
    "sampleRate": 48000,
    "numSamples": 1024,
    "data": Float32Array([I0, Q0, I1, Q1, ...])
}
```

### HTML Integration

```html
<!DOCTYPE html>
<html>
<head>
    <title>FM Modem</title>
    <link rel="stylesheet" href="fm_modem.css">
</head>
<body>
    <!-- Global Controls -->
    <div id="fm_global_controls">
        <button id="fm_enable_rx">Enable RX</button>
        <input type="number" id="fm_num_channels" min="1" max="16">
        <input type="range" id="fm_master_volume" min="0" max="1" step="0.01">
    </div>

    <!-- Status Display -->
    <div id="fm_status_display">
        <span id="fm_audio_enabled"></span>
        <span id="fm_sample_rate"></span>
        <span id="fm_active_channels"></span>
    </div>

    <!-- Channels (0-15) -->
    <div id="fm_channel_0" class="fm-channel">
        <input type="number" id="fm_channel_0_frequency">
        <input type="range" id="fm_channel_0_volume">
        <input type="checkbox" id="fm_channel_0_mute">
        <span id="fm_channel_0_status"></span>
    </div>
    <!-- ... Repeat for channels 1-15 ... -->

    <script type="module">
        import init, { maia_wasm_start } from './pkg/maia_wasm.js';

        async function run() {
            await init();
            maia_wasm_start();
        }

        run();
    </script>
</body>
</html>
```

## Performance Considerations

### Optimization Techniques

1. **Zero-Copy I/Q Transfer**:
   ```rust
   // Direct memory access to WebSocket ArrayBuffer
   let data = event.data().dyn_into::<js_sys::ArrayBuffer>()?;
   let samples = js_sys::Float32Array::new(&data);
   ```

2. **Circular Buffer** in AudioWorklet:
   - Prevents memory allocations during audio processing
   - Lock-free read/write for real-time performance

3. **Channel-specific GainNodes**:
   - Leverage Web Audio graph for efficient mixing
   - Hardware-accelerated on many platforms

4. **Analyser Caching**:
   - VU meter updates at 100ms intervals (not 60 FPS)
   - Reduces CPU usage

### Expected Performance

- **Channels**: Up to 16 simultaneous FM channels
- **Latency**: ~50-100ms (depending on audio buffer size)
- **CPU Usage**: 5-15% on modern hardware (single-threaded)
- **Memory**: ~20MB for WASM + audio buffers

## FM Broadcast Presets

Built-in presets for common FM broadcast frequencies (MHz):

```rust
const FM_BROADCAST_PRESETS: &[f64] = &[
    88.0, 89.0, 90.0, 91.0, 92.0, 93.0, 94.0, 95.0,
    96.0, 97.0, 98.0, 99.0, 100.0, 101.0, 102.0, 103.0,
    104.0, 105.0, 106.0, 107.0, 108.0,
];
```

**Usage:**
```rust
fm_modem.set_channel_preset(0, 10)?; // Set to 98 MHz
```

## Testing

### Unit Tests

```rust
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_channel_config_default() {
        let config = ChannelConfig::default();
        assert_eq!(config.frequency, 100.0e6);
        assert_eq!(config.volume, 0.7);
        assert!(!config.muted);
    }
}
```

### Integration Tests

1. **Audio System Initialization**:
   ```rust
   let audio_system = FmAudioSystem::new(&window)?;
   assert!(!audio_system.is_enabled());
   audio_system.enable()?;
   assert!(audio_system.is_enabled());
   ```

2. **Channel Configuration**:
   ```rust
   let mut fm_modem = FmModem::new(window, document)?;
   fm_modem.set_channel_frequency(0, 100.0e6)?;
   assert_eq!(fm_modem.get_channel_frequency(0), Some(100.0e6));
   ```

3. **WebSocket Streaming**:
   - Mock WebSocket server
   - Send test I/Q samples
   - Verify AudioWorklet receives data

## Future Enhancements

1. **RDS Decoding**: Extract station name, program info
2. **Stereo Decoding**: Pilot tone detection and stereo separation
3. **Spectrum Analyzer**: Per-channel FFT visualization
4. **Recording**: Save demodulated audio to WAV/OGG
5. **Auto-scan**: Automatically find active FM stations
6. **Squelch**: Mute channels below signal threshold
7. **AGC**: Automatic gain control for consistent volume

## Troubleshooting

### Audio Not Playing

1. Check AudioContext state:
   ```javascript
   console.log(audio_system.get_state());
   ```
   - If `suspended`, user interaction is required (click button)

2. Verify WebSocket connection:
   ```javascript
   // Should see in console:
   // WebSocket opened: wss://host/fm_audio
   ```

3. Check browser console for errors:
   ```
   Failed to load AudioWorklet: ...
   ```
   - Ensure `/worklets/fm_processor.js` is accessible

### Poor Audio Quality

1. **Distortion**: Reduce master volume or per-channel gains
2. **Crackling**: Increase WebSocket buffer size
3. **Hiss**: Check RF signal strength, adjust squelch

### High CPU Usage

1. Reduce number of active channels
2. Increase audio buffer size (higher latency)
3. Disable VU meters during recording

## References

- [Web Audio API Specification](https://www.w3.org/TR/webaudio/)
- [AudioWorklet Guide](https://developers.google.com/web/updates/2017/12/audio-worklet)
- [FM Broadcasting Standards](https://en.wikipedia.org/wiki/FM_broadcasting)
- [wasm-bindgen Documentation](https://rustwasm.github.io/wasm-bindgen/)

## License

This implementation follows the same license as maia-sdr (Apache 2.0).

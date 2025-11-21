# Wideband Multichannel FM Modulator/Demodulator - Technical Specification

## Executive Summary

This document specifies the design and implementation of a wideband multichannel FM modem system for Maia SDR on the ADALM Pluto platform. The system uses polyphase channelizer/synthesizer architecture to process multiple FM channels simultaneously, with audio streaming to/from a web browser.

**Key Capabilities:**
- Simultaneous reception/transmission of multiple FM channels
- Wideband processing (up to 61.44 MHz sample rate from AD9361)
- Polyphase filterbank for efficient channelization
- Real-time audio streaming to web browser via WebSocket
- Hardware-accelerated FM demod/mod using FPGA DSP blocks

---

## 1. System Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    WIDEBAND MULTICHANNEL FM SYSTEM                       │
└─────────────────────────────────────────────────────────────────────────┘

RX PATH (Demodulation):
═══════════════════════

  AD9361 RX → DDC → Polyphase Channelizer → FM Demod (×N) → Audio DMA → CPU
  (IQ)        ↓     (M-channel PFB)          (per channel)   (PCM)
              ↓                                               ↓
         (optional)                                    maia-httpd
         decimation                                          ↓
                                                       WebSocket
                                                             ↓
                                                        Web Browser
                                                      (Web Audio API)

TX PATH (Modulation):
════════════════════

  Web Browser → WebSocket → CPU → Audio DMA → FM Mod (×N) → Polyphase → AD9361
  (PCM audio)                      (PCM)       (per channel)  Synthesizer  TX
                                                              (M-channel)  (IQ)

CONTROL PATH:
════════════

  Web UI → HTTP API → maia-httpd → UIO → FPGA Registers
  (JSON)   (REST)     (Rust)             (AXI4-Lite)
```

---

## 2. Detailed Component Specifications

### 2.1 Polyphase Channelizer (RX)

**Purpose:** Efficiently split wideband input into M parallel frequency channels

**Architecture:** Polyphase Filterbank (PFB) with FFT

```
Input: 16-bit IQ @ Fs (e.g., 4.8 MHz)
       ↓
    ┌──────────────────────────────────────────┐
    │  Polyphase Prototype Filter              │
    │  - Length: M × L taps                    │
    │  - Coefficients: Lowpass with fc=Fs/2M   │
    │  - Partitioned into M polyphase branches │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  Commutator (Demux by M)                 │
    │  - Distributes samples to M branches     │
    │  - Rate reduction by factor M            │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  M Polyphase FIR Filters (parallel)      │
    │  - Each filter: L taps                   │
    │  - Process at Fs/M rate                  │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  M-point FFT                             │
    │  - Radix-2 or Radix-4 algorithm          │
    │  - Efficiently reuses existing FFT       │
    └──────────────┬───────────────────────────┘
                   ↓
Output: M channels @ Fs/M each (decimated IQ per channel)
```

**Parameters:**
- **M (Number of channels)**: 8, 16, 32, or 64 (configurable)
- **L (Polyphase filter length per branch)**: 8-32 taps
- **Total filter length**: M × L (e.g., 32 × 16 = 512 taps)
- **FFT size**: M points
- **Input sample rate**: 1.2 - 4.8 MHz (typical for FM broadcast)
- **Channel spacing**: Fs/M (e.g., 150 kHz for 4.8 MHz / 32)
- **Channel bandwidth**: ≤ Fs/M (with guard band)

**Implementation Details:**
- Use existing FIR infrastructure from `maia_hdl/fir.py` (polyphase structure)
- Leverage existing FFT from `maia_hdl/fft.py` (configurable size)
- Coefficients: Parks-McClellan designed lowpass filter
- Resource sharing: Time-multiplex FIR computations if M is large

**DSP Resource Estimate:**
- FIR filters: 4-8 DSP48E1 (shared across polyphase branches)
- FFT: ~7-10 DSP48E1 (for M=32, using existing R22SDF)
- Total: ~15-20 DSP48E1 (fits in Zynq-7010: 80 DSP blocks)

### 2.2 FM Demodulator (Per Channel)

**Purpose:** Demodulate FM signal to baseband audio

**Algorithm:** Arctangent discriminator with optional de-emphasis

```
Input: IQ samples @ Fs_channel (e.g., 150 kHz)
       ↓
    ┌──────────────────────────────────────────┐
    │  Complex Conjugate Multiply              │
    │  y[n] = x[n] × conj(x[n-1])              │
    │  (Differential phase detector)           │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  CORDIC Arctangent                       │
    │  θ[n] = atan2(Im(y[n]), Re(y[n]))        │
    │  - CORDIC algorithm (vectoring mode)     │
    │  - 16-bit input, 16-bit output           │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  Gain Scaling                            │
    │  audio[n] = K × θ[n]                     │
    │  where K = Fs/(2π × Δf)                  │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  De-emphasis Filter (optional)           │
    │  - 1st order IIR: τ = 75μs (US) or 50μs │
    │  - H(s) = 1/(1 + sτ)                     │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  Audio Decimation Filter                 │
    │  - Decimate to audio rate (48 kHz)      │
    │  - Lowpass filter (15 kHz cutoff)       │
    │  - CIC + FIR cascade                     │
    └──────────────┬───────────────────────────┘
                   ↓
Output: 16-bit PCM audio @ 48 kHz
```

**Parameters:**
- **Δf (Frequency deviation)**: ±75 kHz (wideband FM), ±5 kHz (narrowband)
- **Audio bandwidth**: 15 kHz (wideband), 3 kHz (narrowband)
- **De-emphasis time constant**: 75 μs (North America), 50 μs (Europe)
- **Output sample rate**: 48 kHz (standard audio)
- **Dynamic range**: 16-bit PCM (96 dB)

**Implementation:**
- Use CORDIC IP or custom implementation
- De-emphasis: 1st order IIR (1 DSP48E1 per channel)
- Decimation: Reuse existing FIR decimator structure
- Each FM demod: ~2-3 DSP48E1

**DSP Resource Estimate (for M=8 channels):**
- 8 channels × 3 DSP48E1 = 24 DSP48E1
- Manageable with time-multiplexing or selective enable

### 2.3 Polyphase Synthesizer (TX)

**Purpose:** Combine M frequency channels into wideband output

**Architecture:** Inverse of channelizer (IFFT + polyphase interpolation)

```
Input: M channels @ Fs/M each (IQ per channel)
       ↓
    ┌──────────────────────────────────────────┐
    │  M-point IFFT                            │
    │  - Inverse FFT (swap I/Q or negate freq) │
    │  - Radix-2 or Radix-4 algorithm          │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  M Polyphase Interpolation Filters       │
    │  - Each filter: L taps                   │
    │  - Matched to channelizer filter         │
    │  - Upsample by M                         │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  Commutator (Mux by M)                   │
    │  - Combines M branches into output       │
    │  - Rate increase by factor M             │
    └──────────────┬───────────────────────────┘
                   ↓
Output: 16-bit IQ @ Fs (wideband signal)
```

**Parameters:**
- Same as channelizer (M, L, filter coefficients)
- Must be time-aligned with channelizer for coherent operation

**Implementation:**
- Mirror of channelizer architecture
- Reuse FFT core (configure for IFFT)
- Polyphase FIR in interpolation mode

**DSP Resource Estimate:**
- Similar to channelizer: ~15-20 DSP48E1

### 2.4 FM Modulator (Per Channel)

**Purpose:** Modulate audio baseband to FM IQ signal

**Algorithm:** Phase accumulator with NCO

```
Input: 16-bit PCM audio @ 48 kHz
       ↓
    ┌──────────────────────────────────────────┐
    │  Audio Interpolation Filter              │
    │  - Upsample to Fs_channel (e.g., 150 kHz)│
    │  - Lowpass filter (15 kHz cutoff)        │
    │  - FIR interpolator                      │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  Pre-emphasis Filter (optional)          │
    │  - 1st order IIR: τ = 75μs or 50μs       │
    │  - H(s) = sτ/(1 + sτ)                    │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  Frequency Deviation Scaling             │
    │  f_inst[n] = Kf × audio[n]               │
    │  where Kf controls deviation (±75 kHz)   │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  Phase Accumulator                       │
    │  φ[n] = φ[n-1] + 2πf_inst[n]/Fs         │
    │  - 32-bit accumulator (phase)            │
    └──────────────┬───────────────────────────┘
                   ↓
    ┌──────────────────────────────────────────┐
    │  NCO (Numerically Controlled Oscillator) │
    │  I[n] = cos(φ[n])                        │
    │  Q[n] = sin(φ[n])                        │
    │  - CORDIC rotation mode or LUT           │
    └──────────────┬───────────────────────────┘
                   ↓
Output: 16-bit IQ @ Fs_channel
```

**Parameters:**
- **Kf (Frequency deviation gain)**: Configurable for ±75 kHz or ±5 kHz
- **Pre-emphasis**: Match demod de-emphasis (75 μs or 50 μs)
- **Phase accumulator width**: 32 bits (high frequency resolution)
- **NCO precision**: 16-bit I/Q output

**Implementation:**
- Interpolation: Reuse FIR interpolator structure
- NCO: CORDIC or BRAM-based LUT (like existing mixer.py)
- Each FM mod: ~3-4 DSP48E1

**DSP Resource Estimate (for M=8 channels):**
- 8 channels × 4 DSP48E1 = 32 DSP48E1

### 2.5 Audio DMA Architecture

**Purpose:** Transfer audio samples between FPGA and CPU memory

**RX Audio DMA (Demod output to CPU):**
```
┌──────────────────────────────────────────────────────────────┐
│  FM Demod Outputs (M channels × 48 kHz × 16-bit)             │
└──────────────┬───────────────────────────────────────────────┘
               ↓
┌──────────────────────────────────────────────────────────────┐
│  Audio Packer                                                 │
│  - Interleave M channels                                     │
│  - Pack to 64-bit words for DMA                              │
│  - Format: [Ch0_L, Ch0_R, Ch1_L, Ch1_R, ...]                │
└──────────────┬───────────────────────────────────────────────┘
               ↓
┌──────────────────────────────────────────────────────────────┐
│  Ring Buffer DMA (AXI3 HP1)                                  │
│  - Base address: 0x1B00_0000                                 │
│  - Buffer size: 256 KB (configurable)                        │
│  - Num buffers: 4-8 (ping-pong with lookahead)              │
│  - Interrupt on buffer completion                            │
└──────────────┬───────────────────────────────────────────────┘
               ↓
        DDR3 Memory
               ↓
        maia-httpd (reads via mmap)
               ↓
        WebSocket (binary PCM stream)
               ↓
        Web Browser (Web Audio API)
```

**TX Audio DMA (CPU to FM Mod input):**
```
Web Browser → WebSocket → maia-httpd → DMA Write → FPGA
(PCM)                     (mmap)       (AXI3 HP2)   (Audio
                                                     Unpacker)
                                                        ↓
                                                    FM Modulators
```

**Parameters:**
- **Audio format**: 16-bit PCM, 48 kHz sample rate
- **Channel configuration**: Up to 8 channels (configurable)
- **DMA buffer size**: 256 KB per buffer (4096 samples × 8 channels × 8 bytes)
- **Latency target**: <50 ms (2-3 buffers in flight)
- **Memory region**: 0x1B00_0000 - 0x1C00_0000 (16 MB)

**Implementation:**
- Reuse existing DMA infrastructure (DmaBRAMWrite, DmaStreamWrite)
- Add audio-specific packing/unpacking
- Kernel module support for audio buffers

### 2.6 Register Interface

**Purpose:** Control FM modem parameters from CPU

**Register Map (base address: 0x7C40_0100):**

```
Offset  Name                    Access  Description
────────────────────────────────────────────────────────────────
0x00    FM_CONTROL              RW      Enable/disable, reset
                                        [0] rx_enable
                                        [1] tx_enable
                                        [2] reset
                                        [7:4] num_channels

0x04    FM_STATUS               R       Status flags
                                        [0] rx_active
                                        [1] tx_active
                                        [15:8] active_channels

0x08    CHANNELIZER_CONFIG      RW      Channelizer parameters
                                        [7:0] M (num channels)
                                        [15:8] L (filter length)
                                        [16] bypass

0x0C    FM_DEMOD_CONFIG         RW      Demod parameters
                                        [15:0] deviation (Hz)
                                        [17:16] deemph_mode
                                        [18] narrowband

0x10    FM_MOD_CONFIG           RW      Mod parameters
                                        [15:0] deviation (Hz)
                                        [17:16] preemph_mode

0x14    AUDIO_DMA_RX_ADDR       RW      RX DMA base address
0x18    AUDIO_DMA_RX_SIZE       RW      RX buffer size
0x1C    AUDIO_DMA_RX_STATUS     R       RX DMA status
                                        [7:0] current_buffer
                                        [8] overflow

0x20    AUDIO_DMA_TX_ADDR       RW      TX DMA base address
0x24    AUDIO_DMA_TX_SIZE       RW      TX buffer size
0x28    AUDIO_DMA_TX_STATUS     R       TX DMA status
                                        [7:0] current_buffer
                                        [8] underflow

0x2C    CHANNEL_FREQ_0          RW      Channel 0 center freq
...     ...                     ...     ...
0x6C    CHANNEL_FREQ_15         RW      Channel 15 center freq

0x70    CHANNEL_ENABLE          RW      Channel enable bitmap
                                        [15:0] per-channel enable

0x74    INTERRUPT_STATUS        Rsticky Interrupt flags
                                        [0] rx_buffer_ready
                                        [1] tx_buffer_empty
                                        [2] overflow
                                        [3] underflow

0x78    INTERRUPT_ENABLE        RW      Interrupt enable mask
```

**Implementation:**
- Extend existing register infrastructure (`register.py`)
- CDC between AXI4-Lite clock and DSP clock domains
- Validation in hardware and software

---

## 3. Software Architecture

### 3.1 maia-httpd Extensions

**New Rust Modules:**

1. **`src/fm_modem.rs`** - Core FM modem control
   ```rust
   pub struct FmModem {
       registers: FmModemRegisters,  // Memory-mapped registers
       rx_buffers: RxAudioBuffer,    // DMA buffers for RX audio
       tx_buffers: TxAudioBuffer,    // DMA buffers for TX audio
       config: FmModemConfig,        // Current configuration
   }

   impl FmModem {
       pub async fn new() -> Result<Self>;
       pub fn set_num_channels(&mut self, n: usize) -> Result<()>;
       pub fn set_channel_frequency(&mut self, ch: usize, freq: f64) -> Result<()>;
       pub fn enable_rx(&mut self) -> Result<()>;
       pub fn enable_tx(&mut self) -> Result<()>;
       pub fn read_audio(&self, buffer: usize) -> &[i16];
       pub fn write_audio(&mut self, buffer: usize, data: &[i16]) -> Result<()>;
   }
   ```

2. **`src/httpd/fm_modem.rs`** - HTTP API handlers
   ```rust
   // GET /api/fm_modem
   pub async fn get_fm_modem(State(state): State<AppState>)
       -> Result<Json<FmModemState>, JsonError>;

   // PATCH /api/fm_modem
   pub async fn patch_fm_modem(
       State(state): State<AppState>,
       Json(patch): Json<PatchFmModem>
   ) -> Result<Json<FmModemState>, JsonError>;

   // GET /api/fm_modem/channels
   pub async fn get_channels(State(state): State<AppState>)
       -> Result<Json<Vec<ChannelInfo>>, JsonError>;

   // PATCH /api/fm_modem/channels/:id
   pub async fn patch_channel(
       State(state): State<AppState>,
       Path(id): Path<usize>,
       Json(patch): Json<PatchChannel>
   ) -> Result<Json<ChannelInfo>, JsonError>;
   ```

3. **`src/httpd/fm_audio_stream.rs`** - WebSocket audio streaming
   ```rust
   // WebSocket endpoint: /fm_audio
   pub async fn fm_audio_handler(
       State(state): State<AppState>,
       ws: WebSocketUpgrade,
   ) -> Response {
       ws.on_upgrade(move |socket| handle_fm_audio(socket, state))
   }

   async fn handle_fm_audio(
       socket: WebSocket,
       state: AppState
   ) -> Result<()> {
       // Stream PCM audio from DMA buffers
       // Format: Binary frames with channel interleaved audio
   }

   // WebSocket endpoint: /fm_audio_tx
   pub async fn fm_audio_tx_handler(
       State(state): State<AppState>,
       ws: WebSocketUpgrade,
   ) -> Response {
       // Receive PCM audio from browser for transmission
   }
   ```

**API Endpoints:**

| Method | Endpoint                  | Description                      |
|--------|---------------------------|----------------------------------|
| GET    | /api/fm_modem             | Get FM modem status              |
| PATCH  | /api/fm_modem             | Update FM modem config           |
| GET    | /api/fm_modem/channels    | List all channels                |
| GET    | /api/fm_modem/channels/:id| Get channel info                 |
| PATCH  | /api/fm_modem/channels/:id| Update channel config            |
| WS     | /fm_audio                 | RX audio stream (FPGA → browser)|
| WS     | /fm_audio_tx              | TX audio stream (browser → FPGA)|

**JSON Schemas:**

```json
// FmModemState
{
  "rx_enabled": true,
  "tx_enabled": false,
  "num_channels": 8,
  "channelizer": {
    "M": 32,
    "L": 16,
    "input_rate": 4800000
  },
  "channels": [
    {
      "id": 0,
      "enabled": true,
      "frequency": 88500000,
      "deviation": 75000,
      "deemphasis": "75us",
      "squelch": -100,
      "volume": 1.0
    }
  ]
}

// Audio stream format (WebSocket binary)
// Header: 4 bytes [magic] [num_channels] [sample_rate_khz] [bits_per_sample]
// Data: Interleaved PCM samples (little-endian)
// Example for 2 channels, 48kHz, 16-bit:
// [0xAA, 0x02, 0x30, 0x10, ch0_L, ch0_H, ch1_L, ch1_H, ...]
```

### 3.2 maia-wasm Extensions

**New Rust Modules:**

1. **`src/fm_modem.rs`** - FM modem UI state
   ```rust
   pub struct FmModemUi {
       state: Rc<RefCell<FmModemState>>,
       audio_context: Option<AudioContext>,
       ws_audio: Option<WebSocket>,
       channels: Vec<ChannelControl>,
   }

   impl FmModemUi {
       pub fn new() -> Self;
       pub fn render(&self, container: &HtmlElement);
       pub fn update_from_api(&mut self, state: FmModemState);
       pub async fn connect_audio_stream(&mut self) -> Result<()>;
       pub fn set_channel_frequency(&mut self, ch: usize, freq: f64);
   }
   ```

2. **`src/fm_audio.rs`** - Web Audio API integration
   ```rust
   pub struct FmAudioPlayer {
       context: AudioContext,
       worklet: Option<AudioWorkletNode>,
       channels: Vec<AudioChannel>,
   }

   impl FmAudioPlayer {
       pub async fn new(num_channels: usize) -> Result<Self>;
       pub fn process_audio_packet(&mut self, data: &[u8]);
       pub fn set_channel_volume(&mut self, ch: usize, volume: f32);
       pub fn set_channel_mute(&mut self, ch: usize, muted: bool);
   }
   ```

**Web Audio Architecture:**
```
WebSocket → WASM Decoder → Web Audio Context → Audio Worklet → Speakers
(binary)    (unpack PCM)   (per channel)       (mixing)
                                ↓
                          Audio Analyzer
                          (VU meters, FFT)
```

**UI Components:**
- Channel grid (8-16 channels displayed)
- Per-channel controls (frequency, volume, mute, solo)
- Waterfall display (show channelizer output)
- Audio VU meters
- Spectrum analyzer per channel
- TX audio input (microphone or file)

---

## 4. Resource Allocation

### 4.1 FPGA Resources (Zynq-7010)

**Available:**
- Logic: 28,000 LUTs, 35,200 registers
- BRAM: 60 blocks (36 Kb each) = 2.16 Mb total
- DSP: 80 DSP48E1 blocks

**Allocation for FM Modem (M=8 channels):**

| Component                  | DSP48E1 | BRAM | LUTs    |
|----------------------------|---------|------|---------|
| Polyphase Channelizer      | 12      | 8    | 2,000   |
| 8× FM Demodulator          | 24      | 4    | 3,000   |
| Polyphase Synthesizer      | 12      | 8    | 2,000   |
| 8× FM Modulator            | 32      | 4    | 4,000   |
| Audio DMA (RX/TX)          | 0       | 8    | 2,000   |
| Register Interface         | 0       | 1    | 500     |
| **Subtotal**               | **80**  | **33**| **13,500**|
| Existing Maia SDR          | 19      | 37   | 15,000  |
| **Total (with both)**      | **99**  | **70**| **28,500**|

**Analysis:**
- DSP usage exceeds Zynq-7010 capacity (99 vs 80 available)
- **Solution**: Time-multiplex FM demod/mod or make them mutually exclusive
- Alternative: Use Zynq-7020 (220 DSP blocks) for full-duplex operation
- **For Pluto (7010)**: Implement RX-only OR TX-only mode, not simultaneous

**Revised Allocation (RX-only mode on 7010):**

| Component                  | DSP48E1 | BRAM | LUTs    |
|----------------------------|---------|------|---------|
| Existing Maia SDR          | 19      | 37   | 15,000  |
| Polyphase Channelizer      | 12      | 8    | 2,000   |
| 8× FM Demodulator          | 24      | 4    | 3,000   |
| Audio DMA (RX)             | 0       | 4    | 1,000   |
| Register Interface         | 0       | 1    | 500     |
| **Total**                  | **55**  | **54**| **21,500**|
| **Margin**                 | **25**  | **6** | **6,500**|

This fits comfortably on Zynq-7010!

### 4.2 Memory Allocation

**DDR3 Layout (512 MB total):**

```
0x0000_0000 - 0x0100_0000   (16 MB)  Linux kernel + userspace
0x0100_0000 - 0x1A00_0000   (400 MB) IQ recorder (existing)
0x1A00_0000 - 0x1B00_0000   (16 MB)  Spectrometer (existing)
0x1B00_0000 - 0x1C00_0000   (16 MB)  FM Audio RX DMA (NEW)
0x1C00_0000 - 0x1D00_0000   (16 MB)  FM Audio TX DMA (NEW)
0x1D00_0000 - 0x2000_0000   (48 MB)  Reserved
```

**Audio Buffer Sizing:**
- 8 channels × 48 kHz × 2 bytes × 4 buffers × 1024 samples = 3.1 MB
- Well within 16 MB allocation

### 4.3 CPU Load Estimate

**Audio Processing (ARM Cortex-A9 @ 667 MHz):**
- Minimal: FPGA does all DSP
- maia-httpd tasks:
  1. DMA buffer management: <1% CPU
  2. WebSocket streaming: ~5% CPU per active client
  3. API requests: <1% CPU
  4. Total: <10% CPU for 1-2 clients

**Network Bandwidth:**
- 8 channels × 48 kHz × 16-bit = 768 kbps ≈ 96 KB/s
- Well within 100 Mbps Ethernet or USB 2.0 (480 Mbps)

---

## 5. Implementation Phases

### Phase 1: Core HDL Development (Weeks 1-2)
- [ ] Polyphase channelizer (Amaranth)
- [ ] FM demodulator (Amaranth)
- [ ] Audio DMA buffers (Amaranth)
- [ ] Register interface (Amaranth)
- [ ] Cocotb testbenches

### Phase 2: Firmware Integration (Week 3)
- [ ] Kernel module for audio buffers
- [ ] maia-httpd FM modem driver
- [ ] HTTP API endpoints
- [ ] WebSocket audio streaming

### Phase 3: Web UI (Week 4)
- [ ] maia-wasm FM UI components
- [ ] Web Audio API integration
- [ ] Channel controls and displays

### Phase 4: Testing & Optimization (Week 5)
- [ ] End-to-end testing on Pluto
- [ ] Performance optimization
- [ ] Documentation
- [ ] Real-world FM reception testing

### Phase 5: TX Path (Week 6) - Optional
- [ ] Polyphase synthesizer
- [ ] FM modulator
- [ ] TX audio DMA
- [ ] TX UI controls

---

## 6. Testing Strategy

### 6.1 Unit Tests

**HDL (Cocotb):**
- Polyphase filterbank: Compare with NumPy reference
- FM demod: Test with known FM waveforms
- Audio packing: Verify interleaving
- DMA: Test burst patterns

**Rust:**
- API handlers: Mock FPGA registers
- Audio stream formatting
- Channel configuration validation

### 6.2 Integration Tests

- End-to-end audio latency measurement
- Multi-client WebSocket stress testing
- Channel crosstalk measurement
- Dynamic channel enable/disable

### 6.3 Real-World Testing

- Receive commercial FM broadcast (88-108 MHz)
- Measure SNR and audio quality (SINAD)
- Test with multiple simultaneous channels
- Verify frequency accuracy

---

## 7. Performance Targets

| Metric                     | Target                  | Notes                      |
|----------------------------|-------------------------|----------------------------|
| Number of channels         | 8-16                    | Configurable               |
| Audio sample rate          | 48 kHz                  | Standard Web Audio rate    |
| Channel bandwidth          | 200 kHz (wideband FM)   | Per channelizer output     |
| FM deviation               | ±75 kHz (configurable)  | Wideband FM standard       |
| Audio bandwidth            | 15 kHz                  | Broadcast FM quality       |
| End-to-end latency         | <100 ms                 | FPGA + network + browser   |
| CPU usage                  | <10%                    | On ARM Cortex-A9           |
| Network bandwidth          | <1 Mbps per client      | For 8 channels             |
| SINAD (Signal quality)     | >40 dB                  | Good audio quality         |

---

## 8. File Structure

```
maia-sdr/
├── maia-hdl/
│   ├── maia_hdl/
│   │   ├── fm_modem.py              # Top-level FM modem
│   │   ├── polyphase_channelizer.py # PFB channelizer
│   │   ├── polyphase_synthesizer.py # PFB synthesizer
│   │   ├── fm_demodulator.py        # FM discriminator
│   │   ├── fm_modulator.py          # FM phase modulator
│   │   ├── audio_dma.py             # Audio DMA controllers
│   │   └── cordic.py                # CORDIC for atan2/rotation
│   └── test_cocotb/
│       └── fm_modem/                # Cocotb tests
│           ├── test_channelizer.py
│           ├── test_fm_demod.py
│           └── test_audio_dma.py
├── maia-httpd/
│   ├── src/
│   │   ├── fm_modem.rs              # FM modem driver
│   │   └── httpd/
│   │       ├── fm_modem.rs          # API endpoints
│   │       └── fm_audio_stream.rs   # WebSocket streaming
│   └── maia-fm-pac/                 # Generated register PAC
│       └── src/
│           └── lib.rs
├── maia-kmod/
│   └── maia-sdr-audio.c             # Audio buffer kernel module
├── maia-wasm/
│   ├── src/
│   │   ├── fm_modem.rs              # FM UI
│   │   ├── fm_audio.rs              # Web Audio integration
│   │   └── ui/
│   │       └── fm_controls.rs       # Channel controls
│   └── assets/
│       └── fm_modem.html            # UI template
└── docs/
    ├── FM_MODEM_SPECIFICATION.md    # This document
    ├── FM_MODEM_USER_GUIDE.md       # User documentation
    └── FM_MODEM_API.md              # API reference
```

---

## 9. References

**Academic Papers:**
1. Vaidyanathan, P. P. (1993). "Multirate Systems and Filter Banks"
2. Harris, F. J. (2003). "Multirate Signal Processing for Communication Systems"
3. Frerking, M. E. (1994). "Digital Signal Processing in Communication Systems"

**Standards:**
- ITU-R BS.450: "Transmission standards for FM sound broadcasting"
- IEC 60268-1: "Sound system equipment - Part 1: General"

**Existing Maia SDR Code:**
- `maia_hdl/fir.py`: Polyphase FIR filter implementation
- `maia_hdl/fft.py`: FFT implementation (R22SDF)
- `maia_hdl/dma.py`: DMA infrastructure
- `maia_hdl/mixer.py`: NCO implementation

---

## 10. Success Criteria

- [ ] Successfully receive 8 simultaneous FM channels
- [ ] Audio quality: SINAD > 40 dB
- [ ] Latency: <100 ms end-to-end
- [ ] CPU usage: <10% on Pluto
- [ ] Runs stable for >1 hour continuous operation
- [ ] Web UI responsive and intuitive
- [ ] Documented and tested codebase

---

**Document Version:** 1.0
**Date:** November 2025
**Author:** AI Technical Specification (Comprehensive Analysis)

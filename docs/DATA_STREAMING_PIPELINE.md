# Maia SDR Data Streaming Pipeline: Complete Analysis

## Executive Summary

Maia SDR implements a sophisticated data streaming pipeline that moves IQ samples from the AD9361 RF frontend through FPGA processing, DDR memory buffering, Linux userspace, and finally to a web browser via WebSocket. This document provides a comprehensive analysis of the entire data flow, including optimizations, constraints, and implementation details.

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [IQ Data Capture and Buffering](#iq-data-capture-and-buffering)
3. [FFT Data Generation](#fft-data-generation)
4. [Streaming Strategies and Flow Control](#streaming-strategies-and-flow-control)
5. [Network Transfer Optimization](#network-transfer-optimization)
6. [Memory Constraints and Workarounds](#memory-constraints-and-workarounds)
7. [Selective Band Capture (DDC)](#selective-band-capture-ddc)
8. [Implementation Guidelines](#implementation-guidelines)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         COMPLETE DATA FLOW DIAGRAM                           │
└─────────────────────────────────────────────────────────────────────────────┘

 AD9361 RFIC          FPGA (Zynq PL)              DDR3 RAM        ARM CPU (Zynq PS)
┌──────────┐      ┌─────────────────────┐      ┌──────────┐    ┌────────────────┐
│          │ IIO  │  Sampling Domain    │      │          │    │   maia-httpd   │
│ RX Path  ├──────►  (61.44 MHz max)    │      │  Ring    │    │   (Rust)       │
│ 12-bit   │      │        │            │      │  Buffers │    │                │
│ I/Q      │      │   RxIQCDC           │      │          │    │  ┌──────────┐  │
│          │      │        │            │      │  Spec:   │◄───┤  │WebSocket │  │
└──────────┘      │   ┌────▼────┐       │      │  32 KiB  │    │  │ Server   │  │
                  │   │ Sync    │       │      │  x 32    │    │  └────┬─────┘  │
                  │   │ Domain  │       │      │          │    │       │        │
                  │   └────┬────┘       │      │  Rec:    │    │  ┌────▼─────┐  │
                  │        │            │      │  400 MiB │◄───┤  │RxBuffer  │  │
                  │   ┌────▼────────┐   │      │  (max)   │    │  │(mmap)    │  │
                  │   │             │   │      │          │    │  └──────────┘  │
                  │   │  DDC        │   │      └────▲─────┘    │                │
                  │   │  (optional) │   │           │          │  HTTP Server   │
                  │   │             │   │      ┌────┴─────┐    │  (axum)        │
                  │   └──┬──────┬───┘   │      │          │    │                │
                  │      │      │       │      │   DMA    │    │  Cache Inval.  │
                  │   ┌──▼──┐ ┌─▼───┐   │      │          │    │  (kernel mod)  │
                  │   │     │ │     │   │      │  AXI3    │    │                │
                  │   │ FFT │ │ REC │   │      │  Manager │    └────────────────┘
                  │   │     │ │     │   │      │          │             │
                  │   └──┬──┘ └──┬──┘   │      └────▲─────┘             │
                  │      │       │      │           │                   │
                  │   ┌──▼───────▼──┐   │      ┌────┴─────┐        WebSocket
                  │   │ Spectrum    │   │      │          │             │
                  │   │ Integrator  ├───┼──────► DMA      │             │
                  │   │             │   │      │ Write    │             ▼
                  │   └─────────────┘   │      │          │      ┌─────────────┐
                  │                     │      └──────────┘      │   Browser   │
                  └─────────────────────┘                        │  (WASM +    │
                   clk, clk2x, clk3x                             │   WebGL2)   │
                                                                 └─────────────┘
```

### Key Clock Domains

1. **Sampling Domain**: Driven by AD9361 clock (up to 61.44 MHz)
2. **Sync Domain**: Main processing clock (typically same as sampling)
3. **clk2x**: 2x clock for FFT butterfly operations
4. **clk3x**: 3x clock for DDC and complex multiplications
5. **s_axi_lite**: AXI-Lite control interface clock

---

## IQ Data Capture and Buffering

### AD9361 Interface

The AD9361 RFIC provides 12-bit I/Q samples via the Industrial I/O (IIO) Linux subsystem:

```rust
// From iio.rs - AD9361 control via sysfs
impl Ad9361 {
    pub async fn get_sampling_frequency(&self) -> Result<u32> {
        fs::read_to_string(self.iio_device_path.join("in_voltage_sampling_frequency"))
            .await?
            .trim_end()
            .parse::<u32>()
    }
}
```

**Specifications:**
- **Sample Width**: 12-bit signed I/Q
- **Maximum Rate**: 61.44 Msps
- **Interface**: Parallel digital bus from AD9361 to FPGA
- **Configuration**: Via IIO sysfs attributes

### Clock Domain Crossing (CDC)

IQ samples cross from the sampling domain to the sync domain using the `RxIQCDC` module:

```python
# From maia_hdl/cdc.py
class RxIQCDC(Elaboratable):
    """RX IQ Clock Domain Crossing
    
    Uses double-flop synchronizers for control signals and
    asynchronous FIFOs for data path to safely cross between
    sampling and sync domains.
    """
```

**Implementation Details:**
- Uses async FIFO for data (18-bit wide for 12-bit I + 12-bit Q, packed efficiently)
- Strobe signal synchronized separately
- Handles metastability with multi-stage synchronizers
- Zero data loss when sync domain runs at same or higher rate

### DMA Architecture

Two DMA engines handle different use cases:

#### 1. Spectrometer DMA (Cyclic Ring Buffer)

```python
# From dma.py - DmaBRAMWrite
class DmaBRAMWrite(Elaboratable):
    """Cyclic DMA BRAM -> AXI3
    
    Reads FFT results from BRAM and writes to DDR in a ring buffer.
    Each complete FFT (4096 points × 8 bytes = 32 KiB) goes to a
    different buffer in the ring.
    """
```

**Configuration:**
- **Base Address**: `0x1000_0000` (configurable)
- **Buffer Size**: 32 KiB (4096 × u64)
- **Number of Buffers**: 32 (configurable via `dma_buffers_log2`)
- **Total Memory**: 1 MiB
- **Burst Length**: 16 words (128 bytes)
- **AXI Protocol**: AXI3 for PS7 compatibility

**Operation:**
```
┌────────────────────────────────────────────────────────────┐
│              Spectrometer Ring Buffer DMA                  │
├────────────────────────────────────────────────────────────┤
│                                                            │
│  Buffer 0  [32 KiB]  ───┐                                 │
│  Buffer 1  [32 KiB]      │  CPU reads while               │
│  Buffer 2  [32 KiB]      ├─ FPGA writes to                │
│     ...                  │  different buffer               │
│  Buffer 30 [32 KiB]      │                                 │
│  Buffer 31 [32 KiB]  ───┘                                 │
│                                                            │
│  last_buffer register indicates most recent complete      │
│  Interrupt fires on each buffer completion                │
└────────────────────────────────────────────────────────────┘
```

#### 2. Recorder DMA (Streaming)

```python
# From dma.py - DmaStreamWrite
class DmaStreamWrite(Elaboratable):
    """DMA stream -> AXI3
    
    Reads from AXI-Stream interface and writes sequentially to DDR.
    Used for IQ recording with configurable start/stop addresses.
    """
```

**Configuration:**
- **Start Address**: `0x0110_0000`
- **End Address**: `0x1A00_0000` (400 MiB limit)
- **Data Width**: 64-bit
- **Burst Length**: 16 words
- **Modes**: 16-bit, 12-bit, 8-bit (packed)

**Packing Modes:**

```
16-bit mode: I₀[15:0] Q₀[15:0] I₁[15:0] Q₁[15:0] → 64 bits (2 samples)
12-bit mode: I₀[11:0] Q₀[11:0] I₁[11:0] → 36 bits → packed to 3 bytes/sample
8-bit mode:  I₀[7:0] Q₀[7:0] I₁[7:0] Q₁[7:0] → 32 bits (4 samples)
```

### Async FIFO for Domain Crossing

```python
# Recorder uses AsyncFifo18_36 to cross from sampling to DMA domain
m.submodules.fifo = fifo = AsyncFifo18_36(
    w_domain=self.domain_in,    # Sampling domain
    r_domain=self.domain_dma    # AXI-Lite domain
)
```

**FIFO Specifications:**
- **Write Width**: 18 or 36 bits (uses Xilinx FIFO18E1 primitives)
- **Depth**: Typically 512 entries
- **Purpose**: Absorb bus latency variations and clock domain differences
- **Flow Control**: Backpressure via `empty`/`full` flags

---

## FFT Data Generation

### FFT Architecture

Maia SDR uses a pipelined Radix-2² Single-Delay Feedback (R2²SDF) FFT:

```python
# From fft.py
class FFT(Elaboratable):
    """FFT implementation using R2²SDF architecture
    
    Parameters:
    - FFT Size: 4096 points (2^12)
    - Input: 16-bit I/Q
    - Output: 22-bit I/Q (after bit growth)
    - Window: Blackman-Harris (for reduced spectral leakage)
    - Architecture: R2²SDF (minimal memory, high throughput)
    """
```

**Pipeline Structure:**

```
Input → Window → BF₁ → Tw₁ → BF₂ → Tw₂ → ... → BF₁₂ → Bit Reverse → Output
 16b     16b     17b    17b    18b    18b          22b       22b        22b

BF = Butterfly (radix-2 or radix-2²)
Tw = Twiddle factor multiplication
```

**Butterfly Types:**

```
┌─────────────────────────────────────────────────────┐
│              R2²SDF Butterfly Stages                │
├─────────────────────────────────────────────────────┤
│ Stage 1  (n=12): BF₂  + Delay(2048) + Tw₁          │
│ Stage 2  (n=11): BF₂² + Delay(512)  + Tw₂          │
│ Stage 3  (n=10): BF₂  + Delay(512)  + Tw₃          │
│ Stage 4  (n=9):  BF₂² + Delay(128)  + Tw₄          │
│ Stage 5  (n=8):  BF₂  + Delay(128)  + Tw₅          │
│ Stage 6  (n=7):  BF₂² + Delay(32)   + Tw₆          │
│ ...                                                 │
│ Stage 12 (n=1):  BF₂  (no delay needed)            │
└─────────────────────────────────────────────────────┘

Memory Requirements:
- Total delay elements: 2048+512+512+128+128+32+32+8+8+2+2 = 3412 samples
- Twiddle ROMs: 6 ROMs (one per BF₂² stage)
- Storage: BRAM for long delays (>512), distributed RAM for short
```

### Spectrum Integration

The `SpectrumIntegrator` accumulates power spectrum over multiple FFTs:

```python
# From spectrum_integrator.py
class SpectrumIntegrator(Elaboratable):
    """Integrates FFT power spectrum with floating-point accumulation
    
    Features:
    - Ping-pong BRAM (read previous while computing current)
    - Floating-point format: 47-bit mantissa + 3-bit exponent
    - Two modes: Average power or Peak detect
    - Configurable integration count (1-1024)
    """
```

**Floating-Point Representation:**

This custom floating-point format maximizes dynamic range within BRAM constraints:

```
Input:  22-bit I/Q from FFT
        ↓
Convert to 18-bit mantissa + exponent
        ↓
Compute |I|² + |Q|² = 37-bit result
        ↓
Accumulate with 47-bit mantissa + 3-bit exponent
        ↓
Store in BRAM: 64-bit word = [8-bit unused | 3-bit exp | 6-bit gap | 47-bit mantissa]
```

**Exponent Encoding:**

```
Exponent   Represents power-of-4 shift
   0       × 4⁰ = × 1
   1       × 4¹ = × 4
   2       × 4² = × 16
   3       × 4³ = × 64
   4       × 4⁴ = × 256
   5       × 4⁵ = × 1024
   6       × 4⁶ = × 4096
   7       × 4⁷ = × 16384
```

This allows representing values from ~10⁻⁶ to ~10¹⁵ (>140 dB dynamic range).

### Ping-Pong Buffer Operation

```
┌─────────────────────────────────────────────────────────┐
│         Spectrum Integrator Ping-Pong BRAMs            │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  Integration N          Integration N+1                │
│  ┌───────────┐          ┌───────────┐                  │
│  │  BRAM A   │◄─────────┤  BRAM B   │◄── Write         │
│  │  (write)  │          │  (read)   ├──► CPU/DMA       │
│  └───────────┘          └───────────┘                  │
│                                                         │
│  After integration completes, buffers swap roles       │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

**Timing:**
1. FFT outputs arrive at ~15-60 µs per frame (@ 15-61.44 Msps)
2. Integration accumulates over `nint` FFTs (configurable 1-1024)
3. When integration completes:
   - Ping-pong buffers swap
   - DMA reads completed integration
   - New integration starts in alternate buffer
4. Interrupt signals CPU that data is ready

### Software Processing

```rust
// From spectrometer.rs
impl Spectrometer {
    pub async fn run(self) -> Result<()> {
        loop {
            self.interrupt.wait().await;  // Wait for FPGA interrupt
            
            let mut ip_core = self.state.ip_core().lock().unwrap();
            let num_integrations = ip_core.spectrometer_number_integrations() as f32;
            
            for buffer in ip_core.get_spectrometer_buffers() {
                if self.sender.receiver_count() > 0 {
                    // Convert u64 floating-point to f32 and send via broadcast
                    let _ = self.sender.send(
                        Self::buffer_u64fp_to_f32(buffer, scale)
                    );
                }
            }
        }
    }
    
    fn buffer_u64fp_to_f32(buffer: &[u64], scale: f32) -> Bytes {
        buffer.iter().flat_map(|&x| {
            let exponent = (x >> 56) as u8;
            let mantissa = x & ((1u64 << 56) - 1);
            let value = (mantissa << (2 * exponent)) as f32 * scale;
            value.to_ne_bytes().into_iter()
        }).collect()
    }
}
```

**Conversion Process:**
1. Read u64 from FPGA (via mmap to avoid copy)
2. Extract 3-bit exponent from bits [56:58]
3. Extract 47-bit mantissa from bits [0:46]
4. Compute: `mantissa × 4^exponent × scale_factor`
5. Convert to f32 for transmission
6. Send via broadcast channel to WebSocket clients

---

## Streaming Strategies and Flow Control

### Interrupt-Driven Architecture

```
┌────────────────────────────────────────────────────────────────┐
│                  Interrupt Flow Diagram                         │
├────────────────────────────────────────────────────────────────┤
│                                                                │
│  FPGA                    Kernel              Userspace         │
│  ┌──────────┐         ┌─────────┐        ┌──────────────┐     │
│  │Spectrum  │         │  UIO    │        │InterruptWaiter│     │
│  │Integrator│─IRQ────►│ Driver  │───────►│  (epoll)     │     │
│  │  done    │         │         │ read() │              │     │
│  └──────────┘         └─────────┘        └──────┬───────┘     │
│                                                  │             │
│  ┌──────────┐                              await│             │
│  │Recorder  │                                    │             │
│  │ finished │─IRQ────────────────────────────────┤             │
│  └──────────┘                                    ▼             │
│                                          ┌──────────────┐      │
│                                          │Spectrometer  │      │
│                                          │   ::run()    │      │
│                                          └──────┬───────┘      │
│                                                 │              │
│                                          Broadcast Channel     │
│                                                 │              │
│                                    ┌────────────┴─────────┐    │
│                                    │                      │    │
│                                ┌───▼────┐           ┌────▼───┐│
│                                │Client 1│           │Client 2││
│                                │WebSocket           │WebSocket││
│                                └────────┘           └────────┘│
└────────────────────────────────────────────────────────────────┘
```

**InterruptWaiter Implementation:**

```rust
// From fpga.rs
pub struct InterruptWaiter {
    fd: RawFd,
}

impl InterruptWaiter {
    pub async fn wait(&self) {
        let mut buf = [0u8; 4];
        let fd = AsyncFd::new(self.fd)?;
        fd.async_io(Interest::READABLE, |_| {
            // This blocks until interrupt fires
            nix::unistd::read(self.fd, &mut buf)
        }).await?;
    }
}
```

### Broadcast Channel Architecture

```rust
// Multiple clients subscribe to same data stream
use tokio::sync::broadcast;

let (sender, _) = broadcast::channel::<Bytes>(64);  // 64 messages buffered

// Producer (Spectrometer)
loop {
    let data = get_spectrum_data();
    let _ = sender.send(data);  // OK if no receivers
}

// Consumers (WebSocket clients)
let mut receiver = sender.subscribe();
loop {
    match receiver.recv().await {
        Ok(data) => send_to_websocket(data),
        Err(RecvError::Lagged(n)) => {
            // Client fell behind, skipped n messages
            log::info!("Client lagged {} items", n);
        }
    }
}
```

**Flow Control Properties:**
- **Broadcast**: One producer, multiple consumers
- **Bounded Buffer**: 64 Bytes objects (configurable)
- **Backpressure Handling**: Slow clients lag, not blocked
- **Lagged Detection**: Receivers know they missed data
- **Zero-Copy**: Bytes use Arc internally, cheap to clone

### WebSocket Protocol

```
┌─────────────────────────────────────────────────────────┐
│           WebSocket Message Flow                        │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  Server (Rust/axum)          Network          Browser  │
│  ┌──────────────┐                         ┌──────────┐ │
│  │Broadcast RX  │                         │WebSocket │ │
│  │              │                         │          │ │
│  │recv() ──────►│─ Binary Message(4096×4)─►│onmessage │ │
│  │              │   bytes                 │          │ │
│  │              │                         │Float32   │ │
│  │              │                         │Array     │ │
│  └──────────────┘                         └────┬─────┘ │
│                                                │       │
│                                         ┌──────▼─────┐ │
│                                         │ Waterfall  │ │
│                                         │.put_spec() │ │
│                                         └────────────┘ │
└─────────────────────────────────────────────────────────┘
```

**Message Format:**
- **Protocol**: Binary WebSocket frames
- **Payload**: Raw Float32 array (4096 × 4 bytes = 16 KiB per frame)
- **Order**: Frequency bins from -Fs/2 to +Fs/2 (DC at center)
- **Rate**: 10-1000 Hz update rate (depends on integration time)

**WebSocket Handler:**

```rust
// From websocket.rs
async fn handle_socket(socket: WebSocket, receiver: broadcast::Receiver<Bytes>) -> Result<()> {
    let (ws_send, ws_recv) = socket.split();
    
    // Forward spectra to WebSocket
    let send = BroadcastStream::new(receiver)
        .filter_map(|x| async move {
            match x {
                Ok(bytes) => Some(Ok(Message::Binary(bytes))),
                Err(BroadcastStreamRecvError::Lagged(n)) => {
                    tracing::info!("client lagged {} items", n);
                    None  // Skip lagged messages
                }
            }
        })
        .forward(ws_send);
    
    // Ignore incoming messages (needed for ping/pong)
    let receive = ws_recv.skip_while(|r| futures::future::ready(r.is_ok()));
    
    tokio::select! {
        ret = send => ret?,
        ret = receive.next() => { /* Client disconnected */ },
    }
    Ok(())
}
```

### Client-Side Rendering (WASM)

```javascript
// From websocket.rs (Rust compiled to WASM)
let onmessage = Closure::new(move |event: MessageEvent| {
    let data = event.data().dyn_into::<js_sys::ArrayBuffer>()?;
    waterfall
        .borrow_mut()
        .put_waterfall_spectrum(&js_sys::Float32Array::new(&data));
});

ws.set_onmessage(Some(onmessage.as_ref().unchecked_ref()));
```

```rust
// From waterfall.rs
impl Waterfall {
    pub fn put_waterfall_spectrum(&mut self, spectrum_linear: &js_sys::Float32Array) {
        let line = self.current_draw_line;
        let texture_slice = &mut self.texture_map[
            line * TEXTURE_WIDTH..(line + 1) * TEXTURE_WIDTH
        ];
        
        spectrum_linear.copy_to(texture_slice);
        
        // Convert to dB (without 10× factor, handled in shader)
        for x in texture_slice.iter_mut() {
            if *x != 0.0 {
                *x = x.log10();
            }
        }
        
        self.current_draw_line = (self.current_draw_line + 1) % TEXTURE_HEIGHT;
    }
}
```

**Rendering Pipeline:**

```
Float32Array → log₁₀(·) → R16F Texture → Fragment Shader → Colormap → Display

Fragment Shader (GLSL):
  float power = texture(uSampler, vTextureCoordinates).x;
  float normalizedPower = uWaterfallScaleMult * (power + uWaterfallScaleAdd);
  color = texture(uColormapSampler, vec2(normalizedPower, 0.0));
```

---

## Network Transfer Optimization

### Zero-Copy Techniques

**1. Memory-Mapped Buffers (mmap)**

```rust
// From rxbuffer.rs
impl RxBuffer {
    pub async fn new(name: &str) -> Result<RxBuffer> {
        let fd = fs::File::open(format!("/dev/{name}")).await?.as_raw_fd();
        
        let buffer = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                buffer_size * num_buffers,
                libc::PROT_READ,          // Read-only
                libc::MAP_SHARED,         // Shared with kernel
                fd,
                0,
            )
        };
        
        Ok(RxBuffer { buffer, fd, ... })
    }
    
    pub fn buffer_as_slice(&self, num_buffer: usize) -> &[u8] {
        unsafe {
            std::slice::from_raw_parts(
                self.buffer.add(num_buffer * self.buffer_size) as *const u8,
                self.buffer_size,
            )
        }
    }
}
```

**Benefits:**
- No copy from kernel to userspace
- Direct access to DMA buffers
- Cache coherency via manual invalidation

**2. Cache Invalidation**

```c
// From maia-sdr.c (kernel module)
static int maia_sdr_rxbuffer_cacheinv(
    const struct maia_sdr_rxbuffer_drvdata *drvdata,
    unsigned num_buffer)
{
    unsigned long offset = drvdata->buffer_size * num_buffer;
    unsigned long start = drvdata->vm_start + offset;
    
    // Invalidate L1 data cache (ARMv7)
    v7_dma_inv_range(start, start + drvdata->buffer_size);
    
    // Invalidate L2 cache
    arm_cache_outer_inv_range(
        drvdata->mem_base_addr + offset,
        drvdata->mem_base_addr + offset + drvdata->buffer_size
    );
    
    return 0;
}
```

**Why Manual Cache Invalidation?**

The Zynq-7000's ARM Cortex-A9 is **not cache-coherent** with the FPGA fabric. When the DMA writes to DDR:

```
DMA Write Flow:
FPGA → AXI → DDR3 (main memory)
                   ↑
                   Cache is NOT updated!
```

Before the CPU reads DMA data, caches must be explicitly invalidated:

```rust
// From rxbuffer.rs
pub fn cache_invalidate(&self, num_buffer: usize) -> Result<()> {
    unsafe { 
        ioctl::maia_kmod_cacheinv(self.fd, num_buffer as _) 
    }?;
    Ok(())
}
```

**3. Bytes with Arc**

```rust
use bytes::Bytes;

// Bytes uses Arc internally - cheap to clone, share across threads
let data: Bytes = spectrum_data.into();

// Clone doesn't copy data, just increments reference count
sender.send(data.clone())?;
```

### HTTP/WebSocket Optimizations

**1. Connection Reuse**
```
Client connects once → WebSocket persists → Continuous stream
vs.
HTTP polling → Connect/disconnect per request (high overhead)
```

**2. Binary Protocol**
```
Binary WebSocket: 16 KiB raw float32 data
vs.
JSON over HTTP: ~50 KiB after encoding (3× larger!)
```

**3. Selective Updates**

```rust
// Only send if clients are listening
if self.sender.receiver_count() > 0 {
    let _ = self.sender.send(data);
}
```

**4. Backpressure Tolerance**

```rust
// Don't block if client is slow - let them lag
match receiver.recv().await {
    Ok(bytes) => send_to_websocket(bytes),
    Err(RecvError::Lagged(n)) => {
        // Client skips n frames, waterfall has gap
        // But server continues unimpeded
    }
}
```

---

## Memory Constraints and Workarounds

### Hardware Limitations

**Pluto SDR Memory Map:**

```
DDR3 RAM: 512 MiB total
├─ Linux Kernel & Filesystem: ~100 MiB
├─ Reserved for Recording:     400 MiB  (0x0110_0000 - 0x1A00_0000)
├─ Spectrometer Buffers:         1 MiB  (0x1000_0000 - 0x1010_0000)
└─ Other allocations:           ~11 MiB

FPGA Block RAM:
├─ FFT Delay Lines:    ~27 KiB  (3412 × 64-bit complex samples)
├─ Spectrum BRAMs:     64 KiB   (2 × 4096 × 64-bit, ping-pong)
├─ Coefficient ROMs:   ~8 KiB   (twiddle factors, FIR coefficients)
└─ Other:              ~20 KiB
```

### Recording Size Limits

```rust
// From recording.rs
const MAX_RECORDING_SIZE: usize = 400 * 1024 * 1024;  // 400 MiB

// Calculate max duration for given sample rate and mode
fn max_duration_seconds(samp_rate: f64, mode: RecorderMode) -> f64 {
    let bytes_per_sample = match mode {
        RecorderMode::MODE_16BIT => 4,   // 2 bytes I + 2 bytes Q
        RecorderMode::MODE_12BIT => 3,   // Packed 3 bytes/sample
        RecorderMode::MODE_8BIT  => 2,   // 1 byte I + 1 byte Q
    };
    
    MAX_RECORDING_SIZE as f64 / (samp_rate * bytes_per_sample as f64)
}

// Examples:
// 61.44 Msps, 16-bit: 400 MiB / (61.44e6 × 4) ≈ 1.6 seconds
// 30.72 Msps, 12-bit: 400 MiB / (30.72e6 × 3) ≈ 4.3 seconds
// 15.36 Msps,  8-bit: 400 MiB / (15.36e6 × 2) ≈ 13 seconds
```

### Workarounds and Optimizations

#### 1. Ring Buffers

For spectrometer, use small buffers in a ring:

```python
# 32 buffers × 32 KiB = 1 MiB total
# At 60 Hz update rate: 32/60 ≈ 0.5 second buffering

spectrometer = Spectrometer(
    dma_base_address=0x1000_0000,
    dma_buffers_log2=5,  # 2^5 = 32 buffers
)
```

CPU reads at leisure (within 0.5s) without blocking FPGA.

#### 2. Packed Modes

```
16-bit mode: 4 bytes/sample → 61.44 Msps × 4 = 246 MB/s
12-bit mode: 3 bytes/sample → 61.44 Msps × 3 = 184 MB/s (25% savings)
 8-bit mode: 2 bytes/sample → 61.44 Msps × 2 = 123 MB/s (50% savings)
```

12-bit packing implementation:

```python
# From packer.py
class Pack12IQto32(Elaboratable):
    """Packs two 12-bit IQ samples into 3 bytes
    
    Sample 0: I[11:0], Q[11:0]
    Sample 1: I[11:0], Q[11:0]
    
    Output:   [Q₀[3:0] I₀[11:0]] [I₁[7:0] Q₀[11:4]] [Q₁[11:0] I₁[11:8]]
              ─────byte 0──────  ─────byte 1──────  ─────byte 2──────
    """
```

#### 3. Decimation for Longer Captures

Use DDC to capture narrower bandwidth at lower sample rate:

```
Original: 61.44 Msps, 400 MiB → 1.6 seconds
With decimation by 1280:
  48 ksps, 400 MiB → 2048 seconds (34 minutes!)
```

#### 4. Streaming to External Storage

For unlimited capture, stream over network:

```rust
// Pseudo-code for streaming recorder
let recorder_stream = RecorderStream::new()?;

// Stream to HTTP client or file
while let Some(chunk) = recorder_stream.next().await {
    tcp_stream.write_all(&chunk).await?;
}
```

Current limitation: Not implemented in Maia SDR yet, but architecture supports it.

---

## Selective Band Capture (DDC)

### DDC Architecture

The Digital Down-Converter (DDC) allows capturing a narrow bandwidth at reduced sample rate:

```
┌─────────────────────────────────────────────────────────────────┐
│                   DDC Signal Flow                               │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Input                                                          │
│  61.44 Msps                                                     │
│  12-bit I/Q                                                     │
│      │                                                          │
│      ▼                                                          │
│  ┌────────┐                                                     │
│  │ Mixer  │ ◄── NCO (28-bit frequency control)                 │
│  └───┬────┘     Shifts desired signal to baseband              │
│      │                                                          │
│      ▼                                                          │
│  ┌──────────────┐                                              │
│  │  FIR Stage 1 │  Decimation: 2-128                           │
│  │   (4 DSPs)   │  Max Taps: ~2048 (depends on sample rate)    │
│  └──────┬───────┘  Lowpass filter + decimate                   │
│         │                                                       │
│         ▼                                                       │
│  ┌──────────────┐                                              │
│  │  FIR Stage 2 │  Decimation: 1-64 (optional, can bypass)     │
│  │   (2 DSPs)   │  Max Taps: ~1024                             │
│  └──────┬───────┘                                               │
│         │                                                       │
│         ▼                                                       │
│  ┌──────────────┐                                              │
│  │  FIR Stage 3 │  Decimation: 2-128                           │
│  │   (4 DSPs)   │  Max Taps: ~2048                             │
│  └──────┬───────┘                                               │
│         │                                                       │
│         ▼                                                       │
│  Output                                                         │
│  48 ksps (example with D=1280)                                 │
│  16-bit I/Q                                                     │
└─────────────────────────────────────────────────────────────────┘
```

### Mixer (Frequency Translation)

```python
# From mixer.py and ddc.py
class Mixer(Elaboratable):
    """Complex mixer with 28-bit NCO
    
    Computes: (I + jQ) × e^(-j2πft) = (I + jQ) × (cos(2πft) - j·sin(2πft))
    
    Uses 3x clock domain for complex multiplication.
    """
```

**NCO Frequency Control:**

```
frequency_word (28-bit signed) → frequency in Hz

f_Hz = (frequency_word / 2^28) × f_sample

Examples:
  Shift +10 MHz at 61.44 Msps:
    frequency_word = (10e6 / 61.44e6) × 2^28 ≈ 43,690,666
  
  Shift -5 MHz:
    frequency_word = (-5e6 / 61.44e6) × 2^28 ≈ -21,845,333
```

### FIR Filter Design (Parks-McClellan)

Maia SDR automatically designs optimal FIR filters using the Parks-McClellan algorithm:

```rust
// From ddc.rs
pub fn make_design(
    design: &maia_json::PutDDCDesign,
    input_samp_rate: f64,
) -> Result<maia_json::PutDDCConfig> {
    let decimation = design.decimation;
    let transition_bw = design.transition_bandwidth.unwrap_or(0.05);  // 5%
    let passband_ripple = design.passband_ripple.unwrap_or(0.01);      // 0.01
    let stopband_atten_db = design.stopband_attenuation_db.unwrap_or(60.0);
    
    // Automatically split decimation across 1-3 stages
    let config = stages_design(decimation, input_samp_rate, ...)?;
    
    // Quantize floating-point coefficients to 18-bit signed
    config.quantize().into_json(design.frequency)
}
```

**Design Process:**

```
1. Determine filter specs:
   - Passband: [0, 0.5(1 - Δf)/D] where Δf = transition bandwidth, D = decimation
   - Stopband: [1/D - 0.5(1 - Δf)/D, 0.5]
   - Passband ripple: δ_p (default 0.01)
   - Stopband attenuation: δ_s (default 60 dB → δ_s = 0.001)

2. Split decimation factor D into 1-3 stages:
   D = D₁ × D₂ × D₃
   Constraints:
   - D₁, D₂, D₃ ∈ [2, 128]
   - Minimize total computational cost
   
3. For each stage, design FIR using Parks-McClellan:
   - Ichige formula estimates required filter length
   - pm_remez() finds optimal equiripple filter
   - Adjust length until specs are met
   
4. Quantize to 18-bit signed integers:
   - Scale to maximize dynamic range
   - Ensure overall gain ≈ 2^(sum of bit growth)
```

**Example:**

```
Design for D=1280, f_s=61.44 MHz, 60 dB stopband:

Stage 1: D₁ = 32, N₁ = 128 taps  (Cost: 128/32 = 4 mult/input sample)
Stage 2: D₂ = 20, N₂ = 80 taps   (Cost: 80/(32×20) = 0.125 mult/input)
Stage 3: D₃ = 2,  N₃ = 8 taps    (Cost: 8/(32×20×2) = 0.00625 mult/input)

Total: 4.13 mult/input sample (very efficient!)
Output rate: 61.44 MHz / 1280 = 48 kHz
```

### Implementation Constraints

**FPGA Resource Limits:**

```python
# From ddc/constants.py
CLOCK_FREQUENCY = 125e6          # DDC clock frequency
COEFFICIENT_BITS = 18            # FIR coefficient width
MAX_DECIMATION = 128             # Per-stage maximum
MAX_OPERATIONS = 255             # Max MACC operations per input
MAX_COEFFICIENTS_4DSP = 2048     # Stages 1 and 3 (4 DSP slices)
MAX_COEFFICIENTS_2DSP = 1024     # Stage 2 (2 DSP slices)
```

**Throughput Analysis:**

```
Input rate: f_in
Clock rate: f_clk = 125 MHz
Operations per input: ops

Constraint: ops ≤ ⌊f_clk / f_in⌋

Example: f_in = 61.44 MHz
  Max ops = ⌊125 / 61.44⌋ = 2 operations/sample
  
  For decimation-by-2:
    Can use up to 2×2 = 4 coefficients per stage
  
  For decimation-by-4:
    Can use up to 2×4 = 8 coefficients per stage
```

### Using the DDC

**API Example:**

```json
// POST /api/ddc/design
{
  "frequency": 10000000,          // 10 MHz offset
  "decimation": 1280,             // Decimate by 1280
  "transition_bandwidth": 0.05,   // 5% of output Nyquist
  "passband_ripple": 0.01,        // 1% ripple
  "stopband_attenuation_db": 60   // 60 dB rejection
}

// Response: /api/ddc/config (PUT this to activate)
{
  "frequency": 10000000,
  "fir1": {
    "decimation": 32,
    "coefficients": [128 coefficients]
  },
  "fir2": {
    "decimation": 20,
    "coefficients": [80 coefficients]
  },
  "fir3": {
    "decimation": 2,
    "coefficients": [8 coefficients]
  }
}
```

**Enabling DDC for Spectrometer:**

```json
// PATCH /api/spectrometer
{
  "input": "ddc"  // Use DDC output instead of raw IQ
}
```

**Workflow:**

```
1. Design DDC filters: POST /api/ddc/design
2. Review returned config
3. Apply config: PUT /api/ddc/config
4. Enable DDC: PATCH /api/ddc/control {"enable_input": true}
5. Switch spectrometer input: PATCH /api/spectrometer {"input": "ddc"}
6. Observe narrowband waterfall at reduced rate
```

---

## Implementation Guidelines

### Adding a New Streaming Endpoint

To add a new data stream (e.g., raw IQ samples):

#### 1. Create FPGA Infrastructure

```python
# In maia_hdl/maia_sdr.py
class MaiaSDR(Elaboratable):
    def __init__(self, config):
        # Add DMA for new stream
        self.raw_iq_dma = DmaStreamWrite(
            start_address=0x2000_0000,
            end_address=0x3000_0000,  # 256 MiB buffer
            name='m_axi_raw_iq'
        )
        
    def elaborate(self, platform):
        m = Module()
        m.submodules.raw_iq_dma = self.raw_iq_dma
        
        # Connect IQ samples to DMA
        m.d.comb += [
            self.raw_iq_dma.stream_data.eq(Cat(self.re_in, self.im_in)),
            self.raw_iq_dma.stream_valid.eq(self.strobe_in),
            # start/stop controlled via AXI registers
        ]
```

#### 2. Add Kernel Module Support

```c
// In maia-kmod/maia-sdr.c
// Add device tree entry for new buffer region

// In device driver probe:
static int maia_sdr_probe_raw_iq(struct platform_device *pdev) {
    // Similar to maia_sdr_probe_rxbuffer
    // Allocate 256 MiB reserved memory region
    // Create /dev/raw_iq device
    // Implement mmap and cache invalidation
}
```

#### 3. Add Rust Userspace Driver

```rust
// In maia-httpd/src/raw_iq.rs
pub struct RawIQBuffer {
    buffer: RxBuffer,
}

impl RawIQBuffer {
    pub async fn new() -> Result<Self> {
        let buffer = RxBuffer::new("raw_iq").await?;
        Ok(RawIQBuffer { buffer })
    }
    
    pub fn get_samples(&self, count: usize) -> &[Complex<i16>] {
        let slice = self.buffer.buffer_as_slice(0);
        unsafe {
            std::slice::from_raw_parts(
                slice.as_ptr() as *const Complex<i16>,
                count,
            )
        }
    }
}
```

#### 4. Create Streaming Task

```rust
// In maia-httpd/src/raw_iq.rs
pub struct RawIQStreamer {
    buffer: Arc<RawIQBuffer>,
    sender: broadcast::Sender<Bytes>,
}

impl RawIQStreamer {
    pub async fn run(self, interrupt: InterruptWaiter) -> Result<()> {
        loop {
            interrupt.wait().await;
            
            // Invalidate cache before reading
            self.buffer.buffer.cache_invalidate(0)?;
            
            // Read samples
            let samples = self.buffer.get_samples(4096);
            
            // Convert to Bytes and broadcast
            let bytes: Bytes = samples_to_bytes(samples);
            let _ = self.sender.send(bytes);
        }
    }
}
```

#### 5. Add WebSocket Endpoint

```rust
// In maia-httpd/src/httpd.rs
pub fn router(state: AppState) -> Router {
    Router::new()
        .route("/waterfall", get(websocket::handler))
        .route("/raw_iq", get(raw_iq_websocket::handler))  // New endpoint
        .with_state(state)
}

// In maia-httpd/src/httpd/raw_iq_websocket.rs
pub async fn handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response {
    ws.on_upgrade(move |socket| handle(socket, sender.subscribe()))
}
```

#### 6. Client-Side Consumer

```javascript
// In WASM or JavaScript
const ws = new WebSocket('ws://192.168.2.1/raw_iq');
ws.binaryType = 'arraybuffer';

ws.onmessage = (event) => {
    const samples = new Int16Array(event.data);  // Interleaved I/Q
    
    // Process samples...
    for (let i = 0; i < samples.length; i += 2) {
        const I = samples[i];
        const Q = samples[i + 1];
        // ... process I, Q
    }
};
```

### Optimizing for High Data Rates

#### 1. Minimize Copies

```rust
// BAD: Multiple copies
let data = read_from_fpga();            // Copy 1: FPGA → buffer
let owned = data.to_vec();              // Copy 2: buffer → Vec
let bytes = Bytes::from(owned);         // Copy 3: Vec → Bytes
sender.send(bytes)?;

// GOOD: Zero copies
let data_ptr = get_fpga_buffer_ptr();   // Direct pointer
let bytes = unsafe {
    Bytes::from_static(std::slice::from_raw_parts(data_ptr, len))
};
sender.send(bytes)?;  // Bytes uses Arc, cheap to clone
```

#### 2. Batch Updates

```rust
// BAD: Send every sample
for sample in samples {
    sender.send(sample_to_bytes(sample))?;  // Lots of overhead
}

// GOOD: Send in chunks
const CHUNK_SIZE: usize = 4096;
for chunk in samples.chunks(CHUNK_SIZE) {
    sender.send(chunk_to_bytes(chunk))?;
}
```

#### 3. Use Efficient Serialization

```rust
// BAD: JSON encoding
let json = serde_json::to_vec(&samples)?;  // Expensive!
sender.send(Bytes::from(json))?;

// GOOD: Raw binary
let bytes = unsafe {
    std::slice::from_raw_parts(
        samples.as_ptr() as *const u8,
        samples.len() * std::mem::size_of::<Sample>(),
    )
};
sender.send(Bytes::copy_from_slice(bytes))?;
```

#### 4. Tune Channel Capacity

```rust
// Small capacity → frequent blocking/lagging
let (tx, _) = broadcast::channel::<Bytes>(4);

// Large capacity → high latency, memory usage
let (tx, _) = broadcast::channel::<Bytes>(1024);

// Sweet spot (depends on update rate and message size):
//   64 messages × 16 KiB/message = 1 MiB buffering
let (tx, _) = broadcast::channel::<Bytes>(64);
```

### Debugging Tools

#### 1. Tracing

```rust
use tracing::{info, debug, trace};

// In code
#[tracing::instrument(name = "raw_iq_stream", skip_all)]
pub async fn run(self) -> Result<()> {
    loop {
        trace!("waiting for interrupt");
        self.interrupt.wait().await;
        
        debug!("processing buffer");
        let samples = self.read_samples()?;
        
        info!(
            count = samples.len(),
            receiver_count = self.sender.receiver_count(),
            "sending samples"
        );
        
        let _ = self.sender.send(samples);
    }
}
```

#### 2. Interrupt Monitoring

```bash
# Watch interrupt counts
watch -n 1 'cat /proc/interrupts | grep uio'

# Expected output:
# 158:  12453      GIC-0  45  Level  uio0
#                 ↑↑↑↑↑
#                 Incrementing each time FPGA fires interrupt
```

#### 3. DMA Transfer Verification

```bash
# Hexdump DMA buffer
hexdump -C /dev/spectrometer_buffer | head -n 32

# Should see non-zero data if DMA is working
```

#### 4. WebSocket Traffic

```javascript
// In browser console
const ws = new WebSocket('ws://192.168.2.1/waterfall');
let messageCount = 0;
let bytesReceived = 0;

ws.onmessage = (event) => {
    messageCount++;
    bytesReceived += event.data.byteLength;
    console.log(`Messages: ${messageCount}, Bytes: ${bytesReceived}, ` +
                `Rate: ${(bytesReceived / 1024 / 1024).toFixed(2)} MiB`);
};
```

#### 5. Performance Profiling

```rust
use std::time::Instant;

let start = Instant::now();
let samples = self.read_samples()?;
let read_time = start.elapsed();

let start = Instant::now();
self.process_samples(&samples)?;
let process_time = start.elapsed();

tracing::debug!(?read_time, ?process_time, "performance");
```

---

## Summary

### Data Flow at a Glance

```
AD9361 (12-bit IQ, up to 61.44 Msps)
    ↓ [IIO driver]
FPGA Sampling Domain
    ↓ [RxIQCDC - Clock domain crossing]
FPGA Sync Domain
    ├─→ [DDC] → Decimated IQ → [Spectrometer Input]
    ├─→ [FFT] → 4096-point spectrum
    │      ↓ [Spectrum Integrator - floating point accumulation]
    │      ↓ [Ping-pong BRAMs]
    │      ↓ [DMA Write - Ring buffer, 32×32KiB]
    │      ↓
    └─→ [Recorder] → [Packer] → [Async FIFO] → [DMA Write - Streaming]
                                                      ↓
DDR3 RAM (512 MiB total, ~400 MiB usable)
    ↓ [Kernel module: maia-sdr.ko]
    ↓ [mmap - zero-copy to userspace]
maia-httpd (Rust async server)
    ├─ [Spectrometer task] → reads u64, converts to f32, sends to broadcast
    └─ [Recorder task] → waits for finish interrupt, prepares download
        ↓ [tokio broadcast channel - 64 message buffer]
WebSocket Handlers (axum)
    ↓ [Binary WebSocket messages]
Network (Ethernet, typically ~100 Mbps effective)
    ↓
Web Browser
    ├─ [WASM WebSocket client]
    ├─ [Waterfall] → log₁₀ conversion → R16F texture
    └─ [WebGL2 renderer] → Fragment shader → Colormap → Display
```

### Performance Characteristics

| Component | Latency | Throughput | Notes |
|-----------|---------|------------|-------|
| AD9361 → FPGA | < 1 µs | 61.44 Msps | Hardware limited |
| FFT | 4096 / f_s | f_s / 4096 FFTs/sec | Pipelined, 1 FFT/4096 samples |
| Spectrum Integration | N × 4096 / f_s | f_s / (N×4096) updates/sec | N = integration count |
| DMA Write | ~1 µs/burst | ~1 GB/s peak | 16-word bursts |
| Cache Invalidation | ~10 µs | - | Per buffer |
| Spectrometer Task | ~100 µs | ~10k updates/sec | Rust conversion overhead |
| WebSocket Send | ~1 ms | ~100 MB/s | Network limited |
| Browser Render | 16.7 ms (60 Hz) | 60 FPS | WebGL vsync |

### Key Takeaways

1. **Interrupt-Driven Architecture**: Minimizes CPU usage, FPGA signals when data ready
2. **Zero-Copy Paths**: mmap + cache invalidation avoids kernel-to-user copies
3. **Broadcast Channels**: Efficient one-to-many distribution with backpressure tolerance
4. **Ping-Pong Buffers**: Spectrometer computes next while CPU reads previous
5. **Flexible DDC**: Allows capturing narrow bands at low sample rates for long recordings
6. **Memory Constraints**: 400 MiB recording limit, use decimation or packing to extend duration
7. **WebGL Rendering**: Offloads visualization to GPU, keeping CPU free for processing

---

## References

### Source Files

**FPGA (maia-hdl/):**
- `maia_hdl/maia_sdr.py` - Top-level integration
- `maia_hdl/dma.py` - DMA engines
- `maia_hdl/fft.py` - FFT implementation
- `maia_hdl/spectrometer.py` - FFT + integrator
- `maia_hdl/recorder.py` - IQ recorder
- `maia_hdl/ddc.py` - Digital down-converter
- `maia_hdl/spectrum_integrator.py` - Power spectrum accumulation

**Kernel Module (maia-kmod/):**
- `maia-sdr.c` - DMA buffer management, cache control

**Server (maia-httpd/src/):**
- `rxbuffer.rs` - DMA buffer mmap interface
- `spectrometer.rs` - Spectrum data producer
- `httpd/websocket.rs` - WebSocket streaming
- `httpd/spectrometer.rs` - HTTP API
- `httpd/recording.rs` - IQ recording control
- `ddc.rs` - FIR filter design
- `iio.rs` - AD9361 control

**Client (maia-wasm/src/):**
- `waterfall.rs` - WebGL waterfall rendering
- `websocket.rs` - WebSocket client
- `render/` - WebGL2 rendering engine

### External Documentation

- [Zynq-7000 TRM](https://www.xilinx.com/support/documentation/user_guides/ug585-Zynq-7000-TRM.pdf)
- [AD9361 Datasheet](https://www.analog.com/en/products/ad9361.html)
- [Amaranth HDL Docs](https://amaranth-lang.org/docs/amaranth/latest/)
- [Tokio Docs](https://tokio.rs/)
- [WebGL2 Spec](https://www.khronos.org/registry/webgl/specs/latest/2.0/)


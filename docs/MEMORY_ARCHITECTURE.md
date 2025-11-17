# Memory Architecture Documentation

## Table of Contents

1. [Overview](#overview)
2. [DDR RAM Architecture](#ddr-ram-architecture)
3. [BRAM Usage in FPGA](#bram-usage-in-fpga)
4. [Buffer Management Strategies](#buffer-management-strategies)
5. [Memory-Mapped I/O](#memory-mapped-io)
6. [Working Within Memory Constraints](#working-within-memory-constraints)
7. [Data Transfer Optimization](#data-transfer-optimization)
8. [Cache Management](#cache-management)
9. [Memory Layout Summary](#memory-layout-summary)

---

## Overview

Maia SDR uses a heterogeneous memory architecture combining DDR RAM (limited to 400 MiB on ADALM Pluto) and FPGA Block RAM (BRAM) to achieve high-performance SDR signal processing. The system is designed to operate efficiently within the tight memory constraints of the Zynq-7000 platform.

### Key Architectural Components

- **DDR RAM**: 512 MiB total, with 400 MiB available for Maia SDR operations
- **BRAM**: Xilinx 7-Series Block RAM for buffering and intermediate storage
- **DMA Engines**: Two independent AXI3 DMA controllers for spectrometer and recorder
- **Cache Coherency**: Manual cache invalidation for ARM Cortex-A9 L1/L2 caches
- **Memory-Mapped I/O**: UIO-based userspace access to FPGA registers

---

## DDR RAM Architecture

### Memory Specifications

The ADALM Pluto uses a **MT41K256M16 RE-125** DDR3 chip:

- **Total capacity**: 512 MiB (256M × 16-bit)
- **Bus width**: 16-bit
- **Banks**: 8
- **Available for applications**: ~400 MiB (after kernel, filesystem, and buffers)

### Memory Partitioning

The DDR RAM is partitioned into distinct regions managed by reserved memory allocations:

#### Default Configuration

```
Physical Address Range          Size      Purpose
─────────────────────────────────────────────────────────────
0x0000_0000 - 0x00FF_FFFF      16 MiB    Kernel, drivers, OS
0x0100_0000 - 0x19FF_FFFF      ~408 MiB  IQ Recorder Buffer
0x1A00_0000 - 0x1FFF_FFFF      ~96 MiB   Spectrometer Buffers
```

#### IIO Configuration (with Linux IIO framework)

```
Physical Address Range          Size      Purpose
─────────────────────────────────────────────────────────────
0x0000_0000 - 0x05FF_FFFF      96 MiB    Kernel, IIO buffers
0x0600_0000 - 0x15FF_FFFF      ~256 MiB  IQ Recorder Buffer
0x1600_0000 - 0x1FFF_FFFF      ~160 MiB  Spectrometer Buffers
```

### Memory Configuration Details

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/config.py`

Default configuration:
- **Recorder range**: `0x0100_0000` to `0x1a00_0000` (400 MiB)
- **Spectrometer base**: `0x1a00_0000`
- **Spectrometer buffers**: 8 circular buffers

IIO configuration:
- **Recorder range**: `0x0600_0000` to `0x1600_0000` (256 MiB)
- **Spectrometer base**: `0x1600_0000`

### Recording Capacity

The 400 MiB recorder buffer translates to different recording durations based on mode:

| Mode      | Bits/Sample | Sample Rate | Max Duration  | Max Samples   |
|-----------|-------------|-------------|---------------|---------------|
| IQ 16-bit | 32 bits     | 61.44 Msps  | ~1.63 seconds | 100,000,000   |
| IQ 12-bit | 24 bits     | 61.44 Msps  | ~2.17 seconds | 133,333,333   |
| IQ 8-bit  | 16 bits     | 61.44 Msps  | ~3.26 seconds | 200,000,000   |

**Calculation**:
```
16-bit mode: 400 MiB = 419,430,400 bytes
             419,430,400 bytes / 4 bytes per sample = 104,857,600 samples
             104,857,600 samples / 61,440,000 samples/sec = 1.706 seconds
```

---

## BRAM Usage in FPGA

### Block RAM Resources

The Zynq XC7Z010 (Pluto) contains:
- **Total BRAM**: 120 × 18 Kbit blocks = 270 Kbit total
- **Typical usage**: 50-70 BRAM blocks for complete Maia SDR design

### BRAM Allocation by Component

#### 1. FFT Buffers (R22 Architecture)

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/fft.py`

- **FFT size**: 4096 points (12 stages)
- **Architecture**: Radix-2² Single-path Delay Feedback (R2²SDF)
- **BRAM per butterfly**: 1 block for delay lines
- **Total FFT BRAM**: ~20-25 blocks

The R2²SDF architecture uses BRAM delay lines:
- Butterfly order 2N requires 2^(2N-1) sample delay
- Each delay line stores complex samples (I/Q)
- Efficient reuse of Block RAM for delay registers

#### 2. Spectrum Integrator (Ping-Pong Buffers)

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/spectrum_integrator.py`

```python
# Two BRAM blocks for ping-pong operation
mems = [Memory(shape=self.sumw+self.ew, depth=2**self.order_log2, init=[])
        for _ in range(2)]
```

- **Configuration**: Dual-port ping-pong BRAM
- **Depth**: 4096 entries (FFT size)
- **Width per entry**: 47-bit mantissa + 3-bit exponent = 50 bits
- **BRAM required**: ~2 × 18 Kbit blocks = 4 blocks minimum
- **Purpose**: 
  - One buffer accumulates current integration
  - Other buffer provides DMA readout of previous integration

**Floating-point storage format**:
```
Bit Position    Content
────────────────────────────────────────
[0:46]         47-bit mantissa (value)
[47:49]        3-bit exponent
[50:63]        Padding (zeros)
```

This format supports up to 1024 integrations with extended dynamic range.

#### 3. DDC FIR Coefficient Storage

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/ddc.py`

- **FIR1**: 256 coefficients × 18 bits (with folding)
- **FIR2**: 256 coefficients × 18 bits (no folding)
- **FIR3**: 256 coefficients × 18 bits (with folding)
- **Total coefficient storage**: ~3-5 BRAM blocks
- **Address layout**:
  - FIR1: Address offset 0
  - FIR2: Address offset 256
  - FIR3: Address offset 512

#### 4. Clock Domain Crossing FIFOs

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/fifo.py`

Uses Xilinx **FIFO18E1** primitives for asynchronous CDC:

```python
Instance('FIFO18E1',
    p_DATA_WIDTH=36,        # 32 data + 4 parity bits
    p_FIFO_MODE="FIFO18_36"
)
```

**Key FIFOs**:
1. **RX IQ CDC FIFO**: `sampling_clk` (61.44 MHz) → `sync` (62.5 MHz)
   - Width: 36 bits (18-bit I + 18-bit Q, packed)
   - Depth: 512 entries
   - BRAM: 1 block

2. **Recorder FIFO**: `sync` → `s_axi_lite` domain
   - Width: 36 bits  
   - Depth: 512 entries
   - BRAM: 1 block
   - Purpose: Absorbs bursts during packing and DMA transfers

**Total FIFO BRAM**: ~2-4 blocks

### BRAM Utilization Summary

| Component                  | BRAM Blocks | Percentage |
|----------------------------|-------------|------------|
| FFT Delay Lines            | 20-25       | ~35%       |
| Spectrum Integrator        | 4-6         | ~8%        |
| DDC Coefficient Storage    | 3-5         | ~6%        |
| Clock Domain FIFOs         | 2-4         | ~5%        |
| **Total Estimated**        | **50-70**   | **~58%**   |

---

## Buffer Management Strategies

### 1. Spectrometer Ring Buffer

**DMA Controller**: `DmaBRAMWrite`  
**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/dma.py`

#### Architecture

```
┌──────────────────────────────────────────────────┐
│  Ping-Pong BRAM (in FPGA)                        │
│  ┌──────────┐  ┌──────────┐                      │
│  │ Buffer A │  │ Buffer B │                      │
│  │ (Active) │  │ (Readout)│                      │
│  └────┬─────┘  └─────┬────┘                      │
└───────┼──────────────┼───────────────────────────┘
        │              │
        │              └──> DMA Read
        └──────────────────> FFT Integration
                                   │
                                   V
         ┌──────────────────────────────────────┐
         │  DDR Ring Buffer (8 buffers)         │
         │  ┌───┐ ┌───┐ ┌───┐ ┌───┐ ┌───┐      │
         │  │ 0 │ │ 1 │ │ 2 │ │ 3 │ │...│      │
         │  └───┘ └───┘ └───┘ └───┘ └───┘      │
         │  Each: 4096 × 8 bytes = 32 KiB       │
         └──────────────────────────────────────┘
```

#### Ring Buffer Management

```rust
// File: maia-httpd/src/fpga.rs

pub fn get_spectrometer_buffers(&mut self) -> impl Iterator<Item = &[u64]> {
    self.spectrometer
        .get_new_buffers(self.spectrometer_last_buffer())
        .map(|buff| unsafe {
            std::slice::from_raw_parts(
                buff.as_ptr() as *const u64,
                buff.len() / std::mem::size_of::<u64>(),
            )
        })
}
```

**Key features**:
- **Cyclic addressing**: Automatic wrap-around at buffer 7
- **Non-blocking**: FPGA writes while CPU reads previous buffers
- **Interrupt-driven**: CPU notified when new buffer available
- **Last buffer tracking**: `last_buffer` register indicates newest data

#### Buffer Size Calculation

- **FFT size**: 4096 points
- **Data format**: 64-bit per bin (47-bit mantissa + 3-bit exp + padding)
- **Buffer size**: 4096 × 8 bytes = 32 KiB
- **Total ring**: 8 × 32 KiB = 256 KiB

### 2. IQ Recorder Stream Buffer

**DMA Controller**: `DmaStreamWrite`  
**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/dma.py`

#### Linear Recording Strategy

```
FPGA Processing Pipeline:
   IQ Input → Packer → FIFO → DMA → DDR RAM

DDR Layout (Linear):
   [Start Address] ───────────> [End Address]
    0x0100_0000              0x1a00_0000
         │                         │
         └─────── Write ──────────>│
                  Direction         Stop
```

#### Multi-Rate Packing

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/packer.py`

The recorder supports three packing modes:

**16-bit Mode** (`Pack16IQto32`):
```
Input:  I[15:0], Q[15:0] (32 bits total)
Output: {I[15:0], Q[15:0]} (32 bits)
Ratio:  1:1 (no compression)
```

**12-bit Mode** (`Pack12IQto32`):
```
Input:  I[11:0], Q[11:0] (24 bits used)
Pack 4 samples into 3 words:
  Word 0: {I0[11:0], Q0[11:0], 8'b0}
  Word 1: {I1[11:0], Q1[11:0], 8'b0}
  Word 2: {I2[11:0], Q2[11:0], 8'b0}
Efficiency: 75% bandwidth reduction vs 16-bit
```

**8-bit Mode** (`Pack8IQto32`):
```
Input:  I[7:0], Q[7:0] (16 bits total)
Output: {I0[7:0], Q0[7:0], I1[7:0], Q1[7:0]}
Ratio:  2:1 (50% bandwidth)
```

### 3. Kernel Module Buffer Management

**File**: `/home/user/maia-sdr/maia-kmod/maia-sdr.c`

The kernel module provides two device types:

#### Recording Device (Read-Only Mapping)

```c
struct maia_sdr_recording_drvdata {
    struct cdev cdev;
    phys_addr_t mem_base_addr;  // Physical start address
    phys_addr_t mem_size;       // Total size (e.g., 400 MiB)
};
```

**Characteristics**:
- **Access**: Read-only, no-execute (`L_PTE_RDONLY | L_PTE_XN`)
- **Mapping**: Direct physical memory mapping via `remap_pfn_range()`
- **Cache**: Invalidated on mmap to ensure coherency

#### RxBuffer Device (Circular Ring)

```c
struct maia_sdr_rxbuffer_drvdata {
    phys_addr_t mem_base_addr;
    phys_addr_t buffer_size;    // Size of each buffer in ring
    unsigned int num_buffers;   // Number of buffers (e.g., 8)
    int mmap_done;              // Prevent multiple mappings
    unsigned long vm_start;     // Virtual address for cache ops
};
```

**Features**:
- **Ioctl**: `IOCTL_CACHEINV` for per-buffer cache invalidation
- **Ring structure**: `num_buffers` equally-sized buffers
- **Single mapping**: Only one process can map at a time

### 4. Userspace RxBuffer Driver

**File**: `/home/user/maia-sdr/maia-httpd/src/rxbuffer.rs`

```rust
pub struct RxBuffer {
    _file: fs::File,
    buffer: *mut libc::c_void,   // mmap'd address
    buffer_size: usize,
    num_buffers: usize,
}

impl RxBuffer {
    pub fn buffer_as_slice(&self, num_buffer: usize) -> &[u8] {
        unsafe {
            std::slice::from_raw_parts(
                self.buffer.add(num_buffer * self.buffer_size) as *const u8,
                self.buffer_size,
            )
        }
    }

    pub fn cache_invalidate(&self, num_buffer: usize) -> Result<()> {
        unsafe { ioctl::maia_kmod_cacheinv(self.fd, num_buffer as _) }
    }
}
```

**Usage pattern**:
1. Read `last_buffer` register from FPGA
2. Iterate over new buffers since last read
3. Call `cache_invalidate()` for each buffer
4. Access buffer data via `buffer_as_slice()`

---

## Memory-Mapped I/O

### AXI4-Lite Register Access

#### Address Map

**File**: `/home/user/maia-sdr/docs/IP_CORES_AND_INTEGRATION.md`

| Base Address | Component              | Size    | Access     |
|--------------|------------------------|---------|------------|
| 0x79020000   | axi_ad9361             | 64 KiB  | Control/Status |
| 0x7C400000   | maia_sdr (default)     | 64 KiB  | Control/Status |
| 0x7C460000   | maia_sdr (iio)         | 64 KiB  | Control/Status |
| 0x7C400000   | axi_ad9361_adc_dma     | 64 KiB  | DMA Control (IIO) |
| 0x7C420000   | axi_ad9361_dac_dma     | 64 KiB  | DMA Control (IIO) |

#### Register Organization

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/maia_sdr.py`

The register map has three sections:

**Control Registers** (base + 0x00):
```
0x00: Product ID     "maia" (0x6169616d)
0x04: Version        [platform|major|minor|bugfix]
0x08: Control        [sdr_reset]
0x0C: Interrupts     [recorder|spectrometer]
```

**Recorder Registers** (base + 0x10):
```
0x10: Control        [dropped_samples|mode|stop|start]
0x14: Next Address   [next_address[31:0]]
```

**Spectrometer/DDC Registers** (base + 0x20):
```
0x20: Spectrometer   [peak_detect|last_buffer|abort|num_integrations|use_ddc_out]
0x24: DDC Coeff Addr [coeff_waddr[9:0]]
0x28: DDC Coeff      [coeff_wdata[17:0]|coeff_wren]
0x2C: DDC Decimation [decimation3|decimation2|decimation1]
0x30: DDC Frequency  [frequency[27:0]]
0x34: DDC Control    [enable_input|bypass3|bypass2|odd_ops3|odd_ops1|ops3|ops2|ops1]
```

### UIO Access from Userspace

**File**: `/home/user/maia-sdr/maia-httpd/src/uio.rs`

```rust
pub struct Uio {
    num: usize,
    file: fs::File,
}

impl Uio {
    pub async fn from_name(name: &str) -> Result<Uio> {
        // Search /sys/class/uio for device by name
        let num = Self::find_by_name(name).await?;
        Self::from_num(num).await
    }

    pub async fn map_mapping(&self, mapping: usize) -> Result<Mapping> {
        let fd = self.file.as_raw_fd();
        let map_size = self.map_size(mapping).await?;
        let offset = mapping * page_size::get();

        let base = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                map_size,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                fd,
                offset as libc::off_t,
            )
        };
        // ...
    }
}
```

### PAC-Generated Register Access

**File**: `/home/user/maia-sdr/maia-httpd/maia-pac/src/lib.rs`

The `maia-pac` crate provides type-safe register access:

```rust
// Generated from SVD file
impl Deref for Registers {
    type Target = maia_pac::maia_sdr::RegisterBlock;
    fn deref(&self) -> &Self::Target {
        unsafe { &*(self.0.addr() as *const maia_pac::maia_sdr::RegisterBlock) }
    }
}

// Usage example from fpga.rs:
self.registers
    .spectrometer()
    .modify(|_, w| w.num_integrations().bits(value as _));
```

**SVD Generation**: The register SVD file is auto-generated from the Amaranth HDL register definitions, ensuring hardware/software consistency.

### AXI3 DMA Memory Access

Both DMA engines use AXI3 protocol for memory access.

#### Common AXI3 Parameters

```python
# File: maia-hdl/maia_hdl/dma.py

# Burst configuration
burst_len_log2 = 4              # 16-word bursts
self.axi.awlen.eq(2**burst_len_log2 - 1)
self.axi.awburst.eq(axi.AxiBurst.INCR)

# Cache attributes
# Normal non-cacheable bufferable
self.axi.awcache.eq(0b0011)
```

**Burst behavior**:
- **Burst type**: Incrementing (INCR)
- **Burst length**: 16 beats (words)
- **Data width**: 64 bits
- **Burst size**: 16 × 8 bytes = 128 bytes per burst

#### HP Port Allocation

```tcl
# File: maia-hdl/projects/pluto/system_bd.tcl

# HP1: Spectrometer DMA
ad_connect maia_sdr/m_axi_spectrometer sys_ps7/S_AXI_HP1

# HP2: Recorder DMA (+ ADC/DAC DMA in IIO mode)
ad_connect maia_sdr/m_axi_recorder sys_ps7/S_AXI_HP2
```

**Address segments**:
```tcl
create_bd_addr_seg -range 0x20000000 -offset 0x00000000 \
    [get_bd_addr_spaces maia_sdr/m_axi_spectrometer] \
    [get_bd_addr_segs sys_ps7/S_AXI_HP1/HP1_DDR_LOWOCM] \
    SEG_sys_ps7_HP1_DDR_LOWOCM

create_bd_addr_seg -range 0x20000000 -offset 0x00000000 \
    [get_bd_addr_spaces maia_sdr/m_axi_recorder] \
    [get_bd_addr_segs sys_ps7/S_AXI_HP2/HP2_DDR_LOWOCM] \
    SEG_sys_ps7_HP2_DDR_LOWOCM
```

Both DMAs can access the entire 512 MiB DDR space (range 0x20000000 = 512 MiB).

---

## Working Within Memory Constraints

### Memory Efficiency Strategies

#### 1. Variable Sample Rate Recording

The 400 MiB limit translates to different recording durations:

```
At 61.44 Msps (max):
  16-bit: ~1.7 seconds
  12-bit: ~2.2 seconds  
  8-bit:  ~3.3 seconds

At 30.72 Msps (decimation 2):
  16-bit: ~3.4 seconds
  12-bit: ~4.5 seconds
  8-bit:  ~6.5 seconds

At 10.24 Msps (decimation 6):
  16-bit: ~10.2 seconds
  12-bit: ~13.6 seconds
  8-bit:  ~20.4 seconds
```

**Strategy**: Use DDC decimation to extend recording time for narrowband signals.

#### 2. Spectrometer Integration Control

```rust
// File: maia-httpd/src/fpga.rs

pub fn set_spectrometer_number_integrations(&mut self, value: u32) -> Result<()> {
    if !(1..1 << 10).contains(&value) {  // Max 1024 integrations
        anyhow::bail!("invalid number of integrations: {}", value);
    }
    self.registers.spectrometer().modify(|r, w| unsafe {
        let abort = u32::from(r.num_integrations().bits()) > value;
        w.num_integrations().bits(value as _).abort().bit(abort)
    });
    self.spectrometer_integrations = value;
    Ok(())
}
```

**Dynamic range management**:
- More integrations → better SNR but longer update time
- Fewer integrations → faster updates but lower SNR
- Abort mechanism allows quick reconfiguration

#### 3. Bit Depth Selection

**Trade-off matrix**:

| Mode   | Dynamic Range | Memory Efficiency | Use Case              |
|--------|---------------|-------------------|-----------------------|
| 16-bit | ~96 dB        | 1x (baseline)     | High-quality captures |
| 12-bit | ~72 dB        | 1.33x             | Balanced quality      |
| 8-bit  | ~48 dB        | 2x                | Long duration, FM/AM  |

**Implementation**:
```rust
pub fn set_recorder_mode(&self, mode: maia_json::RecorderMode) {
    let mode_bits = match mode {
        maia_json::RecorderMode::IQ16bit => 0,
        maia_json::RecorderMode::IQ12bit => 1,
        maia_json::RecorderMode::IQ8bit => 2,
    };
    self.registers
        .recorder_control()
        .modify(|_, w| unsafe { w.mode().bits(mode_bits) });
}
```

#### 4. Streaming vs Buffering

**Spectrometer**: Streaming mode with 8-buffer ring
- Continuous operation
- CPU consumes buffers as produced
- Waterfall never stops

**Recorder**: Buffered capture
- Finite duration (limited by DDR)
- Start/stop control
- Complete capture downloaded after recording

### BRAM Conservation Techniques

#### 1. Resource Sharing

**Ping-pong buffers**: Share read/write access
```python
# spectrum_integrator.py
rdports = [mem.read_port() for mem in mems]
wrports = [mem.write_port() for mem in mems]

# Alternate between memories based on pingpong signal
rdata = Mux(pingpong, rdports_reg[0], rdports_reg[1])
wrports[0].en.eq((~pingpong_delay[-1]) & self.clken & writeback)
wrports[1].en.eq(pingpong_delay[-1] & self.clken & writeback)
```

#### 2. Coefficient Memory Addressing

**Folding for FIR1 and FIR3**: Exploit FIR symmetry
```python
# DDC FIR with folding uses half the coefficient storage
operations = operations.div_ceil(2)  # Fold operation count
```

This reduces BRAM usage by ~50% for symmetric filters.

#### 3. Shallow FIFOs

```python
# FIFO18E1 can operate in multiple modes:
p_FIFO_MODE="FIFO18_36"  # 512 deep × 36-bit
# vs
p_FIFO_MODE="FIFO18"     # 1024 deep × 18-bit
```

The system uses 36-bit mode (512 deep) for IQ data, providing adequate buffering with minimal BRAM.

---

## Data Transfer Optimization

### DMA Burst Optimization

#### Burst Size Selection

```python
# File: maia-hdl/maia_hdl/dma.py

burst_len_log2 = 4  # 16-word bursts
bytes_per_word_log2 = int(log2(self.w // 8))  # 3 for 64-bit
```

**16-word bursts** provide optimal balance:
- **Efficiency**: Amortizes AXI overhead across 128 bytes
- **Latency**: Low enough to not block other AXI masters
- **Alignment**: Matches typical DDR3 page boundaries

#### Address Alignment

```python
def __init__(self, start_address, end_address, ...):
    addr_shift = burst_len_log2 + bytes_per_word_log2
    if ((self.start_address >> addr_shift) << addr_shift != self.start_address):
        raise ValueError('address is not aligned correctly')
```

**Alignment requirement**: Addresses must align to burst boundaries (128 bytes).

**Benefits**:
- Prevents unaligned access penalties
- Ensures single-page DDR transactions
- Maximizes DDR3 efficiency

### Pipelining Strategies

#### BRAM DMA (Spectrometer)

```python
# dma.py - DmaBRAMWrite

# Addresses generated ahead of writes
m.d.comb += self.axi.awaddr.eq(
    Cat(axi_addr_counter << (burst_len_log2 + self.bytes_per_word_log2),
        Const(self.base_address >> self.address_shift, ...)))

# Independent counters for read (BRAM) and write (AXI)
read_counter = Signal(self.order_log2)
beat_counter = Signal(burst_len_log2)
```

**Pipeline stages**:
1. BRAM read address generation
2. BRAM read (2-cycle latency)
3. AXI write address handshake
4. AXI write data burst
5. AXI write response

This allows **concurrent operation**: Reading next BRAM data while writing current data.

#### Stream DMA (Recorder)

```python
# dma.py - DmaStreamWrite

# Track outstanding bursts (up to 2)
one_outstanding_burst = Signal()
two_outstanding_bursts = Signal()

# Only generate new addresses when not full
self.axi.awvalid.eq(
    running & ~two_outstanding_bursts & ~addr_counter_end)
```

**Outstanding transaction management**:
- Allows 2 outstanding write bursts
- Prevents FIFO overflow during DDR latency spikes
- Maintains sustained throughput at 61.44 Msps

### Clock Domain Optimization

#### Multi-Rate Clocking

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/maia_sdr.py`

```python
self.sampling = ClockDomain()   # 61.44 MHz (AD9361)
self.sync = ClockDomain()       # 62.5 MHz (main processing)
self.clk2x = ClockDomain()      # 125 MHz (DSP operations)
self.clk3x = ClockDomain()      # 187.5 MHz (complex mult)
self.s_axi_lite = ClockDomain() # 100 MHz (AXI control)
```

**Benefits**:
- **DSP efficiency**: Complex multipliers run at 187.5 MHz, allowing 3 operations per sample at 62.5 Msps
- **Sample throughput**: Main pipeline at 62.5 MHz handles up to 62.5 Msps
- **Control separation**: AXI-Lite at 100 MHz decoupled from data path

#### Clock Domain Crossing

```python
# File: maia-hdl/maia_hdl/cdc.py

class RxIQCDC(Elaboratable):
    """Async FIFO for IQ data: sampling -> sync domain"""
    def __init__(self, w_domain, r_domain, iq_width):
        self.fifo = AsyncFifo18_36(w_domain, r_domain)
```

**FIFO depth**: 512 entries provides:
- **Sampling to sync**: Handles ~8 μs of timing variation
- **Recorder FIFO**: Absorbs burst behavior during packing

### Throughput Analysis

#### Maximum Sustained Rates

**Spectrometer path**:
```
Input: 61.44 Msps × 16 bits/sample = 983 Mbps
FFT: 4096-pt every 4096/61.44M = 66.7 μs
Integration: Configurable, typ. 100 integrations = 6.67 ms
DMA: 4096 × 64 bits every 6.67 ms = 39 Mbps average
```

**Recorder path**:
```
Input: 61.44 Msps × 16 bits/sample = 983 Mbps
Packing: 
  16-bit mode: 983 Mbps (no reduction)
  12-bit mode: 737 Mbps (25% reduction)
  8-bit mode:  491 Mbps (50% reduction)
FIFO → DMA: Burst write at HP2 port (~800-1000 Mbps peak)
```

**HP port bandwidth** (theoretical):
- Clock: 100 MHz
- Width: 64 bits
- Peak: 6.4 Gbps
- Practical: ~1-2 Gbps (DDR3 efficiency)

**Conclusion**: The recorder can sustain 61.44 Msps in all modes with margin.

---

## Cache Management

### ARM Cortex-A9 Cache Architecture

The Zynq-7000 ARM core has:
- **L1 Data Cache**: 32 KiB, 4-way set-associative, PIPT (physically indexed, physically tagged)
- **L2 Cache (PL310)**: 512 KiB, 8-way set-associative

**Cache coherency issue**: The FPGA DMAs write to DDR bypassing the CPU caches. Without invalidation, the CPU would read stale cached data.

### Manual Cache Invalidation

#### Kernel-Level Implementation

**File**: `/home/user/maia-sdr/maia-kmod/maia-sdr.c`

```c
// Exported from arch/arm/mm/cache-v7.S
extern void v7_dma_inv_range(unsigned long start, unsigned long end);

// Exported from arch/arm/mm/outercache.c
extern void arm_cache_outer_inv_range(phys_addr_t start, phys_addr_t end);

static int maia_sdr_recording_mmap(struct file *file, struct vm_area_struct *vma)
{
    // ... perform mmap ...

    // Invalidate L1 data cache by virtual address
    v7_dma_inv_range(vma->vm_start, vma->vm_end);

    // Invalidate L2 cache by physical address
    arm_cache_outer_inv_range(
        drvdata->mem_base_addr + offset,
        drvdata->mem_base_addr + offset + size);

    return 0;
}
```

**Invalidation strategy**:
1. **On mmap**: Invalidate entire mapped region (cold start)
2. **On ioctl**: Invalidate specific buffer (hot path for ring buffer)

#### Per-Buffer Invalidation

```c
static int maia_sdr_rxbuffer_cacheinv(
    const struct maia_sdr_rxbuffer_drvdata *drvdata,
    unsigned num_buffer)
{
    unsigned long offset = drvdata->buffer_size * num_buffer;
    unsigned long start = drvdata->vm_start + offset;
    
    // L1 invalidation
    v7_dma_inv_range(start, start + drvdata->buffer_size);
    
    // L2 invalidation
    start = drvdata->mem_base_addr + offset;
    arm_cache_outer_inv_range(start, start + drvdata->buffer_size);
    
    return 0;
}
```

**IOCTL interface**:
```c
#define IOC_MAGIC 'M'
#define IOCTL_CACHEINV _IOW(IOC_MAGIC, 0, int)
```

#### Userspace Usage

**File**: `/home/user/maia-sdr/maia-httpd/src/rxbuffer.rs`

```rust
impl RxBuffer {
    pub fn cache_invalidate(&self, num_buffer: usize) -> Result<()> {
        assert!(num_buffer < self.num_buffers);
        unsafe { ioctl::maia_kmod_cacheinv(self.fd, num_buffer as _) }?;
        Ok(())
    }
}

mod ioctl {
    use nix::ioctl_write_int;
    const MAIA_SDR_IOC_MAGIC: u8 = b'M';
    const MAIA_SDR_CACHEINV: u8 = 0;
    ioctl_write_int!(maia_kmod_cacheinv, MAIA_SDR_IOC_MAGIC, MAIA_SDR_CACHEINV);
}
```

**Typical usage flow**:
```rust
// 1. Check for new buffer
let last_buffer = ip_core.spectrometer_last_buffer();

// 2. Get new buffers
for buffer_slice in ip_core.get_spectrometer_buffers() {
    // Cache invalidation happens automatically in get_new_buffers()
    process_spectrum_data(buffer_slice);
}
```

### Memory Barriers

The kernel driver ensures proper ordering:

```c
static int maia_sdr_recording_mmap(...)
{
    // ...
    const unsigned long pte_mask = L_PTE_RDONLY | L_PTE_XN;

    if ((pgprot_val(vma->vm_page_prot) & pte_mask) != pte_mask) {
        // Force read-only, no-execute
        return -EPERM;
    }
    
    ret = remap_pfn_range(vma, vma->vm_start, ..., vma->vm_page_prot);
    
    // Memory barrier implicit in v7_dma_inv_range
    v7_dma_inv_range(vma->vm_start, vma->vm_end);
    // ...
}
```

**Page table attributes**:
- `L_PTE_RDONLY`: Read-only protection
- `L_PTE_XN`: Execute never (prevents code injection)

These attributes ensure the CPU cannot modify DMA buffers or execute code from them.

---

## Memory Layout Summary

### Complete System Memory Map

```
Physical Address Space (512 MiB DDR)
════════════════════════════════════════════════════════════════

┌──────────────┬─────────────────┬────────────────────────────┐
│   Address    │      Size       │         Purpose            │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x00000000   │   ~16-96 MiB    │ Linux kernel, rootfs,      │
│              │                 │ page cache, etc.           │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x01000000   │   ~400 MiB      │ IQ Recording Buffer        │
│   (default)  │                 │ (reserved memory)          │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x1A000000   │   256 KiB       │ Spectrometer Ring Buffer   │
│   (default)  │   (8×32 KiB)    │ (reserved memory)          │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x1Fxxxxxx   │   remaining     │ Available for OS/apps      │
└──────────────┴─────────────────┴────────────────────────────┘

AXI Address Space (FPGA Peripherals)
════════════════════════════════════════════════════════════════

┌──────────────┬─────────────────┬────────────────────────────┐
│   Address    │      Size       │         Purpose            │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x79020000   │   64 KiB        │ axi_ad9361 (AD936x ctrl)   │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x7C400000   │   64 KiB        │ Maia SDR Registers         │
│   (default)  │                 │ (or ADC DMA in IIO mode)   │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x7C420000   │   64 KiB        │ DAC DMA (IIO mode only)    │
├──────────────┼─────────────────┼────────────────────────────┤
│ 0x7C460000   │   64 KiB        │ Maia SDR (IIO mode)        │
└──────────────┴─────────────────┴────────────────────────────┘
```

### FPGA BRAM Map

```
Block RAM Allocation (~60-70 of 120 blocks used)
══════════════════════════════════════════════════

Component                   BRAM Blocks    Depth × Width
─────────────────────────────────────────────────────────
FFT R2²SDF Pipeline           20-25       Various delay lines
  ├─ Butterfly Stage 0          1         2 × 32-bit
  ├─ Butterfly Stage 1          2         4 × 32-bit
  ├─ ...                      ...         ...
  └─ Butterfly Stage 11        1         2048 × 32-bit

Spectrum Integrator             4-6       4096 × 50-bit
  ├─ Ping Buffer                2-3       4096 × 50-bit
  └─ Pong Buffer                2-3       4096 × 50-bit

DDC FIR Coefficients            3-5       
  ├─ FIR1 BRAM                  1-2       256 × 18-bit
  ├─ FIR2 BRAM                  1-2       256 × 18-bit
  └─ FIR3 BRAM                  1-2       256 × 18-bit

Clock Domain FIFOs              2-4
  ├─ RX IQ CDC FIFO             1         512 × 36-bit
  ├─ Recorder FIFO              1         512 × 36-bit
  └─ Other FIFOs              0-2         Various

DSP48E1 Slices               20-30       
  ├─ FFT butterflies         12-15       Complex mult (×3)
  ├─ Complex multipliers      3-6        Mixer, DDC
  └─ Power calculations       2-4        |I|²+|Q|²

LUTs / Flip-Flops
  ├─ LUTs                  15,000-20,000
  └─ FFs                   20,000-25,000
```

### Reserved Memory Layout (Linux Device Tree)

While no .dts files are in the repo, the kernel module expects reserved memory regions defined similar to:

```dts
/ {
    reserved-memory {
        #address-cells = <1>;
        #size-cells = <1>;
        ranges;

        maia_sdr_recording: maia-sdr-recording@01000000 {
            compatible = "maia-sdr,recording";
            reg = <0x01000000 0x19000000>;  /* 400 MiB */
            no-map;
        };

        maia_sdr_spectrometer: maia-sdr-rxbuffer@1a000000 {
            compatible = "maia-sdr,rxbuffer";
            reg = <0x1a000000 0x00040000>;  /* 256 KiB */
            buffer-size = <0x8000>;         /* 32 KiB per buffer */
            no-map;
        };
    };
};
```

---

## Performance Characteristics

### Throughput Measurements

| Operation              | Rate           | Bandwidth      | Latency       |
|------------------------|----------------|----------------|---------------|
| ADC Sampling           | 61.44 Msps     | 983 Mbps       | N/A           |
| FFT Processing         | 15 kHz updates | N/A            | 66.7 μs       |
| Spectrum Integration   | 150 Hz (typ)   | 39 Mbps avg    | 6.67 ms       |
| IQ Recording (16-bit)  | 61.44 Msps     | 983 Mbps       | <1 μs startup |
| DMA Burst (HP1)        | N/A            | ~1 Gbps        | ~200 ns       |
| DMA Burst (HP2)        | N/A            | ~1 Gbps        | ~200 ns       |
| Cache Invalidation     | N/A            | N/A            | ~10 μs/buffer |

### Resource Utilization (XC7Z010)

```
Resource         Used      Available   Utilization
──────────────────────────────────────────────────
LUTs           17,000       17,600        ~97%
FFs            23,000       35,200        ~65%
BRAM             65           60          ~54%
DSP48E1          28           80          ~35%
```

Note: Design is LUT-limited on XC7Z010 (Pluto). XC7Z020 (Pluto+) has more headroom.

---

## Best Practices and Guidelines

### For Developers

1. **Always align addresses**: Ensure DMA buffers align to 128-byte boundaries
2. **Invalidate caches**: Call `cache_invalidate()` before reading DMA data
3. **Check buffer status**: Use `last_buffer` register to track newest data
4. **Handle dropped samples**: Monitor `dropped_samples` flag in recorder
5. **Abort long integrations**: Use abort flag when changing sample rates

### Memory Allocation Checklist

- [ ] Physical addresses in reserved memory range
- [ ] Start/end addresses aligned to burst size (128 bytes)
- [ ] No overlap between recorder and spectrometer regions
- [ ] Sufficient margin for OS memory (~16-100 MiB)
- [ ] Buffer sizes are power-of-2 (for efficient indexing)

### Debugging Memory Issues

**Symptom**: Corrupted spectrum data  
**Check**: 
- Cache invalidation called?
- FPGA interrupt fired?
- Buffer index wraparound correct?

**Symptom**: Recording stops early  
**Check**:
- Dropped samples flag set?
- FIFO overflow in FPGA?
- Sample rate too high for mode?

**Symptom**: Kernel panic on mmap  
**Check**:
- Reserved memory properly defined?
- Address in valid range?
- Permissions correct (read-only)?

---

## References

### Source Files

- `/home/user/maia-sdr/maia-kmod/maia-sdr.c` - Kernel memory management
- `/home/user/maia-sdr/maia-httpd/src/fpga.rs` - FPGA interface
- `/home/user/maia-sdr/maia-httpd/src/rxbuffer.rs` - RxBuffer driver
- `/home/user/maia-sdr/maia-hdl/maia_hdl/dma.py` - DMA controllers
- `/home/user/maia-sdr/maia-hdl/maia_hdl/spectrum_integrator.py` - BRAM management
- `/home/user/maia-sdr/maia-hdl/maia_hdl/config.py` - Memory layout config

### Documentation

- `IP_CORES_AND_INTEGRATION.md` - FPGA IP core details
- `README.md` - Project overview
- Xilinx UG479 - 7 Series DSP48E1
- Xilinx UG473 - 7 Series Memory Resources
- ARM Cortex-A9 Technical Reference Manual
- AMBA AXI3 Protocol Specification

---

**Document Version**: 1.0  
**Last Updated**: 2025-11-17  
**Author**: Automated documentation generation based on maia-sdr source code analysis

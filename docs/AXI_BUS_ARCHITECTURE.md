# AXI Bus Architecture in Maia-HDL

## Table of Contents
1. [Overview](#overview)
2. [AXI4-Lite for Register Access](#axi4-lite-for-register-access)
3. [AXI4 Full for DMA](#axi4-full-for-dma)
4. [AXI-Stream for Data Streaming](#axi-stream-for-data-streaming)
5. [Bus Width and Timing](#bus-width-and-timing)
6. [Amaranth AXI Implementation Patterns](#amaranth-axi-implementation-patterns)
7. [CPU-FPGA Communication](#cpu-fpga-communication)
8. [Timing Diagrams](#timing-diagrams)

---

## Overview

Maia-SDR uses three AXI protocol variants for different purposes:

- **AXI4-Lite**: Simple memory-mapped register access (CPU ↔ FPGA control)
- **AXI4 Full (AXI3)**: High-performance DMA transfers (FPGA → DDR RAM)
- **AXI-Stream**: Data streaming within FPGA fabric (internal data paths)

### Key Design Principles

1. **Clock Domain Separation**: Different buses operate in different clock domains
   - `s_axi_lite`: AXI4-Lite control interface clock
   - `sync`: Main FPGA processing clock
   - `sampling`: ADC sampling clock
   - `clk2x`, `clk3x`: Higher-speed processing clocks

2. **Handshaking Protocol**: All interfaces use valid/ready handshaking
   - Transfer occurs when `valid & ready` both high
   - No combinational paths from ready to valid

3. **Amaranth HDL**: All implementations use Amaranth (nMigen) Python HDL

---

## AXI4-Lite for Register Access

### Purpose
AXI4-Lite provides the CPU interface for controlling the FPGA. It's used for:
- Reading status registers
- Writing configuration settings
- Triggering operations (start/stop)
- Interrupt management

### Implementation

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/axi4_lite.py`

```python
class Axi4LiteRegisterBridge(Elaboratable):
    """AXI4-Lite to register bus bridge
    
    Address width: address_width + 2 (byte addressing)
    Data width: 32 bits
    """
```

### Address Mapping

The AXI4-Lite bus is mapped to three register banks:

```
Base Address    Size    Region              Description
─────────────────────────────────────────────────────────────
0x00            16B     Control Registers   Product ID, version, control, interrupts
0x10            8B      Recorder Registers  IQ recorder control
0x20            32B     SDR Registers       Spectrometer, DDC configuration
```

### Register Bus Protocol

The AXI4-Lite bridge converts AXI transactions to a custom register bus:

**Signals**:
- `ren` (out): Read enable - pulsed for one cycle to initiate read
- `rdone` (in): Read done - pulsed when read data is ready
- `rdata[31:0]` (in): Read data
- `wstrobe[3:0]` (out): Write strobe (one bit per byte)
- `wdone` (in): Write done - pulsed when write completes
- `address[N-1:0]` (out): Word address (not byte address)
- `wdata[31:0]` (out): Write data

### Key Features

1. **Byte-to-Word Address Translation**
   ```python
   self.address.eq(Mux(start_write,
                       self.axi.awaddr >> 2,  # Divide by 4 for word addressing
                       self.axi.araddr >> 2))
   ```

2. **Fair Arbitration**
   - Alternates between read and write when both pending
   - Uses `write_preference` signal to prevent starvation

3. **Single-Cycle Response**
   - Combinational read data: `rdata` valid when `ren` asserted
   - Registered write: `wstrobe` applied on clock edge

### Timing Characteristics

- **Read Latency**: 2 cycles (1 for address, 1 for data)
- **Write Latency**: 2 cycles (1 for address/data, 1 for response)
- **Throughput**: 1 transaction per 2 cycles (pipelined)

---

## AXI4 Full for DMA

### Purpose
AXI4 Full (specifically AXI3) is used for high-bandwidth DMA transfers from the FPGA to DDR memory:
- Spectrometer FFT results
- IQ recording samples

### Implementation

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/dma.py`

Two DMA engines are implemented:

#### 1. DmaBRAMWrite - Cyclic Buffer DMA

```python
class DmaBRAMWrite(Elaboratable):
    """Cyclic DMA BRAM -> AXI3
    
    Reads from internal BRAM and writes to ring buffer in DDR.
    Used for spectrometer FFT results.
    """
```

**Key Parameters**:
- `base_address`: Ring buffer base address (e.g., 0x1a000000 for spectrometer)
- `num_buffers_log2`: Number of buffers = 2^N (e.g., 3 → 8 buffers)
- `bram_awidth`: BRAM address width (e.g., 12 → 4096 words)
- `axi_width`: AXI data width (64 bits)
- `axi_awidth`: AXI address width (32 bits)

**Operation**:
1. Pulse `start` to begin transfer
2. Reads entire BRAM sequentially
3. Writes to next buffer in ring
4. Pulses `busy` low when complete
5. Increments `last_buffer` index

**Burst Configuration**:
- Burst type: INCR (incrementing)
- Burst length: 16 beats (hardcoded)
- Burst size: 8 bytes per beat (64-bit)
- Cache attributes: 0b0011 (normal non-cacheable bufferable)

#### 2. DmaStreamWrite - Stream to Memory DMA

```python
class DmaStreamWrite(Elaboratable):
    """DMA stream -> AXI3
    
    Reads from AXI-Stream interface and writes to linear address range.
    Used for IQ recorder.
    """
```

**Key Parameters**:
- `start_address`: First write address (e.g., 0x01000000)
- `end_address`: Last write address (e.g., 0x1a000000)
- `width`: Data width (64 bits)

**Operation**:
1. Pulse `start` to begin streaming
2. Consumes stream data via `stream_data`, `stream_valid`, `stream_ready`
3. Writes sequentially from start to end address
4. Can be stopped early with `stop` signal
5. Pulses `finished` when complete or stopped

**Flow Control**:
- Manages up to 2 outstanding write bursts
- Tracks write responses to prevent overflow
- Backpressure via `stream_ready` signal

### AXI3 Signal Details

**Write Address Channel (AW)**:
- `awid`: Transaction ID (not used in AXI4-Lite)
- `awaddr[31:0]`: Write address
- `awlen[3:0]`: Burst length - 1 (AXI3: 4 bits)
- `awsize[2:0]`: Bytes per beat (3 = 8 bytes)
- `awburst[1:0]`: Burst type (01 = INCR)
- `awcache[3:0]`: Cache attributes
- `awprot[2:0]`: Protection attributes
- `awlock[1:0]`: Lock type (AXI3: 2 bits)
- `awvalid`: Valid signal
- `awready`: Ready signal

**Write Data Channel (W)**:
- `wid[N-1:0]`: Write ID (AXI3 only)
- `wdata[63:0]`: Write data (64 bits)
- `wstrb[7:0]`: Write strobes (all 1's = full word)
- `wlast`: Last beat in burst
- `wvalid`: Valid signal
- `wready`: Ready signal

**Write Response Channel (B)**:
- `bid[N-1:0]`: Response ID
- `bresp[1:0]`: Write response (00 = OKAY)
- `bvalid`: Valid signal
- `bready`: Ready signal (always 1 in maia-sdr)

### Timing Characteristics

**DmaBRAMWrite**:
- BRAM read latency: 2 cycles (configurable)
- Burst initiation: Addresses pre-generated, no delay
- Throughput: Sustained 64 bits/cycle (limited by BRAM)

**DmaStreamWrite**:
- Stream to AXI latency: < 1 cycle (combinational data path)
- Burst size: 16 beats × 8 bytes = 128 bytes
- Max throughput: 64 bits/cycle (when stream provides data)
- Backpressure handling: Up to 2 bursts in flight

### Address Alignment

Both DMA engines enforce burst-aligned addresses:

```python
addr_shift = burst_len_log2 + bytes_per_word_log2  # 4 + 3 = 7
# Address must be aligned to 128 bytes (2^7)
```

---

## AXI-Stream for Data Streaming

### Purpose
AXI-Stream is used for internal data flow within the FPGA:
- IQ samples from ADC to processing blocks
- DDC (Digital Down Converter) output
- Spectrometer input
- Recorder input
- FIFO interfaces

### Protocol

AXI-Stream uses a simple handshaking protocol:

**Signals**:
- `tdata[N-1:0]`: Data payload
- `tvalid`: Data valid
- `tready`: Consumer ready
- `tlast`: Last data in packet (optional, not always used)

**Transfer Rule**: 
```
Data transfers when: tvalid & tready = 1
```

### Implementation Patterns

#### 1. Skid Buffer (Depth-2 FIFO)

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/buffer.py`

```python
class SkidBuffer(Elaboratable):
    """Skid buffer for AXI-Stream
    
    Allows ready signal to go low for one cycle without losing data.
    Essential for breaking combinational paths.
    """
```

**Operation**:
- Normal: Data passes through when both sides ready
- Backpressure: Stores one data item in `skid_data` register
- Depth: 2 (primary register + skid register)

#### 2. Async FIFO for Clock Domain Crossing

**File**: `/home/user/maia-sdr/maia-hdl/maia_hdl/fifo.py`

```python
class AsyncFifo18_36(Elaboratable):
    """Asynchronous FIFO using Xilinx FIFO18_36 primitive
    
    Used to cross clock domains safely.
    Width: 36 bits (32 data + 4 parity)
    """
```

**Usage in IQ Recorder**:
```
sampling domain → sync domain → s_axi_lite domain
     (ADC)        (Processing)      (DMA)
        ↓              ↓                ↓
    RxIQCDC      AsyncFifo18_36    DmaStreamWrite
```

#### 3. Stream-like Interfaces

Many modules use simplified stream interfaces:

**Pattern**:
```python
# Input side
self.in_data = Signal(width)
self.in_valid = Signal()
self.in_ready = Signal()

# Output side  
self.out_data = Signal(width)
self.out_valid = Signal()
self.out_ready = Signal()
```

**Examples**:
- **FIR filters**: Use valid/ready handshaking for backpressure
- **DDC**: Consumes IQ stream, produces decimated stream
- **Packers**: Convert bit widths (e.g., 16-bit → 32-bit)

### Backpressure Handling

Maia-SDR implements proper backpressure throughout:

1. **DmaStreamWrite** → can assert `stream_ready` low when:
   - No outstanding burst slots available
   - Write response buffer full

2. **AsyncFifo** → can fill up, causing:
   - `full` flag assertion
   - `wrerr` error if write attempted when full
   - Recorder tracks this in `dropped_samples` flag

3. **Skid Buffer** → can assert `in_ready` low when:
   - Output blocked AND skid register full

---

## Bus Width and Timing

### Data Widths Summary

| Interface           | Data Width | Address Width | Notes                    |
|---------------------|------------|---------------|--------------------------|
| AXI4-Lite           | 32 bits    | (aw+2) bits   | Word-addressed registers |
| AXI3 (DMA)          | 64 bits    | 32 bits       | Byte-addressed memory    |
| IQ samples (input)  | 12 bits    | N/A           | From ADC                 |
| IQ samples (processing) | 16 bits | N/A          | Internally               |
| Stream interfaces   | Varies     | N/A           | 32, 36, 64 bits          |

### Clock Domains

| Domain         | Purpose                      | Typical Freq  | Notes                     |
|----------------|------------------------------|---------------|---------------------------|
| `s_axi_lite`   | AXI4-Lite control interface  | 100 MHz       | CPU interface clock       |
| `sampling`     | ADC sampling                 | 61.44 MHz     | AD9361 sample rate        |
| `sync`         | Main processing              | ~122 MHz      | 2× sampling (typical)     |
| `clk2x`        | FFT processing               | ~244 MHz      | 4× sampling               |
| `clk3x`        | DDC/FIR processing           | ~183 MHz      | 3× sampling               |

### Clock Domain Crossing

All CDC is handled explicitly:

1. **RxIQCDC**: `sampling` → `sync`
   - Uses multi-bit synchronizer
   - Includes strobe generation
   
2. **RegisterCDC**: `s_axi_lite` → `sync`
   - Synchronizes register bus across domains
   - Handles ren/rdone/wstrobe/wdone handshaking

3. **PulseSynchronizer**: Single-bit pulse CDC
   - Converts pulses between domains
   - Used for interrupts

4. **FFSynchronizer**: Multi-bit synchronization
   - For status signals (mode, configuration)
   - 2-flip-flop synchronizer

### Timing Constraints

**AXI4-Lite Transactions**:
```
Cycle 0: CPU writes AWADDR, AWVALID, WDATA, WVALID
Cycle 1: Bridge asserts AWREADY, WREADY, captures data
Cycle 2: Bridge asserts BVALID
Cycle 3: CPU asserts BREADY, transaction completes
```

**AXI3 Write Burst** (16 beats):
```
Cycle 0: AWVALID + AWADDR for burst
Cycle 1: AWREADY acknowledges
Cycle 2-17: WVALID + WDATA for each beat
Cycle 18: BVALID when all writes complete
```

---

## Amaranth AXI Implementation Patterns

### 1. Signal Naming Convention

Maia-SDR follows Amaranth HDL conventions:

```python
# AXI signals use lowercase with underscores
self.awaddr = Signal(address_bits, name='awaddr')
self.awvalid = Signal(name='awvalid')

# Internal signals use lowercase
strobe_in = Signal()
busy = Signal()

# Constants use uppercase
BRAM_SIZE = 4096
```

### 2. Interface Definition Pattern

**AxiInterface Class** (`axi.py`):
```python
class AxiInterface:
    """Defines AXI signals based on configuration"""
    
    def __init__(self, device: AxiDevice, channels: List[AxiChannel],
                 version: AxiVersion, name: Optional[str] = None):
        # Creates all necessary signals based on:
        # - device: MANAGER or SUBORDINATE
        # - channels: READ and/or WRITE
        # - version: AXI3, AXI4, AXI4LITE
```

**Usage**:
```python
# Create AXI4-Lite subordinate with read+write
self.axi = axi.AxiInterface(
    axi.AxiDevice.SUBORDINATE,
    [axi.AxiChannel(axi.AxiDirection.READ, address_width, 32),
     axi.AxiChannel(axi.AxiDirection.WRITE, address_width, 32)],
    axi.AxiVersion.AXI4LITE,
    name='s_axi_lite')

# Create AXI3 manager with write only
self.axi = axi.AxiInterface(
    axi.AxiDevice.MANAGER,
    [axi.AxiChannel(axi.AxiDirection.WRITE, 32, 64)],
    axi.AxiVersion.AXI3,
    name='m_axi_dma')
```

### 3. Handshake Helper Methods

```python
class AxiInterface:
    def aw_handshake(self):
        return self.awvalid & self.awready
    
    def w_handshake(self):
        return self.wvalid & self.wready
    
    def b_handshake(self):
        return self.bvalid & self.bready
```

**Usage in Logic**:
```python
with m.If(self.axi.aw_handshake()):
    m.d.sync += address_counter.eq(address_counter + 1)
```

### 4. Domain Renaming Pattern

Amaranth allows flexible clock domain assignment:

```python
# Create module in custom domain
dma_renamer = DomainRenamer({'sync': 's_axi_lite'})
self.dma = dma_renamer(DmaStreamWrite(...))

# Or inline
m.submodules.pack16 = DomainRenamer({'sync': 'sampling'})(Pack16IQto32())
```

### 5. Register Implementation Pattern

**Read Logic** (combinational):
```python
with m.If(self.ren):
    m.d.comb += self.rdata.eq(register_value)
```

**Write Logic** (synchronous):
```python
for j in range(field.width):
    strobe = self.wstrobe[k // 8]
    with m.If(strobe):
        m.d.sync += self[field.name][j].eq(self.wdata[k])
```

### 6. State Machine Pattern

Not explicit FSM, but implicit state tracking:

```python
busy = Signal()
running = Signal()

with m.If(start):
    m.d.sync += busy.eq(1)
    
with m.If(done_condition):
    m.d.sync += busy.eq(0)
```

### 7. Counter with Overflow Detection

```python
counter_next = Signal(len(counter) + 1)
overflow = counter_next[-1]  # MSB indicates overflow
m.d.comb += counter_next.eq(counter + 1)

with m.If(increment):
    m.d.sync += counter.eq(counter_next)
```

### 8. Burst Control Pattern

```python
# Track outstanding transactions
one_outstanding = Signal()
two_outstanding = Signal()

with m.If(new_burst & ~burst_complete):
    m.d.sync += [
        one_outstanding.eq(~one_outstanding),
        two_outstanding.eq(one_outstanding),
    ]
```

---

## CPU-FPGA Communication

### System Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Xilinx Zynq SoC (Pluto/Similar Platform)              │
│                                                          │
│  ┌────────────────┐           ┌────────────────────┐   │
│  │  ARM Cortex-A9 │           │      FPGA (PL)     │   │
│  │    (CPU/PS)    │           │                    │   │
│  │                │           │  ┌──────────────┐  │   │
│  │  ┌──────────┐  │  AXI4-Lite│  │ Maia SDR IP  │  │   │
│  │  │  Linux   │  │◄──────────┤  │              │  │   │
│  │  │  Driver  │  │  (32-bit) │  │ - Registers  │  │   │
│  │  └──────────┘  │           │  │ - DDC        │  │   │
│  │       ▲        │           │  │ - FFT        │  │   │
│  │       │        │           │  │ - Recorder   │  │   │
│  │  ┌────┴─────┐  │           │  └──────┬───────┘  │   │
│  │  │maia-httpd│  │           │         │          │   │
│  │  │(userspace)│ │           │         │ AXI3     │   │
│  │  └──────────┘  │           │         ▼          │   │
│  └────────────────┘           │  ┌──────────────┐  │   │
│         ▲                      │  │  AXI HP0/1   │  │   │
│         │ HTTP/WebSocket       │  └──────┬───────┘  │   │
│         ▼                      │         │          │   │
│  ┌──────────────┐              └─────────┼──────────┘   │
│  │   Web UI     │                        │              │
│  └──────────────┘                        ▼              │
│                                   ┌─────────────┐       │
│                                   │  DDR Memory │       │
│                                   │  (Shared)   │       │
│                                   └─────────────┘       │
└─────────────────────────────────────────────────────────┘
```

### Memory Map

The Maia SDR IP core is memory-mapped in the CPU's address space:

```
CPU Physical Address Space:
┌─────────────────────┬──────────────┬─────────────────────────┐
│ Address Range       │ Size         │ Purpose                 │
├─────────────────────┼──────────────┼─────────────────────────┤
│ 0x0000_0000         │ Varies       │ DDR RAM (shared)        │
│ 0x0100_0000         │ ~384 MB      │ IQ Recorder Buffer      │
│ 0x1A00_0000         │ ~96 MB       │ Spectrometer Buffers    │
│ 0x4000_0000         │ 64K (typ)    │ Maia SDR Registers ──┐  │
│   ├─ 0x00          │ 16B          │   Control Registers  │  │
│   ├─ 0x10          │ 8B           │   Recorder Registers │  │
│   └─ 0x20          │ 32B          │   SDR Registers      │  │
└─────────────────────┴──────────────┴──────────────────────┘──┘
```

### Communication Flow

#### 1. Register Access (Control Plane)

**User Space → Kernel → FPGA**:

```
Web Browser
    │ HTTP POST /api/spectrum/start
    ▼
maia-httpd (Rust)
    │ /dev/mem or UIO driver
    ▼
Memory-mapped I/O
    │ CPU write to 0x4000_0020
    ▼
AXI4-Lite Bus
    │ awaddr=0x20, wdata=...
    ▼
Axi4LiteRegisterBridge
    │ Decode address
    ▼
SDR Registers
    │ Set num_integrations field
    ▼
Spectrometer module starts
```

**Typical Register Write Sequence**:

```c
// Pseudo-code for CPU write
volatile uint32_t *reg_base = mmap(0x40000000, ...);

// Start spectrometer with 1000 integrations
reg_base[0x20/4] = (1 << 0) |           // use_ddc_out
                    (1000 << 1) |        // num_integrations
                    (0 << 24) |          // abort
                    (1 << 26);           // peak_detect

// This becomes AXI4-Lite transaction:
// AWADDR = 0x20, WDATA = 0x040003E1
```

**Register Read Sequence**:

```c
// Read last buffer index
uint32_t status = reg_base[0x20/4];
uint8_t last_buffer = (status >> 16) & 0xFF;

// AXI4-Lite transaction:
// ARADDR = 0x20, RDATA returned
```

#### 2. DMA Transfer (Data Plane)

**FPGA → DDR Memory**:

```
ADC samples
    ▼
IQ Processing (sync domain)
    ▼
Recorder16IQ
    ├─ Pack samples (16-bit → 64-bit)
    ├─ AsyncFifo (CDC to s_axi_lite domain)
    ▼
DmaStreamWrite
    ├─ Generate AXI3 write bursts
    ├─ AWADDR, WDATA, etc.
    ▼
AXI HP (High Performance) Port
    ▼
DDR Memory (0x0100_0000 - 0x1A00_0000)
    ▼
CPU reads via mmap()
    ▼
maia-httpd serves to web browser
```

**DMA Initiation**:

```c
// CPU triggers IQ recording
reg_base[0x10/4] = (1 << 0) |      // start
                   (0 << 16);       // mode = 16-bit

// FPGA starts DMA:
// 1. DmaStreamWrite.start = 1
// 2. Begins AXI3 write bursts to 0x0100_0000
// 3. Continues until stopped or end reached
```

**DMA Completion**:

```c
// Poll for completion
while (!(reg_base[0x10/4] & (1 << 0))) {  // check stopped bit
    usleep(1000);
}

// Read final address
uint32_t next_addr = reg_base[0x14/4];
size_t bytes_recorded = next_addr - 0x0100_0000;
```

#### 3. Interrupt Handling

**FPGA → CPU**:

```
Spectrometer completes integration
    ▼
Spectrometer.interrupt_out = 1 (sync domain)
    ▼
PulseSynchronizer (CDC to s_axi_lite)
    ▼
Control Registers['interrupts']['spectrometer'] = 1 (Rsticky)
    ▼
interrupt_out pin → GIC (Generic Interrupt Controller)
    ▼
Linux IRQ handler
    ▼
maia-httpd woken up (select/poll/epoll)
    ▼
Read spectrometer data from DDR
    ▼
Send to web browser via WebSocket
```

**Interrupt Acknowledge**:

```c
// Reading the interrupt register clears sticky bit
uint32_t irq_status = reg_base[0x0C/4];
if (irq_status & 0x01) {
    // Spectrometer interrupt
    handle_spectrometer_data();
}
// Reading clears the sticky bit automatically
```

### Performance Characteristics

**AXI4-Lite Control**:
- Bandwidth: ~400 MB/s @ 100 MHz (32-bit)
- Latency: ~100ns per transaction
- Typical usage: <1% of bandwidth (infrequent configuration changes)

**AXI3 DMA**:
- Bandwidth: ~800 MB/s @ 100 MHz (64-bit)
- Burst efficiency: ~95% (16-beat bursts)
- Typical sustained: ~600 MB/s (IQ recording at 61.44 MHz)

**Spectrometer DMA**:
- FFT size: 8192 points
- Output: 8192 × 4 bytes = 32 KB per FFT
- Rate: ~30 FFTs/sec → ~1 MB/s

**IQ Recorder DMA**:
- Sample rate: 61.44 MHz (complex)
- 16-bit mode: 2 × 2 bytes = 4 bytes/sample
- Throughput: 245.76 MB/s sustained

---

## Timing Diagrams

### AXI4-Lite Read Transaction

```
Clock    : ___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___
           
ARVALID  : _______┌───────────┐___________________
ARADDR   : _______< 0x20      >___________________
ARREADY  : _______________┌───┐___________________
           
RVALID   : ___________________┌───┐_______________
RDATA    : ___________________< DATA >____________
RREADY   : ___┌───────────────────────┐___________
RRESP    : ___________________< OKAY >____________
           
Cycle    :   0   1   2   3   4   5
Description:
  0: Master presents address
  1: Slave accepts address (ARREADY)
  2: Slave prepares data
  3: Slave presents data (RVALID)
  4: Master accepts (RREADY)
```

### AXI4-Lite Write Transaction

```
Clock    : ___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___
           
AWVALID  : _______┌───────────┐___________________
AWADDR   : _______< 0x20      >___________________
AWREADY  : _______________┌───┐___________________
           
WVALID   : _______┌───────────┐___________________
WDATA    : _______< 0x1234    >___________________
WSTRB    : _______< 0xF       >___________________
WREADY   : _______________┌───┐___________________
           
BVALID   : ___________________┌───┐_______________
BRESP    : ___________________< OKAY >____________
BREADY   : _______┌───────────────────┐___________
           
Cycle    :   0   1   2   3   4   5
Description:
  0: Master presents address and data
  1: Slave accepts both (AWREADY, WREADY)
  2: Slave processes write
  3: Slave sends response (BVALID)
  4: Master accepts (BREADY)
```

### AXI3 Write Burst (Simplified 4-beat)

```
Clock    : ___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___
           
AWVALID  : _______┌───────┐_______________________________________________________
AWADDR   : _______< 0x100 >_______________________________________________________
AWLEN    : _______< 0x3   >_______________________________________________________ (4 beats)
AWREADY  : _______________┌───┐___________________________________________________
           
WVALID   : _______________┌───────────────────────────────────┐___________________
WDATA    : _______________< D0 >___< D1 >___< D2 >___< D3 >________________________
WLAST    : ___________________________________________┌───┐_______________________
WREADY   : _______________┌───────────────────────────────────┐___________________
           
BVALID   : ___________________________________________________┌───┐_______________
BRESP    : ___________________________________________________< OKAY >____________
BREADY   : _______┌───────────────────────────────────────────────────┐___________
           
Cycle    :   0   1   2   3   4   5   6   7   8   9
Description:
  0: Master sends address with burst length
  1: Slave accepts address
  2-5: Master sends 4 data beats
  5: WLAST asserted on final beat
  6: Slave processes burst
  7: Slave sends single response for entire burst
```

### AXI-Stream Transfer

```
Clock    : ___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___
           
TVALID   : _______┌───────────────────────────┐___________
TDATA    : _______< D0 >___< D1 >___< D2 >____< D3 >______
TREADY   : _______┌───────┐_______┌───────────────┐_______
           
Transfer :       [ D0 ]     [ D1 ×]     [D1 ]  [D2]  [D3×]
           
Cycle    :   0   1   2   3   4   5   6   7
Description:
  0: Source not ready
  1: D0 transfers (TVALID=1, TREADY=1)
  2: D1 presented but sink not ready (stalls)
  3: D1 held, still not ready
  4: D1 transfers
  5: D2 transfers  
  6: D3 presented
  7: D3 not transferred (TREADY=0)
```

### Skid Buffer Operation

```
Clock    : ___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___
           
in_valid : _______┌───────────────────────────────────┐_______________
in_data  : _______< D0 >___< D1 >___< D2 >___< D3 >_____________________
in_ready : _______┌───────────┐___________┌───────────────────┐_______
           
Internal :
skid_valid: _______________┌───────────────┐_____________________________
skid_data : _______________< D1 >___< D2 >_______________________________
           
out_valid: _______________┌───────────────────────────────┐_______________
out_data : _______________< D0 >___< D1 >___< D2 >___< D3 >_______________
out_ready: _______┌───┐_______________┌───┐___┌───────────────┐_______
           
Cycle    :   0   1   2   3   4   5   6   7   8
Description:
  1: D0 passes through (no backpressure)
  2: D1 enters, output blocked → goes to skid
  3: D2 enters skid, in_ready goes low
  4: Output consumes D1 from skid
  5: D2 moves to output, D3 enters skid
  6-7: Normal operation resumes
```

### DMA Stream Write with Backpressure

```
Clock         : ___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___┌───┐___
           
stream_valid  : _______┌───────────────────────────────────────────┐_______
stream_data   : _______< D0 >___< D1 >___< D2 >___< D3 >___< D4 >___________
stream_ready  : _______┌───────────────┐___┌───────┐___┌───────────┐_______
           
Internal:
one_outstanding: _______________┌───────────────────────────────────┐_______
two_outstanding: ___________________________┌───────────┐___________________
           
WVALID        : _______________┌───────────────────┐___┌───────────┐_______
WDATA         : _______________< D0 >___< D1 >_________< D3 >___< D4 >______
WREADY        : _______________┌───────────────┐_______┌───────────┐_______
           
AWVALID       : _______________┌───┐___┌───┐___________┌───┐_______________
           
Cycle         :   0   1   2   3   4   5   6   7   8   9
Description:
  1: First burst starts, D0 accepted
  2: Second burst starts, D1 accepted
  3: Two bursts outstanding, stream_ready goes low
  4: D2 stalls (not accepted)
  5: First burst completes, one slot opens
  6: D3 accepted (new burst can start)
  7-8: D4 accepted
```

### Clock Domain Crossing (CDC) with Handshake

```
Domain A Clock: ___┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_
Domain B Clock: ___┌──┐__┌──┐__┌──┐__┌──┐__┌──┐__┌──┐__┌──┐
           
Domain A:
  i_ren       : _____┌───┐_________________________________
  i_address   : _____< ADDR >_____________________________
  i_wdata     : _____< DATA >_____________________________
  i_rdone     : _________________________┌───┐_____________
  i_rdata     : _________________________< RDATA >_________
           
CDC Logic:
  ren_sync    : _________┌────────┐_________________________  (in Domain B)
  req_toggle  : _____┌───────────────┐_____________________ (toggles in A)
  req_sync    : _________┌───────────────────┐_____________ (synced to B)
           
Domain B:
  o_ren       : _____________┌──┐___________________________
  o_address   : _____________< ADDR >_______________________
  o_rdone     : _____________________┌──┐___________________
  o_rdata     : _____________________< RDATA >______________
           
Description:
  - Domain A pulses i_ren with address
  - Toggle-based CDC carries request to Domain B
  - Domain B performs operation
  - Response synchronized back to Domain A
  - Minimum latency: 4-6 cycles
```

### Complete Register Read Timing (Multi-Domain)

```
s_axi_lite:  ___┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_┌─┐_
sync:        ___┌──┐__┌──┐__┌──┐__┌──┐__┌──┐__┌──┐__┌──┐__┌──┐
           
AXI Bus:
  ARVALID    : _____┌───┐_______________________________________
  ARADDR     : _____< 0x20 >___________________________________
  ARREADY    : _________┌───┐___________________________________
  RVALID     : _____________________________________┌───┐_______
  RDATA      : _____________________________________< DATA >____
           
Bridge:
  ren        : _________┌───┐___________________________________
  address    : _________< 0x08 >_______________________________  (word addr)
  rdone      : _____________________________________┌───┐_______
  rdata      : _____________________________________< DATA >____
           
RegisterCDC:
  i_ren      : _________┌───┐___________________________________
  o_ren      : _____________┌──┐_______________________________  (in sync)
  o_rdone    : _____________________┌──┐_______________________
  i_rdone    : _________________________┌───┐___________________
           
Register:
  ren        : _____________┌──┐_______________________________
  rdata      : _____________< DATA >___________________________  (comb)
  rdone      : _________________┌──┐___________________________
           
Cycle:         0  1  2  3  4  5  6  7  8  9  10
Description:
  1: AXI address phase
  2: Bridge latches, initiates CDC
  3-4: CDC synchronization delay
  5: Register access in sync domain
  6: Register responds (combinational read)
  7-8: CDC return path
  9: AXI data phase completes
  
Total latency: ~8-10 cycles for cross-domain register read
```

---

## Summary

### Key Takeaways

1. **Three-Bus Architecture**:
   - AXI4-Lite: Low-bandwidth control (32-bit, simple)
   - AXI3: High-bandwidth DMA (64-bit, burst-capable)
   - AXI-Stream: Internal data flow (variable width)

2. **Amaranth HDL Advantages**:
   - Flexible domain renaming
   - Reusable interface classes
   - Python-based signal construction
   - Clean handshaking patterns

3. **CPU Communication**:
   - Memory-mapped register access via AXI4-Lite
   - Shared DDR memory for large data
   - Interrupt-driven event notification
   - Zero-copy data transfer via DMA

4. **Clock Domain Management**:
   - Explicit CDC with proper synchronizers
   - Multiple processing clock domains (1x, 2x, 3x)
   - Handshake-based register CDC

5. **Backpressure Handling**:
   - Full AXI-Stream protocol throughout
   - Skid buffers for combinational path breaking
   - FIFOs for CDC and rate matching

### References

**Source Files**:
- `/home/user/maia-sdr/maia-hdl/maia_hdl/axi.py` - Core AXI interface definitions
- `/home/user/maia-sdr/maia-hdl/maia_hdl/axi4_lite.py` - AXI4-Lite bridge
- `/home/user/maia-sdr/maia-hdl/maia_hdl/dma.py` - DMA engines
- `/home/user/maia-sdr/maia-hdl/maia_hdl/buffer.py` - Skid buffer
- `/home/user/maia-sdr/maia-hdl/maia_hdl/fifo.py` - Async FIFO
- `/home/user/maia-sdr/maia-hdl/maia_hdl/register.py` - Register infrastructure
- `/home/user/maia-sdr/maia-hdl/maia_hdl/maia_sdr.py` - Top-level integration

**External Resources**:
- [ARM AMBA AXI Protocol Specification](https://developer.arm.com/documentation/ihi0022/)
- [Amaranth HDL Documentation](https://amaranth-lang.org/)
- [Xilinx AXI Reference Guide](https://www.xilinx.com/support/documentation/ip_documentation/axi_ref_guide/latest/ug1037-vivado-axi-reference-guide.pdf)

---

*Document generated for Maia-SDR project - https://maia-sdr.org/*

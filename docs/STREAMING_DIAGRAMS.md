# Maia SDR Data Streaming: Visual Diagrams

This document provides detailed visual diagrams for the Maia SDR data streaming pipeline.

## Complete System Architecture

```
┌───────────────────────────────────────────────────────────────────────────────────┐
│                              MAIA SDR SYSTEM OVERVIEW                              │
└───────────────────────────────────────────────────────────────────────────────────┘

    RF Input                ADALM Pluto SDR                    Client Device
    ════════                ═══════════════                    ═════════════
                                                              
 ┌──────────┐          ┌──────────────────────────────┐      ┌─────────────┐
 │          │          │  AD9361 RFIC                 │      │             │
 │ Antenna  │─────────▶│  ┌────────────┐              │      │   Browser   │
 │          │          │  │ RX Mixer & │              │      │             │
 └──────────┘          │  │    ADC     │              │      │ ┌─────────┐ │
                       │  └──────┬─────┘              │      │ │Waterfall│ │
 70 MHz - 6 GHz        │         │ 12-bit I/Q         │      │ │WebGL2   │ │
                       │         │ up to 61.44 Msps   │      │ └─────────┘ │
                       │  ┌──────▼──────────────────┐ │      │             │
                       │  │  Zynq-7000 SoC          │ │      │ ┌─────────┐ │
                       │  │                         │ │      │ │Controls │ │
                       │  │  ┌─────────────────┐   │ │      │ │UI       │ │
                       │  │  │ FPGA (PL)       │   │ │      │ └─────────┘ │
                       │  │  │                 │   │ │      └──────▲──────┘
                       │  │  │ FFT → DMA ──┐   │   │ │             │
                       │  │  │             │   │   │ │             │ HTTP/WS
                       │  │  │ DDC → Rec ──┼─┐ │   │ │             │ over
                       │  │  └─────────────┘ │ │   │ │             │ Ethernet
                       │  │                  │ │   │ │             │
                       │  │  ┌───────────────▼─▼─┐ │ │             │
                       │  │  │ DDR3 RAM          │ │ │             │
                       │  │  │ 512 MiB           │ │ │             │
                       │  │  └───────────────────┘ │ │             │
                       │  │                  ▲      │ │             │
                       │  │  ┌───────────────┴───┐ │ │             │
                       │  │  │ ARM Cortex-A9     │ │ │             │
                       │  │  │ (PS)              │ │ │             │
                       │  │  │                   │ │ │             │
                       │  │  │ ┌───────────────┐ │ │ │             │
                       │  │  │ │  maia-httpd   │ │ │ │             │
                       │  │  │ │  (Rust)       │─┼─┼─┼─────────────┘
                       │  │  │ │               │ │ │ │
                       │  │  │ │  HTTP Server  │ │ │ │
                       │  │  │ │  WebSocket    │ │ │ │
                       │  │  │ └───────────────┘ │ │ │
                       │  │  │                   │ │ │
                       │  │  │ ┌───────────────┐ │ │ │
                       │  │  │ │ Linux Kernel  │ │ │ │
                       │  │  │ │ maia-sdr.ko   │ │ │ │
                       │  │  │ │ (DMA buffers) │ │ │ │
                       │  │  │ └───────────────┘ │ │ │
                       │  │  └───────────────────┘ │ │
                       │  └─────────────────────────┘ │
                       └──────────────────────────────┘
```

## FPGA Processing Pipeline

```
┌────────────────────────────────────────────────────────────────────────────────┐
│                          FPGA DATA FLOW (Detailed)                             │
└────────────────────────────────────────────────────────────────────────────────┘

AD9361                    Clock Domains                      DMA Outputs
Input                     in FPGA
  │                       
  │  12-bit I/Q            ┌──────────────────────────────────────────────┐
  │  @ sampling_clk        │    SAMPLING DOMAIN                           │
  ▼                        │    (driven by AD9361 clock)                  │
┌────────────┐             │                                              │
│   Input    │             │  ┌──────────────┐                            │
│   Pads     │────────────▶│  │   RxIQCDC    │                            │
└────────────┘             │  │              │                            │
                           │  │  ┌────────┐  │                            │
                           │  │  │ Async  │  │                            │
                           │  │  │ FIFO   │  │                            │
                           │  │  └───┬────┘  │                            │
                           │  └──────┼───────┘                            │
                           └─────────┼────────────────────────────────────┘
                                     │
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                            SYNC DOMAIN                                       │
│                       (main processing clock)                                │
│                                                                              │
│  ┌───────────────┐        ┌──────────────┐         ┌──────────────┐        │
│  │   IQ Stream   │        │    Enable    │         │   Strobe     │        │
│  │   re_in       │        │    Signals   │         │   Control    │        │
│  │   im_in       │        │              │         │              │        │
│  └───┬───────┬───┘        └──────┬───────┘         └──────┬───────┘        │
│      │       │                   │                        │                │
│      │       │                   │                        │                │
│      │       └───────────────────┼────────────────────────┼────────┐       │
│      │                           │                        │        │       │
│      │                           ▼                        ▼        │       │
│      │                    ┌─────────────────────────────────────┐  │       │
│      │                    │          DDC (Optional)             │  │       │
│      │                    │                                     │  │       │
│      │                    │  ┌─────────┐     3x Clock Domain   │  │       │
│      │                    │  │ Mixer   │◄────────────────────┐ │  │       │
│      │                    │  │  (NCO)  │                     │ │  │       │
│      │                    │  └────┬────┘                     │ │  │       │
│      │                    │       │                          │ │  │       │
│      │                    │  ┌────▼──────────┐               │ │  │       │
│      │                    │  │ FIR Stage 1   │  ┌─────────┐  │ │  │       │
│      │                    │  │ (4 DSPs)      │  │ClkNx    │  │ │  │       │
│      │                    │  │ Decimate 2-128│  │Common   │  │ │  │       │
│      │                    │  └────┬──────────┘  │Edge     │  │ │  │       │
│      │                    │       │             │Generator│◄─┼─┼──┼───clk3x
│      │                    │  ┌────▼──────────┐  └─────────┘  │ │  │       │
│      │                    │  │ FIR Stage 2   │               │ │  │       │
│      │                    │  │ (2 DSPs)      │               │ │  │       │
│      │                    │  │ Decimate 1-64 │               │ │  │       │
│      │                    │  └────┬──────────┘               │ │  │       │
│      │                    │       │                          │ │  │       │
│      │                    │  ┌────▼──────────┐               │ │  │       │
│      │                    │  │ FIR Stage 3   │               │ │  │       │
│      │                    │  │ (4 DSPs)      │               │ │  │       │
│      │                    │  │ Decimate 2-128│               │ │  │       │
│      │                    │  └────┬──────────┘               │ │  │       │
│      │                    │       │                          │ │  │       │
│      │                    │  ┌────▼──────┐                   │ │  │       │
│      │                    │  │Output CDC │                   │ │  │       │
│      │                    │  └────┬──────┘                   │ │  │       │
│      │                    └───────┼──────────────────────────┘ │  │       │
│      │                            │                            │  │       │
│      │                   ddc_re ──┼──► Decimated IQ            │  │       │
│      │                   ddc_im ──┘                            │  │       │
│      │                                                         │  │       │
│      │       ┌─────────────────────────────────────────────────┘  │       │
│      │       │                                                    │       │
│      │       │ Spectrometer Input Mux                             │       │
│      │       │ (select raw IQ or DDC output)                      │       │
│      │       │                                                    │       │
│      │       ▼                                                    │       │
│      │  ┌────────────────────────────────┐                        │       │
│      │  │      FFT (4096-point)          │    2x Clock Domain     │       │
│      │  │      R2²SDF Architecture       │◄───────────────────────┼───clk2x
│      │  │                                │                        │       │
│      │  │  Window → Butterflies →        │                        │       │
│      │  │  Twiddles → Bit Reverse        │                        │       │
│      │  │                                │                        │       │
│      │  │  Input:  16-bit I/Q            │                        │       │
│      │  │  Output: 22-bit I/Q            │                        │       │
│      │  └────────┬───────────────────────┘                        │       │
│      │           │                                                │       │
│      │           │ FFT bins (4096 per frame)                      │       │
│      │           │                                                │       │
│      │      ┌────▼──────────────────────────────┐                 │       │
│      │      │   Spectrum Integrator             │                 │       │
│      │      │                                   │                 │       │
│      │      │  ┌──────────────────────┐         │                 │       │
│      │      │  │ IQ → Floating Point  │         │                 │       │
│      │      │  │ 22-bit → 18-bit + exp│         │                 │       │
│      │      │  └──────────┬───────────┘         │                 │       │
│      │      │             │                     │                 │       │
│      │      │  ┌──────────▼───────────┐         │                 │       │
│      │      │  │ Power Calculation    │         │                 │       │
│      │      │  │ |I|² + |Q|²          │         │                 │       │
│      │      │  └──────────┬───────────┘         │                 │       │
│      │      │             │                     │                 │       │
│      │      │  ┌──────────▼───────────┐         │                 │       │
│      │      │  │ Accumulate / Peak    │         │                 │       │
│      │      │  │ (Ping-Pong BRAMs)    │         │                 │       │
│      │      │  │                      │         │                 │       │
│      │      │  │ BRAM A │ BRAM B      │         │                 │       │
│      │      │  │ Write  │ Read        │         │                 │       │
│      │      │  └──────────┬───────────┘         │                 │       │
│      │      │             │ 64-bit words        │                 │       │
│      │      └─────────────┼─────────────────────┘                 │       │
│      │                    │                                       │       │
│      │                    │ done signal                           │       │
│      │                    │                                       │       │
│      │               ┌────▼──────────────┐                        │       │
│      │               │  DmaBRAMWrite     │                        │       │
│      │               │  (Ring Buffer)    │                        │       │
│      │               │                   │                        │       │
│      │               │  Read BRAM →      │────────────────────────┼───┐   │
│      │               │  Write to DDR     │   AXI3 Manager         │   │   │
│      │               │                   │                        │   │   │
│      │               │  32 buffers ×     │                        │   │   │
│      │               │  32 KiB each      │                        │   │   │
│      │               └───────────────────┘                        │   │   │
│      │                                                            │   │   │
│      │                                                            │   │   │
│      └───────────────────────────────────────┐                    │   │   │
│                                              │                    │   │   │
│                                              ▼                    │   │   │
│                                    ┌──────────────────┐           │   │   │
│                                    │   Recorder       │           │   │   │
│                                    │   (Streaming)    │           │   │   │
│                                    │                  │           │   │   │
│                                    │  ┌────────────┐  │           │   │   │
│                                    │  │ Packer     │  │           │   │   │
│                                    │  │ 16/12/8bit │  │           │   │   │
│                                    │  └──────┬─────┘  │           │   │   │
│                                    │         │        │           │   │   │
│                                    │  ┌──────▼─────┐  │           │   │   │
│                                    │  │Async FIFO  │  │           │   │   │
│                                    │  │(CDC to     │  │           │   │   │
│                                    │  │ AXI clk)   │  │           │   │   │
│                                    │  └──────┬─────┘  │           │   │   │
│                                    │         │        │           │   │   │
│                                    │  ┌──────▼──────┐ │           │   │   │
│                                    │  │DmaStream    │ │           │   │   │
│                                    │  │Write        │─┼───────────┼───┼─┐ │
│                                    │  └─────────────┘ │  AXI3     │   │ │ │
│                                    │                  │  Manager  │   │ │ │
│                                    └──────────────────┘           │   │ │ │
│                                                                   │   │ │ │
└───────────────────────────────────────────────────────────────────┼───┼─┼─┘
                                                                    │   │ │
                                                    To DDR via AXI  │   │ │
                                                    Interconnect    ▼   ▼ ▼
                                                                ┌──────────┐
                                                                │  DDR3    │
                                                                │  RAM     │
                                                                └──────────┘
```

## Memory Map and DMA Buffers

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    DDR3 Memory Map (512 MiB Total)                          │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  0x0000_0000  ┌───────────────────────────────────────────────┐            │
│               │                                               │            │
│               │  Linux Kernel, Filesystem, Heap               │            │
│               │  (~112 MiB)                                   │            │
│               │                                               │            │
│  0x0700_0000  ├───────────────────────────────────────────────┤            │
│               │  (Gap / Other allocations)                    │            │
│  0x0110_0000  ├───────────────────────────────────────────────┤            │
│               │                                               │            │
│               │  IQ RECORDING BUFFER                          │            │
│               │  (CMA Reserved Memory)                        │            │
│               │  400 MiB                                      │            │
│               │                                               │            │
│               │  Managed by:                                  │            │
│               │  - maia-sdr.ko (kernel module)                │            │
│               │  - /dev/recording_iq                          │            │
│               │  - mmap'd to userspace                        │            │
│               │                                               │            │
│               │  DMA writes sequentially:                     │            │
│               │  ┌─────────────────────────────────────┐      │            │
│               │  │ [Sample 0][Sample 1]...[Sample N]   │      │            │
│               │  └─────────────────────────────────────┘      │            │
│               │                                               │            │
│  0x1A00_0000  ├───────────────────────────────────────────────┤            │
│               │  (Gap)                                        │            │
│  0x1000_0000  ├───────────────────────────────────────────────┤            │
│               │                                               │            │
│               │  SPECTROMETER RING BUFFER                     │            │
│               │  (CMA Reserved Memory)                        │            │
│               │  1 MiB = 32 buffers × 32 KiB                  │            │
│               │                                               │            │
│               │  Managed by:                                  │            │
│               │  - maia-sdr.ko (kernel module)                │            │
│               │  - /dev/spectrometer_buffer                   │            │
│               │  - mmap'd to userspace                        │            │
│               │                                               │            │
│               │  Ring Buffer Layout:                          │            │
│               │  ┌──────────────────────────────────┐         │            │
│  0x1000_0000  │  │ Buffer 0  [32 KiB = 4096×u64]    │         │            │
│  0x1000_8000  │  │ Buffer 1  [32 KiB]               │         │            │
│  0x1001_0000  │  │ Buffer 2  [32 KiB]               │         │            │
│               │  │   ...                            │         │            │
│  0x100F_8000  │  │ Buffer 31 [32 KiB]               │         │            │
│               │  └──────────────────────────────────┘         │            │
│               │                                               │            │
│               │  Each u64 word format:                        │            │
│               │  ┌─────┬───┬──────┬───────────────┐           │            │
│               │  │ 0000│Exp│000000│   Mantissa    │           │            │
│               │  └─────┴───┴──────┴───────────────┘           │            │
│               │    8bit 3b  6bit      47 bit                  │            │
│               │                                               │            │
│  0x1010_0000  ├───────────────────────────────────────────────┤            │
│               │                                               │            │
│               │  (Unused / Future expansion)                  │            │
│               │                                               │            │
│  0x2000_0000  └───────────────────────────────────────────────┘            │
│               (End of 512 MiB)                                             │
└─────────────────────────────────────────────────────────────────────────────┘

                        Ring Buffer Operation
                        ═══════════════════════

    Time ──────────────────────────────────────────────────────►

    Buffer Index (last_buffer register increments each completion):

    ┌─────┬─────┬─────┬─────┬─────┬─────┬─────┬─────┬─────┬─────┐
    │  0  │  1  │  2  │  3  │  4  │ ... │ 29  │ 30  │ 31  │  0  │ (wraps)
    └─────┴─────┴─────┴─────┴─────┴─────┴─────┴─────┴─────┴─────┘
       ▲
       │ DMA writes here (FPGA)
       │
       └─ CPU reads here (after interrupt)
          Cache invalidated before read!

    Interrupt fires each time a buffer is complete.
    CPU has ~0.5 seconds (at 60 Hz) to read before overwritten.
```

## Cache Coherency and Data Flow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│              Cache Coherency Problem and Solution                           │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  THE PROBLEM:                                                               │
│  ═══════════                                                                │
│                                                                             │
│  FPGA Fabric ──(not coherent)──► ARM Cortex-A9                             │
│                                                                             │
│  When FPGA DMA writes to DDR:                                              │
│                                                                             │
│    FPGA                    DDR3 RAM              ARM CPU                    │
│    ┌─────┐                ┌────────┐            ┌──────────┐               │
│    │ DMA │───AXI Write───►│ Memory │            │  L1 D$   │               │
│    └─────┘                │ Updated│            │ (Stale!) │               │
│                           └────────┘            └──────────┘               │
│                                                       ▲                     │
│                                                       │                     │
│                                                  CPU reads                  │
│                                                  stale data!                │
│                                                                             │
│  THE SOLUTION:                                                              │
│  ═════════════                                                              │
│                                                                             │
│  1. FPGA writes to DDR                                                      │
│  2. FPGA asserts interrupt                                                  │
│  3. CPU receives interrupt                                                  │
│  4. CPU calls cache invalidation ioctl ──────────────────┐                 │
│  5. Kernel invalidates L1 and L2 caches                  │                 │
│  6. CPU reads fresh data from DDR                        │                 │
│                                                           │                 │
│  Code Flow:                                               │                 │
│  ══════════                                               │                 │
│                                                           │                 │
│  Rust (maia-httpd):                                       │                 │
│    self.buffer.cache_invalidate(num_buffer)?;            │                 │
│                    │                                      │                 │
│                    ▼                                      ▼                 │
│  ioctl(fd, IOCTL_CACHEINV, num_buffer);          ┌──────────────┐          │
│                    │                             │    Kernel    │          │
│                    ▼                             │              │          │
│  Kernel (maia-sdr.ko):                           │ ┌──────────┐ │          │
│    v7_dma_inv_range(vaddr, vaddr + size);        │ │ L1 Cache │ │          │
│    arm_cache_outer_inv_range(paddr, paddr+size); │ │ Invalidate│          │
│                                                   │ └──────────┘ │          │
│                                                   │              │          │
│  Assembly:                                        │ ┌──────────┐ │          │
│    DCIMVAC (Data Cache Invalidate by MVA)        │ │ L2 Cache │ │          │
│    (per cache line, virtual address)             │ │ Invalidate│          │
│                                                   │ └──────────┘ │          │
│                                                   └──────────────┘          │
│                                                                             │
│  Cache Line Walking:                                                        │
│  ══════════════════                                                         │
│                                                                             │
│  Buffer: [================================] 32 KiB                          │
│           ▲        ▲        ▲        ▲                                      │
│           │        │        │        │                                      │
│         Line 0   Line 1   Line 2   Line N                                  │
│         (32B)    (32B)    (32B)    (32B)                                   │
│                                                                             │
│  For each cache line (32 bytes on Cortex-A9):                              │
│    DCIMVAC r0  ; Invalidate cache line at address in r0                    │
│    ADD r0, #32 ; Move to next line                                         │
│    CMP r0, r1  ; Check if done                                             │
│    BLT loop    ; Continue if not                                           │
│                                                                             │
│  Why Virtual Addresses for L1?                                             │
│  L1 D-cache is PIPT (Physically Indexed, Physically Tagged) on Cortex-A9   │
│  but invalidation is done with virtual addresses (MVA = Modified Virtual   │
│  Address) which the MMU translates.                                        │
│                                                                             │
│  Why Physical Addresses for L2?                                            │
│  L2 cache (PL310) is physically addressed, so we use physical addresses    │
│  directly (mem_base_addr + offset).                                        │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

## WebSocket Streaming Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                   WebSocket Streaming Flow                                  │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Server Side (maia-httpd)                   Client Side (Browser)          │
│  ════════════════════════                   ═════════════════════          │
│                                                                             │
│  ┌─────────────────────────┐                                               │
│  │  Spectrometer Task      │                                               │
│  │  (async loop)           │                                               │
│  │                         │                                               │
│  │  loop {                 │                                               │
│  │    interrupt.wait()     │                                               │
│  │         │               │                                               │
│  │         ▼               │                                               │
│  │    Read FPGA buffer     │                                               │
│  │    (via mmap)           │                                               │
│  │         │               │                                               │
│  │         ▼               │                                               │
│  │    Convert u64→f32      │                                               │
│  │         │               │                                               │
│  │         ▼               │                                               │
│  │    Bytes (Arc)          │                                               │
│  │         │               │                                               │
│  │         ▼               │                                               │
│  │    sender.send()        │                                               │
│  │  }                      │                                               │
│  └────────┬────────────────┘                                               │
│           │                                                                │
│           ▼                                                                │
│  ┌──────────────────────────────────┐                                      │
│  │ broadcast::channel (capacity=64) │                                      │
│  │                                  │                                      │
│  │  [Msg 0] [Msg 1] ... [Msg 63]   │                                      │
│  │                                  │                                      │
│  │  If full, oldest messages        │                                      │
│  │  dropped (lagged clients)        │                                      │
│  └────────┬───────────┬─────────────┘                                      │
│           │           │                                                    │
│           │           └─────────────────┐                                  │
│           │                             │                                  │
│           ▼                             ▼                                  │
│  ┌─────────────────────┐      ┌─────────────────────┐                     │
│  │ WebSocket Handler 1 │      │ WebSocket Handler 2 │                     │
│  │ (Client A)          │      │ (Client B)          │                     │
│  │                     │      │                     │                     │
│  │  receiver.subscribe │      │  receiver.subscribe │                     │
│  │         │           │      │         │           │                     │
│  │         ▼           │      │         ▼           │                     │
│  │  BroadcastStream    │      │  BroadcastStream    │                     │
│  │         │           │      │         │           │                     │
│  │         ▼           │      │         ▼           │                     │
│  │  filter_map:        │      │  filter_map:        │                     │
│  │    Ok → Binary msg  │      │    Ok → Binary msg  │                     │
│  │    Lagged → None    │      │    Lagged → None    │                     │
│  │         │           │      │         │           │                     │
│  │         ▼           │      │         ▼           │                     │
│  │  ws_send.forward()  │      │  ws_send.forward()  │                     │
│  └────────┬────────────┘      └────────┬────────────┘                     │
│           │                            │                                  │
│           │ WebSocket                  │ WebSocket                        │
│           │ (Binary)                   │ (Binary)                         │
│           ▼                            ▼                                  │
│     ═══════════════════════════════════════                               │
│                    Network                                                │
│     ═══════════════════════════════════════                               │
│           │                            │                                  │
│           ▼                            ▼                                  │
│  ┌─────────────────────┐      ┌─────────────────────┐                     │
│  │  Browser Client A   │      │  Browser Client B   │                     │
│  │                     │      │                     │                     │
│  │  ws.onmessage =     │      │  ws.onmessage =     │                     │
│  │    (event) => {     │      │    (event) => {     │                     │
│  │      const data =   │      │      const data =   │                     │
│  │        Float32Array │      │        Float32Array │                     │
│  │        (event.data) │      │        (event.data) │                     │
│  │                     │      │                     │                     │
│  │      waterfall.     │      │      waterfall.     │                     │
│  │        put_spectrum │      │        put_spectrum │                     │
│  │        (data);      │      │        (data);      │                     │
│  │    }                │      │    }                │                     │
│  │         │           │      │         │           │                     │
│  │         ▼           │      │         ▼           │                     │
│  │  ┌───────────────┐  │      │  ┌───────────────┐  │                     │
│  │  │  Waterfall    │  │      │  │  Waterfall    │  │                     │
│  │  │               │  │      │  │               │  │                     │
│  │  │  log₁₀(power) │  │      │  │  log₁₀(power) │  │                     │
│  │  │      ▼        │  │      │  │      ▼        │  │                     │
│  │  │  R16F Texture │  │      │  │  R16F Texture │  │                     │
│  │  │      ▼        │  │      │  │      ▼        │  │                     │
│  │  │  WebGL2       │  │      │  │  WebGL2       │  │                     │
│  │  │  Fragment     │  │      │  │  Fragment     │  │                     │
│  │  │  Shader       │  │      │  │  Shader       │  │                     │
│  │  │      ▼        │  │      │  │      ▼        │  │                     │
│  │  │  Colormap     │  │      │  │  Colormap     │  │                     │
│  │  │  Lookup       │  │      │  │  Lookup       │  │                     │
│  │  │      ▼        │  │      │  │      ▼        │  │                     │
│  │  │  Display      │  │      │  │  Display      │  │                     │
│  │  └───────────────┘  │      │  └───────────────┘  │                     │
│  │   60 FPS (vsync)    │      │   60 FPS (vsync)    │                     │
│  └─────────────────────┘      └─────────────────────┘                     │
│                                                                             │
│  Bandwidth Calculation:                                                     │
│  ══════════════════════                                                     │
│                                                                             │
│  Spectrum size: 4096 bins × 4 bytes/bin = 16 KiB per message               │
│  Update rate: 10-1000 Hz (configurable via integration count)              │
│                                                                             │
│  At 60 Hz: 16 KiB × 60 = 960 KiB/s = 7.5 Mbps                              │
│  At 1000 Hz: 16 KiB × 1000 = 16 MB/s = 128 Mbps (max)                      │
│                                                                             │
│  Typical: 60 Hz for smooth waterfall, well within 100 Mbps Ethernet        │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

## DDC Filter Design Example

```
┌─────────────────────────────────────────────────────────────────────────────┐
│           DDC Filter Design: Decimation by 1280                             │
│           Input: 61.44 Msps → Output: 48 ksps                               │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Design Parameters:                                                         │
│  ══════════════════                                                         │
│    Decimation: 1280 = 32 × 20 × 2                                          │
│    Transition BW: 5% of output Nyquist (24 kHz) = 1.2 kHz                  │
│    Passband ripple: 0.01 (±0.09 dB)                                        │
│    Stopband atten: 60 dB                                                   │
│                                                                             │
│  ┌────────────────────────────────────────────────────────────────┐         │
│  │                    Stage 1: Decimation by 32                   │         │
│  ├────────────────────────────────────────────────────────────────┤         │
│  │                                                                │         │
│  │  Input rate: 61.44 Msps                                        │         │
│  │  Output rate: 1.92 Msps                                        │         │
│  │  Filter length: 128 taps                                       │         │
│  │  DSP usage: 4 DSP48E1 slices                                  │         │
│  │  Operations per input: 128/32 = 4                             │         │
│  │                                                                │         │
│  │  Frequency Response:                                           │         │
│  │    │                                                           │         │
│  │  1 │████████████                                               │         │
│  │    │            ╲                                              │         │
│  │0.5 │             ╲                                             │         │
│  │    │              ╲___________________________________         │         │
│  │  0 │──────────────────────────────────────────────────         │         │
│  │    0        24k  25.2k   1920k                   30.72M        │         │
│  │          passband│trans│stopband                               │         │
│  │                                                                │         │
│  │  Computational Cost: 4 mult/input                             │         │
│  └────────────────────────────────────────────────────────────────┘         │
│                                ↓                                            │
│  ┌────────────────────────────────────────────────────────────────┐         │
│  │                    Stage 2: Decimation by 20                   │         │
│  ├────────────────────────────────────────────────────────────────┤         │
│  │                                                                │         │
│  │  Input rate: 1.92 Msps                                         │         │
│  │  Output rate: 96 ksps                                          │         │
│  │  Filter length: 80 taps                                        │         │
│  │  DSP usage: 2 DSP48E1 slices                                  │         │
│  │  Operations per input: 80/20 = 4                              │         │
│  │                                                                │         │
│  │  Frequency Response:                                           │         │
│  │    │                                                           │         │
│  │  1 │████████                                                   │         │
│  │    │        ╲                                                  │         │
│  │0.5 │         ╲                                                 │         │
│  │    │          ╲___________________________________             │         │
│  │  0 │──────────────────────────────────────────────             │         │
│  │    0      24k 25.2k    96k                      960k           │         │
│  │         passband│trans│stopband                                │         │
│  │                                                                │         │
│  │  Computational Cost: 4/(32) = 0.125 mult/original input       │         │
│  └────────────────────────────────────────────────────────────────┘         │
│                                ↓                                            │
│  ┌────────────────────────────────────────────────────────────────┐         │
│  │                     Stage 3: Decimation by 2                   │         │
│  ├────────────────────────────────────────────────────────────────┤         │
│  │                                                                │         │
│  │  Input rate: 96 ksps                                           │         │
│  │  Output rate: 48 ksps                                          │         │
│  │  Filter length: 8 taps (simple!)                              │         │
│  │  DSP usage: 4 DSP48E1 slices                                  │         │
│  │  Operations per input: 8/2 = 4                                │         │
│  │                                                                │         │
│  │  Frequency Response:                                           │         │
│  │    │                                                           │         │
│  │  1 │████                                                       │         │
│  │    │    ╲                                                      │         │
│  │0.5 │     ╲                                                     │         │
│  │    │      ╲___________________________________                 │         │
│  │  0 │──────────────────────────────────────────                 │         │
│  │    0   24k 25.2k   48k                                         │         │
│  │      pass │trans│stop                                          │         │
│  │                                                                │         │
│  │  Computational Cost: 4/(32×20) = 0.00625 mult/original input  │         │
│  └────────────────────────────────────────────────────────────────┘         │
│                                                                             │
│  Total Computational Cost:                                                  │
│  ═════════════════════════                                                  │
│    4 + 0.125 + 0.00625 ≈ 4.13 multiplications per input sample             │
│                                                                             │
│  Compare to single-stage approach:                                          │
│    Would need ~8000 taps → 8000/1280 = 6.25 mult/input                     │
│    Plus: filter would be too long for FPGA BRAM!                           │
│                                                                             │
│  Cascade provides 34% reduction in computational cost,                      │
│  plus fits within FPGA resource constraints.                               │
│                                                                             │
│  Overall Frequency Response:                                                │
│  ═══════════════════════════                                                │
│                                                                             │
│   Magnitude                                                                 │
│      │                                                                      │
│    1 │██████                                                                │
│      │      ╲                                                               │
│  0.5 │       ╲                                                              │
│      │        ╲                                                             │
│      │         ╲________________________________________________            │
│    0 │──────────────────────────────────────────────────────────            │
│      0        24k   26.4k                                    30.72M         │
│           Passband │ Transition │      Stopband                            │
│                    │   Band     │                                          │
│      ±0.09 dB ripple  1.2 kHz     > 60 dB rejection                        │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Timing Diagram: Interrupt-Driven Flow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    Timing: Spectrometer Update Cycle                        │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  Assuming: 61.44 Msps, 4096-point FFT, 256 integrations → 17 ms period     │
│                                                                             │
│  Time (ms):  0    1    2    3    4   ...  15   16   17   18   19           │
│              ├────┴────┴────┴────┴────┴────┴────┴────┴────┴────┴─          │
│              │                                                              │
│  FPGA:       │                                                              │
│              │                                                              │
│  FFT Input   ████████████████████████████████████████████                  │
│  (256 FFTs)  │ 256 × 4096 samples @ 61.44 Msps                             │
│              │                                                              │
│  Integrator  │                                                              │
│  Computing   │    ████████████████████████████████████                     │
│              │    (accumulating in BRAM A)                                 │
│              │                                                              │
│  Ping-Pong   │ CPU reads BRAM B │ Swap │ CPU reads BRAM A                 │
│  BRAMs       │ (previous data)  │      │ (current data)                    │
│              │                                                              │
│  DMA Engine  │                         │ ███ (write to DDR)                │
│              │                         │ ~100 µs                           │
│              │                                                              │
│  Interrupt   │                                  ▲                           │
│  Signal      │                                  │                           │
│              │                                  └─ IRQ fires                │
│              │                                                              │
│  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─            │
│              │                                                              │
│  ARM CPU:    │                                                              │
│              │                                                              │
│  Interrupt   │ (waiting)                        ▲                           │
│  Handler     │                                  │                           │
│              │                                  └─ epoll returns            │
│              │                                                              │
│  Cache       │                                    █ (~10 µs)                │
│  Invalidate  │                                                              │
│              │                                                              │
│  Read Buffer │                                     ██ (~50 µs)              │
│  (mmap)      │                                     (4096 × 8 bytes)         │
│              │                                                              │
│  Convert     │                                       ███ (~100 µs)          │
│  u64→f32     │                                       (Rust overhead)        │
│              │                                                              │
│  broadcast   │                                          █ (~1 µs)           │
│  .send()     │                                          (Arc clone)         │
│              │                                                              │
│  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─            │
│              │                                                              │
│  WebSocket:  │                                                              │
│              │                                                              │
│  WS Handler  │ (waiting on receiver)                   ▲                   │
│              │                                          │                   │
│              │                                          └─ recv() returns   │
│              │                                                              │
│  Send Frame  │                                           ████ (~1 ms)      │
│              │                                           (16 KiB @ 100Mbps)│
│              │                                                              │
│  ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─            │
│              │                                                              │
│  Browser:    │                                                              │
│              │                                                              │
│  onmessage   │                                              ▲               │
│              │                                              │               │
│              │                                              └─ WS msg recv  │
│              │                                                              │
│  Parse +     │                                               ██ (~2 ms)    │
│  Render      │                                               (WebGL)       │
│              │                                                              │
│  Display     │                                                 ▼           │
│              │                                                 (vsync 60Hz)│
│              │                                                              │
│              ├────┴────┴────┴────┴────┴────┴────┴────┴────┴────┴─          │
│              0    1    2    3    4   ...  15   16   17   18   19           │
│                                                                             │
│  Total Latency: Interrupt to Display ≈ 3-4 ms                              │
│  Update Rate: 1 / 17 ms ≈ 59 Hz                                            │
│                                                                             │
│  Bottleneck: Integration time (user configurable)                          │
│              Faster integrations → smoother waterfall, noisier spectrum    │
│              Slower integrations → cleaner spectrum, choppier waterfall    │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

End of Diagrams Document

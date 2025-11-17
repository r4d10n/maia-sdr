# Maia SDR Register Quick Reference

## Register Map Summary

| Offset | Register Name          | Type | Key Fields                                    |
|--------|------------------------|------|-----------------------------------------------|
| 0x00   | product_id             | R    | Product ID (0x6169616d = 'maia')              |
| 0x04   | version                | R    | platform, major, minor, bugfix                |
| 0x08   | control                | RW   | sdr_reset                                     |
| 0x0C   | interrupts             | R    | spectrometer, recorder                        |
| 0x10   | recorder_control       | RW   | start, stop, mode, dropped_samples            |
| 0x14   | recorder_next_address  | R    | next_address                                  |
| 0x20   | spectrometer           | RW   | use_ddc_out, num_integrations, peak_detect    |
| 0x24   | ddc_coeff_addr         | RW   | coeff_waddr                                   |
| 0x28   | ddc_coeff              | RW   | coeff_wren, coeff_wdata                       |
| 0x2C   | ddc_decimation         | RW   | decimation1, decimation2, decimation3         |
| 0x30   | ddc_frequency          | RW   | frequency (NCO)                               |
| 0x34   | ddc_control            | RW   | operations, bypass, enable_input              |

## Common Configuration Tasks

### Read IP Core Version
```rust
let version = ip_core.version().read();
println\!("v{}.{}.{}",
    version.major().bits(),
    version.minor().bits(),
    version.bugfix().bits()
);
```

### Reset SDR Subsystem
```rust
// Assert reset
ip_core.control().modify(|_, w| w.sdr_reset().bit(true));

// Release reset
ip_core.control().modify(|_, w| w.sdr_reset().bit(false));
```

### Configure Spectrometer
```rust
// Use DDC output, 10 integrations, average mode
ip_core.spectrometer().modify(|_, w| unsafe {
    w.use_ddc_out().bit(true)
     .num_integrations().bits(10)
     .peak_detect().bit(false)
});
```

### Set DDC Frequency
```rust
// frequency_hz = 12500.0 Hz, sample_rate = 61.44e6 Hz
let nco = ((frequency_hz / sample_rate) * (1u64 << 28) as f64) as u32;
ip_core.ddc_frequency().modify(|_, w| unsafe {
    w.frequency().bits(nco)
});
```

### Write DDC Coefficient
```rust
let addr = 0;  // First coefficient
let coeff = 32767_i32;  // Max positive value

ip_core.ddc_coeff_addr().modify(|_, w| unsafe {
    w.coeff_waddr().bits(addr as u16)
});

ip_core.ddc_coeff().modify(|_, w| unsafe {
    w.coeff_wren().bit(true)
     .coeff_wdata().bits((coeff as u32) & 0x3FFFF)
});
```

### Start/Stop Recording
```rust
// Start
ip_core.recorder_control().modify(|_, w| {
    w.start().set_bit()
});

// Stop
ip_core.recorder_control().modify(|_, w| {
    w.stop().set_bit()
});

// Check next write address
let next_addr = ip_core.recorder_next_address().read().bits();
```

### Set Recording Mode
```rust
// 0 = 16-bit IQ, 1 = 12-bit IQ, 2 = 8-bit IQ
ip_core.recorder_control().modify(|_, w| unsafe {
    w.mode().bits(2)  // 8-bit mode
});
```

### Check Interrupts
```rust
let interrupts = ip_core.interrupts().read();
if interrupts.spectrometer().bit() {
    println\!("Spectrometer interrupt");
}
if interrupts.recorder().bit() {
    println\!("Recorder interrupt");
}
```

## API Endpoints Quick Reference

### GET Endpoints
```
GET /api                  - Full system state
GET /api/ad9361           - AD9361 configuration
GET /api/ddc/config       - DDC configuration (with FIR coefficients)
GET /api/spectrometer     - Spectrometer settings
GET /api/recorder         - Recorder state
GET /api/geolocation      - Device location
GET /api/time             - System time
```

### PATCH/PUT Endpoints
```
PATCH /api/ad9361         - Update AD9361 (sampling freq, gain, LO freq)
PATCH /api/ddc/config     - Update DDC frequency
PUT   /api/ddc/config     - Set complete DDC configuration
PUT   /api/ddc/design     - Design new DDC filters
PATCH /api/spectrometer   - Update spectrometer settings
PATCH /api/recorder       - Control recorder (start/stop/mode)
PUT   /api/geolocation    - Set device location
PATCH /api/time           - Set system time
```

## Common JSON Payloads

### Change RX Frequency
```json
PATCH /api/ad9361
{
  "rx_lo_frequency": 915000000
}
```

### Change DDC Offset
```json
PATCH /api/ddc/config
{
  "frequency": 12500.0
}
```

### Set Gain (Manual Mode)
```json
PATCH /api/ad9361
{
  "rx_gain_mode": "Manual",
  "rx_gain": 40.0
}
```

### Enable AGC
```json
PATCH /api/ad9361
{
  "rx_gain_mode": "FastAttack"
}
```

### Change Sample Rate
```json
PATCH /api/ad9361
{
  "sampling_frequency": 30720000
}
```

### Design DDC Filter
```json
PUT /api/ddc/design
{
  "frequency": 0.0,
  "decimation": 20,
  "transition_bandwidth": 0.05,
  "passband_ripple": 0.01,
  "stopband_attenuation_db": 60.0,
  "stopband_one_over_f": true
}
```

### Start Recording
```json
PATCH /api/recorder
{
  "state_change": "Start"
}
```

### Configure Spectrometer
```json
PATCH /api/spectrometer
{
  "input": "DDC",
  "number_integrations": 20,
  "mode": "Average"
}
```

## Bit Field Reference

### DDC Frequency NCO Calculation
```
nco_value = (frequency_Hz / sample_rate_Hz) × 2^28

Example:
  frequency = 12.5 kHz
  sample_rate = 61.44 MHz
  nco_value = (12500 / 61440000) × 268435456
           = 54,701 (0x0000D58D)
```

### DDC Decimation Factors
```
Total decimation = decimation1 × decimation2 × decimation3

Example for 1280x decimation:
  decimation1 = 32
  decimation2 = 20  
  decimation3 = 2
  bypass2 = 0 (enabled)
  bypass3 = 0 (enabled)
```

### Spectrometer Integration Time
```
Integration time = (FFT_size × num_integrations) / input_sample_rate

Example:
  FFT_size = 4096
  num_integrations = 10
  input_sample_rate = 61.44 MHz (or 3.072 MHz if DDC 20x)
  
  With AD9361 input:
    time = (4096 × 10) / 61440000 = 666.7 μs
  
  With DDC 20x:
    time = (4096 × 10) / 3072000 = 13.3 ms
```

## File Locations

**FPGA HDL:**
- Register definitions: `/maia-hdl/maia_hdl/maia_sdr.py`
- DDC module: `/maia-hdl/maia_hdl/ddc.py`
- Spectrometer: `/maia-hdl/maia_hdl/spectrometer.py`

**Software:**
- PAC (register access): `/maia-httpd/maia-pac/src/lib.rs`
- SVD file: `/maia-httpd/maia-pac/svd/maia-sdr.svd`
- FPGA driver: `/maia-httpd/src/fpga.rs`
- IIO driver: `/maia-httpd/src/iio.rs`
- API handlers: `/maia-httpd/src/httpd/*.rs`
- JSON schemas: `/maia-httpd/maia-json/src/lib.rs`
- UI: `/maia-wasm/src/ui.rs`

## Constants

```rust
// From maia-httpd/src/ddc.rs
const COEFFICIENT_BITS: usize = 18;
const MAX_DECIMATION: usize = 127;
const MAX_OPERATIONS: usize = 127;
const MAX_COEFFICIENTS_4DSP: usize = 512;
const MAX_COEFFICIENTS_2DSP: usize = 256;
const CLOCK_FREQUENCY: f64 = 122.88e6;  // 122.88 MHz

// NCO
const NCO_WIDTH: usize = 28;  // 28-bit phase accumulator

// Spectrometer
const FFT_SIZE: usize = 4096;
const NUM_SPECTROMETER_BUFFERS: usize = 8;
```

## Debug Tips

### Check if DDC is enabled
```rust
let enabled = ip_core.ddc_control().read().enable_input().bit();
```

### Read current spectrometer buffer
```rust
let last_buf = ip_core.spectrometer().read().last_buffer().bits();
```

### Monitor dropped samples
```rust
let dropped = ip_core.recorder_control().read().dropped_samples().bit();
if dropped {
    println\!("Warning: Recorder dropped samples\!");
}
```

### Verify product ID
```rust
let id = ip_core.product_id().read().bits();
assert_eq\!(id, 0x6169616d);  // 'maia' in ASCII
```

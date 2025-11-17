# Maia SDR Testing Guide

This comprehensive guide covers all aspects of testing in the Maia SDR project, including HDL simulation, Rust unit/integration tests, WASM testing, and CI/CD pipelines.

## Table of Contents

1. [Overview](#overview)
2. [HDL Testing with Cocotb](#hdl-testing-with-cocotb)
3. [Python Amaranth Tests](#python-amaranth-tests)
4. [Rust Unit and Integration Tests](#rust-unit-and-integration-tests)
5. [WASM Testing](#wasm-testing)
6. [CI/CD Testing Pipeline](#cicd-testing-pipeline)
7. [Writing Tests for New Features](#writing-tests-for-new-features)
8. [Testing Best Practices](#testing-best-practices)

---

## Overview

The Maia SDR project employs a multi-layered testing strategy:

- **HDL Layer**: Cocotb tests for Verilog/Amaranth modules
- **Python Layer**: Python unittest for pure Amaranth designs
- **Rust Layer**: Unit and integration tests for maia-httpd
- **WASM Layer**: Build verification and unit tests for maia-wasm
- **CI/CD**: Automated testing on push/PR via GitHub Actions

### Testing Philosophy

- **Model-based testing**: HDL modules include Python models for verification
- **Parametric testing**: Tests run with multiple configurations
- **Backpressure testing**: AXI bus tests include random ready/valid patterns
- **Continuous integration**: All tests run automatically on each commit

---

## HDL Testing with Cocotb

### Directory Structure

```
maia-hdl/
├── test/                  # Pure Amaranth tests (Python unittest)
│   ├── test_fft.py
│   ├── test_fir.py
│   ├── test_mixer.py
│   └── ...
└── test_cocotb/          # Mixed Amaranth/Verilog tests
    ├── Makefile          # Top-level test runner
    ├── axi.py            # AXI4 bus models
    ├── backpressure.py   # Backpressure generators
    ├── memory.py         # Memory simulation
    ├── dma/
    │   ├── Makefile
    │   ├── test_dma.py
    │   ├── verilog.py
    │   └── tb.v
    └── recorder/
        ├── Makefile
        ├── test_recorder.py
        ├── verilog.py
        └── tb.v
```

### Cocotb Test Anatomy

A typical cocotb test consists of:

1. **Verilog generator** (`verilog.py`): Converts Amaranth to Verilog
2. **Testbench** (`tb.v`): Verilog wrapper for the DUT
3. **Test file** (`test_*.py`): Cocotb test logic
4. **Makefile**: Build and run configuration

#### Example: DMA Test Structure

**verilog.py** - Generate Verilog from Amaranth:
```python
#!/usr/bin/env python3
from amaranth import *
from amaranth.back.verilog import convert
from maia_hdl.dma import DmaBRAMWrite

def main():
    with open('dut.v', 'w') as f:
        m = DmaBRAMWrite(0x08000000, 6, 12)
        f.write(convert(
            m, name='dut', ports=m.ports(), emit_src=False))

if __name__ == '__main__':
    main()
```

**test_dma.py** - Cocotb test:
```python
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.regression import TestFactory

from axi import AXI4Slave
from backpressure import RandomReady
from memory import Memory

class DmaBRAMWriteTB:
    def __init__(self, dut):
        self.memory = Memory(2 * 1024 * 1024)
        self.subordinate = AXI4Slave(dut, None, dut.clk, self.memory)
        self.backpressure = BitDriver(dut.WREADY, dut.clk)

async def run_test(dut, backpressure_inserter=None):
    # Start clock
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    
    # Reset
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    tb = DmaBRAMWriteTB(dut)
    dut.rst.value = 0
    
    # Optional backpressure
    if backpressure_inserter:
        tb.backpressure.start(backpressure_inserter())
    
    # Test logic here...
    # Verify memory contents
    assert tb.memory._data[:bytes_written] == expected

# Run with multiple configurations
factory = TestFactory(run_test)
factory.add_option('backpressure_inserter',
                   [None, RandomReady(), RandomReady(2, 2)])
factory.generate_tests()
```

**Makefile**:
```makefile
SIM ?= icarus
TOPLEVEL_LANG ?= verilog

DUT = dma
VERILOG_SOURCES += dut.v
VERILOG_SOURCES += tb.v
TOPLEVEL = tb
MODULE = test_$(DUT)

COMPILE_ARGS += -Wall

export PYTHONPATH := $(PWD)/../..:$(PWD)/..:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

.PHONY: dut.v
dut.v:
	python3 verilog.py
```

### Helper Modules

#### AXI Bus Models (`axi.py`)

```python
from axi import AXI4Slave

# Create AXI subordinate with memory backend
memory = Memory(size_bytes)
subordinate = AXI4Slave(dut, None, dut.clk, memory)
```

Features:
- Full AXI4 protocol support
- Automatic address/data handling
- Configurable endianness
- Read/write transactions

#### Backpressure Generator (`backpressure.py`)

```python
from backpressure import RandomReady

# No backpressure
None

# Random backpressure with default timing
RandomReady()

# Random backpressure with custom timing
RandomReady(max_on=32, max_off=32)
```

#### Memory Model (`memory.py`)

```python
from memory import Memory

memory = Memory(4096)  # 4KB memory
memory[0:4] = array.array('B', [0x01, 0x02, 0x03, 0x04])
data = memory[0:4]  # Read back
```

### Running Cocotb Tests

```bash
# Run all cocotb tests
cd maia-hdl/test_cocotb
make

# Run specific test
cd maia-hdl/test_cocotb/dma
make

# Check for failures
grep --include=results.xml -r -e failure .

# Clean test artifacts
make clean
```

### Debugging Cocotb Tests

```bash
# Enable VCD dump (add to test)
sim.run(vcd='dump.vcd')

# View waveforms with GTKWave
gtkwave dump.vcd

# Enable debug logging
COCOTB_LOG_LEVEL=DEBUG make
```

---

## Python Amaranth Tests

Pure Amaranth designs use Python's unittest framework with custom simulation helpers.

### Test Structure

```python
from amaranth import *
import numpy as np
import unittest

from maia_hdl.fft import FFT
from .amaranth_sim import AmaranthSim

class TestFFT(AmaranthSim):
    def setUp(self):
        self.width = 16
        self.order_log2 = 6
        self.fft_size = 2**self.order_log2
    
    def test_model_vs_numpy(self):
        # Create DUT
        self.dut = FFT(self.width, self.order_log2, radix=2)
        
        # Generate test data
        re_in = np.random.randint(-2**(self.width-1), 
                                   2**(self.width-1), 
                                   self.fft_size)
        im_in = np.random.randint(-2**(self.width-1), 
                                   2**(self.width-1), 
                                   self.fft_size)
        
        # Run model
        re_out, im_out = self.dut.model(re_in, im_in)
        
        # Compare with numpy FFT
        numpy_result = np.fft.fft(re_in + 1j * im_in)
        
        # Verify results
        np.testing.assert_allclose(re_out, numpy_result.real, rtol=1e-3)
        np.testing.assert_allclose(im_out, numpy_result.imag, rtol=1e-3)
    
    def test_simulation(self):
        self.dut = FFT(self.width, self.order_log2, radix=2)
        
        async def set_inputs(ctx):
            for j in range(len(inputs)):
                await ctx.tick()
                ctx.set(self.dut.clken, 1)
                ctx.set(self.dut.re_in, int(re_in[j]))
                ctx.set(self.dut.im_in, int(im_in[j]))
        
        async def read_outputs(ctx):
            await ctx.tick().repeat(self.dut.delay)
            for j in range(len(outputs)):
                await ctx.tick()
                re_out[j] = ctx.get(self.dut.re_out)
                im_out[j] = ctx.get(self.dut.im_out)
        
        # Run simulation
        self.simulate([set_inputs, read_outputs])

if __name__ == '__main__':
    unittest.main()
```

### AmaranthSim Helper

```python
# amaranth_sim.py
from amaranth.sim import Simulator
import unittest

class AmaranthSim(unittest.TestCase):
    def simulate(self, benches, *, vcd=None, named_clocks={}):
        sim = Simulator(self.dut)
        sim.add_clock(12e-9)  # Default clock
        
        # Add named clocks (e.g., for multi-clock designs)
        for domain, period in named_clocks.items():
            sim.add_clock(period, domain=domain, phase=6e-9)
        
        # Add testbenches
        if hasattr(benches, '__iter__'):
            for bench in benches:
                sim.add_testbench(bench)
        else:
            sim.add_testbench(benches)
        
        # Run simulation
        if vcd is None:
            sim.run()
        else:
            with sim.write_vcd(vcd):
                sim.run()
```

### Running Python Tests

```bash
# Run all Python tests
cd maia-hdl
python3 -m unittest -v

# Run specific test file
python3 -m unittest test.test_fft -v

# Run specific test case
python3 -m unittest test.test_fft.TestFFT.test_model_vs_numpy -v
```

---

## Rust Unit and Integration Tests

### maia-httpd Testing

The maia-httpd crate uses standard Rust testing with `cargo test`.

#### Unit Test Example

```rust
// src/sigmf.rs

#[cfg(test)]
mod test {
    use super::*;
    
    #[test]
    fn to_json() {
        let meta = Metadata {
            datatype: Datatype {
                field: Field::Complex,
                format: SampleFormat::I16(Endianness::Le),
            },
            sample_rate: 30.72e6,
            description: "Test SigMF dataset".to_string(),
            author: "Tester".to_string(),
            frequency: 2400e6,
            datetime: Utc.with_ymd_and_hms(2022, 11, 1, 0, 0, 0).unwrap(),
            geolocation: None,
        };
        
        let json = meta.to_json();
        let expected = r#"{
  "annotations": [],
  "captures": [
    {
      "core:datetime": "2022-11-01T00:00:00.000Z",
      "core:frequency": 2400000000.0,
      "core:sample_start": 0
    }
  ],
  "global": {
    "core:author": "Tester",
    "core:datatype": "ci16_le",
    ...
  }
}
"#;
        assert_eq!(json, expected);
    }
    
    #[test]
    fn validate_geolocation() {
        // Valid coordinates
        let result = GeoJsonPoint::from_lat_lon_alt(34.0, -107.6, 2120.0);
        assert!(result.is_ok());
        
        // Invalid latitude
        let result = GeoJsonPoint::from_lat_lon_alt(91.0, 0.0, None);
        assert!(result.is_err());
    }
}
```

#### Integration Test Example

```rust
// src/ddc.rs

#[cfg(test)]
mod test {
    use super::*;
    
    fn example_config() -> Config {
        Config {
            delta_f: 0.05,
            delta_p: 0.01,
            delta_s: 0.001,
            one_over_f: true,
        }
    }
    
    #[test]
    fn stages() {
        let config = example_config();
        let stages = stages_design(1280, 61.44e6, &config).unwrap();
        let stages_quant = stages.quantize();
        
        assert_eq!(stages_quant.fir1.decimation, 32);
        assert_eq!(stages_quant.fir2.unwrap().decimation, 20);
        assert_eq!(stages_quant.fir3.unwrap().decimation, 2);
    }
    
    #[test]
    fn pm_design_example() {
        let config = example_config();
        let estimate = pm_estimate(1.0, 0.1, 4, &config);
        assert_eq!(estimate, 54);
        
        let design = pm_design(1.0, 0.1, 4, &config, 57).unwrap();
        assert_eq!(design.impulse_response.len(), 57);
        assert!(design.weighted_error <= config.delta_p);
        
        // Design should fail with too few coefficients
        assert!(pm_design(1.0, 0.1, 4, &config, 56).is_err());
    }
}
```

### Running Rust Tests

```bash
# Run all tests
cd maia-httpd
cargo test --verbose

# Run specific test
cargo test sigmf::test::to_json

# Run with filtering
cargo test ddc

# Run tests for specific architecture
cargo test --target armv7-unknown-linux-gnueabihf

# Run with cross (for ARM)
cross test --target armv7-unknown-linux-gnueabihf

# Show test output
cargo test -- --nocapture

# Run tests in single thread (useful for debugging)
cargo test -- --test-threads=1
```

### Test Organization

```rust
// Place unit tests in the same file
#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_something() {
        // Test code
    }
}

// Use helper functions
#[cfg(test)]
mod test {
    fn setup_test_data() -> Vec<u8> {
        vec![1, 2, 3, 4]
    }
    
    #[test]
    fn test_with_helper() {
        let data = setup_test_data();
        assert_eq!(data.len(), 4);
    }
}
```

---

## WASM Testing

### maia-wasm Testing Strategy

WASM testing involves:
1. Build verification with wasm-pack
2. Unit tests compiled to native (not WASM)
3. Manual integration testing in browser

### Build Verification

```bash
cd maia-wasm

# Build for web target
wasm-pack build --target web

# Verify output
ls pkg/
# Expected: maia_wasm.js, maia_wasm_bg.wasm, etc.
```

### Unit Tests (Native)

```rust
// src/waterfall.rs

#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_waterfall_state() {
        let state = WaterfallState::new(1024, 512);
        assert_eq!(state.width(), 1024);
        assert_eq!(state.height(), 512);
    }
    
    #[test]
    fn test_colormap_conversion() {
        let color = inferno(0.5);
        assert_eq!(color.len(), 4); // RGBA
    }
}
```

```bash
# Run native tests (not WASM)
cd maia-wasm
cargo test --verbose
```

### WASM-specific Testing

Since wasm-bindgen tests require a browser environment, most WASM testing is done through:

1. **Build verification** (CI checks it compiles)
2. **Manual testing** in browser
3. **Visual regression testing** (manual)

```bash
# Serve the waterfall example locally
cd maia-wasm/waterfall-example
python3 -m http.server 8000

# Open http://localhost:8000 in browser
# Manually verify:
# - Waterfall renders correctly
# - UI interactions work
# - WebSocket connects
# - Performance is acceptable
```

---

## CI/CD Testing Pipeline

### GitHub Actions Workflows

The project uses separate workflows for each component:

#### maia-hdl Workflow

```yaml
# .github/workflows/maia-hdl.yml
name: 'maia-hdl'
on: [push, pull_request]

jobs:
  python-formatting:
    name: Check Python Formatting
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: Install pycodestyle
      run: pip install pycodestyle
    - name: Run pycodestyle
      run: pycodestyle --exclude maia-hdl/adi-hdl/ maia-hdl/
  
  python-tests:
    name: Python Tests
    runs-on: ubuntu-latest
    container:
      image: ghcr.io/maia-sdr/maia-sdr-devel:latest
      options: --user root
    steps:
    - uses: actions/checkout@v4
    - name: Run Python unittest
      run: |
        cd maia-hdl
        python3 -m unittest -v
  
  cocotb-tests:
    name: cocotb Tests
    runs-on: ubuntu-latest
    container:
      image: ghcr.io/maia-sdr/maia-sdr-devel:latest
      options: --user root
    steps:
    - uses: actions/checkout@v4
      with:
        submodules: true
    - name: Run cocotb Makefile
      run: |
        cd maia-hdl/test_cocotb
        export PATH=$PATH:/opt/oss-cad-suite/bin
        make
        test -z "$(grep --include=results.xml -r -e failure .)"
```

#### maia-httpd Workflow

```yaml
# .github/workflows/maia-httpd.yml
name: 'maia-httpd'
on: [push, pull_request]

env:
  CARGO_TERM_COLOR: always

jobs:
  armv7:
    name: Build and test (armv7)
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: Install cross
      run: cargo install cross
    - name: Install armv7 target
      run: rustup target add armv7-unknown-linux-gnueabihf
    - name: Format
      run: cargo fmt -- --check
      working-directory: maia-httpd
    - name: Clippy
      run: cross clippy --target armv7-unknown-linux-gnueabihf \
           --all-targets --all-features -- -D warnings
      working-directory: maia-httpd
    - name: Doc
      run: RUSTDOCFLAGS="-D warnings" cross doc \
           --target armv7-unknown-linux-gnueabihf
      working-directory: maia-httpd
    - name: Build
      run: cross build --verbose --target armv7-unknown-linux-gnueabihf
      working-directory: maia-httpd
    - name: Run tests
      run: cross test --verbose --target armv7-unknown-linux-gnueabihf
      working-directory: maia-httpd
  
  x86_64:
    name: Build and test (x86_64)
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: Format
      run: cargo fmt -- --check
      working-directory: maia-httpd
    - name: Clippy
      run: cargo clippy --all-targets --all-features -- -D warnings
      working-directory: maia-httpd
    - name: Doc
      run: RUSTDOCFLAGS="-D warnings" cargo doc
      working-directory: maia-httpd
    - name: Build
      run: cargo build --verbose
      working-directory: maia-httpd
    - name: Run tests
      run: cargo test --verbose
      working-directory: maia-httpd
```

#### maia-wasm Workflow

```yaml
# .github/workflows/maia-wasm.yml
name: 'maia-wasm'
on: [push, pull_request]

env:
  CARGO_TERM_COLOR: always

jobs:
  wasm:
    name: Build and test (wasm)
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: Format
      run: cargo fmt -- --check
      working-directory: maia-wasm
    - name: Clippy
      run: cargo clippy --all-targets --all-features -- -D warnings
      working-directory: maia-wasm
    - name: Doc
      run: cargo doc
      working-directory: maia-wasm
    - name: Install wasm32 target
      run: rustup target add wasm32-unknown-unknown
    - name: Install wasm-pack
      run: curl https://rustwasm.github.io/wasm-pack/installer/init.sh -sSf | sh
    - name: Build with wasm-pack
      run: wasm-pack build --target web
      working-directory: maia-wasm
  
  x86_64:
    name: Build and test (x86_64)
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: cargo test
      run: cargo test --verbose
      working-directory: maia-wasm
```

### Development Container

The project uses a custom Docker image for CI:

```dockerfile
# maia-sdr-devel Docker image includes:
# - Python 3
# - Amaranth HDL
# - cocotb
# - Icarus Verilog (iverilog)
# - Yosys
# - oss-cad-suite
```

---

## Writing Tests for New Features

### Adding HDL Module Tests

#### Step 1: Create Test Directory

```bash
cd maia-hdl/test_cocotb
mkdir my_module
cd my_module
```

#### Step 2: Create Verilog Generator

```python
# verilog.py
#!/usr/bin/env python3
from amaranth import *
from amaranth.back.verilog import convert
from maia_hdl.my_module import MyModule

def main():
    with open('dut.v', 'w') as f:
        m = MyModule(width=16)
        f.write(convert(
            m, name='dut', ports=m.ports(), emit_src=False))

if __name__ == '__main__':
    main()
```

#### Step 3: Create Testbench

```verilog
// tb.v
module tb (
    input wire clk,
    input wire rst,
    // Add DUT signals here
    input wire [15:0] data_in,
    output wire [15:0] data_out
);

    dut dut_inst (
        .clk(clk),
        .rst(rst),
        .data_in(data_in),
        .data_out(data_out)
    );

`ifdef COCOTB_SIM
    initial begin
        $dumpfile("dump.vcd");
        $dumpvars(0, dut_inst);
    end
`endif
endmodule
```

#### Step 4: Write Test

```python
# test_my_module.py
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.regression import TestFactory

@cocotb.test()
async def test_basic(dut):
    """Test basic functionality"""
    # Setup
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0
    
    # Test
    test_data = [1, 2, 3, 4, 5]
    for data in test_data:
        dut.data_in.value = data
        await RisingEdge(dut.clk)
        # Add assertions
        assert dut.data_out.value == expected_output(data)

async def run_test_parametric(dut, param1=None, param2=None):
    """Parametric test with options"""
    # Test code using param1, param2
    pass

# Generate multiple test cases
factory = TestFactory(run_test_parametric)
factory.add_option('param1', [1, 2, 4, 8])
factory.add_option('param2', ['A', 'B'])
factory.generate_tests()
```

#### Step 5: Create Makefile

```makefile
# Makefile
SIM ?= icarus
TOPLEVEL_LANG ?= verilog

DUT = my_module
VERILOG_SOURCES += dut.v
VERILOG_SOURCES += tb.v
TOPLEVEL = tb
MODULE = test_$(DUT)

COMPILE_ARGS += -Wall

export PYTHONPATH := $(PWD)/../..:$(PWD)/..:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

.PHONY: dut.v
dut.v:
	python3 verilog.py
```

#### Step 6: Run Test

```bash
cd maia-hdl/test_cocotb/my_module
make
```

### Adding Rust Tests

#### Unit Tests

```rust
// src/my_feature.rs

pub fn process_data(input: &[u8]) -> Vec<u8> {
    // Implementation
    input.iter().map(|x| x * 2).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_process_data() {
        let input = vec![1, 2, 3];
        let output = process_data(&input);
        assert_eq!(output, vec![2, 4, 6]);
    }
    
    #[test]
    fn test_empty_input() {
        let output = process_data(&[]);
        assert_eq!(output, vec![]);
    }
    
    #[test]
    #[should_panic(expected = "invalid input")]
    fn test_invalid_input() {
        // Test that should panic
        panic!("invalid input");
    }
}
```

#### Integration Tests

```rust
// tests/integration_test.rs (in tests/ directory)

use maia_httpd::my_feature;

#[test]
fn test_end_to_end() {
    // Setup
    let config = my_feature::Config::new();
    
    // Execute
    let result = my_feature::run(config);
    
    // Verify
    assert!(result.is_ok());
}
```

### Adding WASM Tests

```rust
// src/my_wasm_feature.rs

#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_native_only() {
        // This test runs on native, not WASM
        let result = my_function();
        assert_eq!(result, expected);
    }
}

// For browser tests, use wasm-bindgen-test
#[cfg(target_arch = "wasm32")]
#[cfg(test)]
mod wasm_tests {
    use super::*;
    use wasm_bindgen_test::*;
    
    #[wasm_bindgen_test]
    fn test_in_browser() {
        // This test can run in a browser
        assert_eq!(2 + 2, 4);
    }
}
```

---

## Testing Best Practices

### General Principles

1. **Test at the right level**: Unit tests for logic, integration tests for interactions
2. **Use descriptive test names**: `test_fir_decimation_factor_4` not `test_fir_1`
3. **Test edge cases**: Empty inputs, maximum values, boundary conditions
4. **Make tests deterministic**: Use fixed seeds for random data
5. **Keep tests fast**: Mock slow operations, use small datasets

### HDL Testing

1. **Use model-based testing**: Implement Python models for verification
2. **Test with backpressure**: Use `RandomReady()` to test AXI interfaces
3. **Verify timing**: Check that pipelines have correct delays
4. **Test corner cases**: Reset conditions, buffer boundaries, wrapping
5. **Use parametric tests**: Test multiple configurations automatically

Example:
```python
# Good: Parametric test
factory = TestFactory(run_test)
factory.add_option('decimation', [2, 4, 8, 16])
factory.add_option('width', [8, 12, 16])
factory.generate_tests()

# Bad: Hardcoded single configuration
async def test_fixed_config(dut):
    # Only tests one configuration
    pass
```

### Rust Testing

1. **Use `#[cfg(test)]`**: Keep test code separate
2. **Test public API**: Don't test private implementation details
3. **Use assert macros**: `assert_eq!`, `assert!`, `assert_matches!`
4. **Test error cases**: Use `Result` and `#[should_panic]`
5. **Use property-based testing**: Consider `proptest` for complex logic

Example:
```rust
// Good: Test public API
#[test]
fn test_create_metadata() {
    let meta = Metadata::new(datatype, 1e6, 100e6);
    assert_eq!(meta.sample_rate(), 1e6);
}

// Bad: Test implementation details
#[test]
fn test_internal_buffer_size() {
    let internal = meta._internal_buffer.len();  // Testing private field
    assert_eq!(internal, 1024);
}
```

### Test Coverage

```bash
# Rust: Use cargo-tarpaulin for coverage
cargo install cargo-tarpaulin
cargo tarpaulin --out Html

# Python: Use coverage.py
pip install coverage
coverage run -m unittest
coverage report
coverage html
```

### Continuous Integration

1. **Run tests on every commit**: Catch issues early
2. **Test multiple platforms**: x86_64 and ARM for Rust
3. **Enforce code quality**: Use clippy, rustfmt, pycodestyle
4. **Fail fast**: Stop on first test failure in CI
5. **Cache dependencies**: Speed up CI builds

### Documentation Testing

```rust
/// Multiplies two numbers
///
/// # Examples
///
/// ```
/// use maia_httpd::math::multiply;
/// assert_eq!(multiply(2, 3), 6);
/// ```
pub fn multiply(a: i32, b: i32) -> i32 {
    a * b
}
```

Run with:
```bash
cargo test --doc
```

---

## Troubleshooting

### Cocotb Test Failures

**Issue**: Test hangs indefinitely
```python
# Solution: Add timeout
@cocotb.test(timeout_time=1000, timeout_unit='ns')
async def test_with_timeout(dut):
    # Test code
```

**Issue**: VCD file not generated
```python
# Solution: Check COCOTB_SIM is defined
`ifdef COCOTB_SIM
    initial begin
        $dumpfile("dump.vcd");
        $dumpvars(0, dut);
    end
`endif
```

**Issue**: Python module not found
```bash
# Solution: Check PYTHONPATH in Makefile
export PYTHONPATH := $(PWD)/../..:$(PYTHONPATH)
```

### Rust Test Issues

**Issue**: Tests pass individually but fail together
```bash
# Solution: Run sequentially
cargo test -- --test-threads=1
```

**Issue**: ARM cross-compilation fails
```bash
# Solution: Use cross instead of cargo
cross test --target armv7-unknown-linux-gnueabihf
```

**Issue**: Test output not visible
```bash
# Solution: Use nocapture
cargo test -- --nocapture --test-threads=1
```

### CI/CD Issues

**Issue**: Tests pass locally but fail in CI
- Check Docker container environment
- Verify PATH includes required tools
- Check file permissions

**Issue**: Slow CI builds
- Enable caching for cargo, pip
- Run tests in parallel where possible
- Use smaller test datasets

---

## Summary

The Maia SDR testing infrastructure provides comprehensive coverage:

- **HDL**: Cocotb + Amaranth simulation for hardware verification
- **Rust**: Unit/integration tests with cargo
- **WASM**: Build verification + native unit tests
- **CI/CD**: Automated testing on all platforms

When adding new features:
1. Write tests first (TDD)
2. Test edge cases and error conditions
3. Use parametric testing for configuration variants
4. Ensure tests run in CI
5. Document test requirements

For questions or issues, see:
- Cocotb documentation: https://docs.cocotb.org/
- Amaranth documentation: https://amaranth-lang.org/docs/
- Rust testing guide: https://doc.rust-lang.org/book/ch11-00-testing.html

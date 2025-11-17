# Maia SDR Testing Quick Reference

Quick commands and examples for testing various components of Maia SDR.

## Quick Commands

### HDL Testing

```bash
# Run all Python tests
cd maia-hdl && python3 -m unittest -v

# Run all cocotb tests
cd maia-hdl/test_cocotb && make

# Run specific cocotb test
cd maia-hdl/test_cocotb/dma && make

# Check for test failures
cd maia-hdl/test_cocotb && grep --include=results.xml -r -e failure .

# Clean test artifacts
cd maia-hdl/test_cocotb && make clean
```

### Rust Testing

```bash
# maia-httpd tests (x86_64)
cd maia-httpd
cargo fmt -- --check              # Check formatting
cargo clippy -- -D warnings       # Linting
cargo test --verbose              # Run tests
cargo test -- --nocapture         # Show output

# maia-httpd tests (ARM cross-compile)
cd maia-httpd
cross test --target armv7-unknown-linux-gnueabihf
```

### WASM Testing

```bash
# maia-wasm build verification
cd maia-wasm
cargo fmt -- --check
cargo clippy -- -D warnings
cargo test --verbose              # Native tests
wasm-pack build --target web     # Build WASM

# Serve example for manual testing
cd maia-wasm/waterfall-example
python3 -m http.server 8000
# Open http://localhost:8000
```

## Test File Templates

### Cocotb Test Template

```python
# test_my_module.py
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb.regression import TestFactory

async def run_test(dut, param=None):
    # Setup clock and reset
    cocotb.start_soon(Clock(dut.clk, 10, units='ns').start())
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0
    
    # Test logic
    for i in range(100):
        dut.input_signal.value = i
        await RisingEdge(dut.clk)
        assert dut.output_signal.value == expected(i)

# Generate parametric tests
factory = TestFactory(run_test)
factory.add_option('param', [1, 2, 4, 8])
factory.generate_tests()
```

### Amaranth Test Template

```python
# test/test_my_module.py
from amaranth import *
import numpy as np
import unittest
from maia_hdl.my_module import MyModule
from .amaranth_sim import AmaranthSim

class TestMyModule(AmaranthSim):
    def test_basic(self):
        self.dut = MyModule(width=16)
        
        async def testbench(ctx):
            for i in range(100):
                await ctx.tick()
                ctx.set(self.dut.input, i)
                output = ctx.get(self.dut.output)
                assert output == expected(i)
        
        self.simulate(testbench)

if __name__ == '__main__':
    unittest.main()
```

### Rust Unit Test Template

```rust
// src/my_module.rs

pub fn my_function(input: &[u8]) -> Result<Vec<u8>> {
    // Implementation
    Ok(input.to_vec())
}

#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_basic() {
        let input = vec![1, 2, 3];
        let result = my_function(&input).unwrap();
        assert_eq!(result, vec![1, 2, 3]);
    }
    
    #[test]
    fn test_empty_input() {
        let result = my_function(&[]).unwrap();
        assert_eq!(result, vec![]);
    }
    
    #[test]
    fn test_error_case() {
        let result = my_function_that_fails();
        assert!(result.is_err());
    }
}
```

## Common Test Patterns

### AXI Bus Testing with Backpressure

```python
from axi import AXI4Slave
from backpressure import RandomReady
from memory import Memory

class MyTB:
    def __init__(self, dut):
        self.memory = Memory(4096)
        self.axi = AXI4Slave(dut, None, dut.clk, self.memory)
        self.backpressure = BitDriver(dut.WREADY, dut.clk)

async def run_test(dut, backpressure_inserter=None):
    tb = MyTB(dut)
    if backpressure_inserter:
        tb.backpressure.start(backpressure_inserter())
    
    # Test logic...

factory = TestFactory(run_test)
factory.add_option('backpressure_inserter',
                   [None, RandomReady(), RandomReady(2, 2)])
factory.generate_tests()
```

### Model-Based Verification

```python
class TestFFT(AmaranthSim):
    def test_model_vs_numpy(self):
        self.dut = FFT(width=16, order_log2=6, radix=2)
        
        # Generate test data
        re_in = np.random.randint(-2**15, 2**15, 64)
        im_in = np.random.randint(-2**15, 2**15, 64)
        
        # Run hardware model
        re_out, im_out = self.dut.model(re_in, im_in)
        
        # Compare with reference (numpy)
        numpy_fft = np.fft.fft(re_in + 1j * im_in)
        
        # Allow small numerical error
        np.testing.assert_allclose(
            re_out, numpy_fft.real, rtol=1e-3)
```

### Parametric Rust Tests

```rust
#[cfg(test)]
mod tests {
    use super::*;
    
    #[test]
    fn test_multiple_decimations() {
        for decimation in &[2, 4, 8, 16, 32] {
            let config = Config::new(*decimation);
            let result = process(config);
            assert!(result.is_ok());
        }
    }
    
    // Or use rstest for more advanced parametric testing
    // #[rstest]
    // #[case(2)]
    // #[case(4)]
    // #[case(8)]
    // fn test_decimation(#[case] decimation: u32) {
    //     // Test logic
    // }
}
```

## CI/CD Workflow Structure

### maia-hdl CI

```yaml
jobs:
  python-tests:
    runs-on: ubuntu-latest
    container:
      image: ghcr.io/maia-sdr/maia-sdr-devel:latest
    steps:
      - uses: actions/checkout@v4
      - run: cd maia-hdl && python3 -m unittest -v
  
  cocotb-tests:
    runs-on: ubuntu-latest
    container:
      image: ghcr.io/maia-sdr/maia-sdr-devel:latest
    steps:
      - uses: actions/checkout@v4
        with:
          submodules: true
      - run: |
          cd maia-hdl/test_cocotb
          export PATH=$PATH:/opt/oss-cad-suite/bin
          make
          test -z "$(grep --include=results.xml -r -e failure .)"
```

### maia-httpd CI

```yaml
jobs:
  x86_64:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: cargo fmt -- --check
      - run: cargo clippy -- -D warnings
      - run: cargo test --verbose
  
  armv7:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: cargo install cross
      - run: cross test --target armv7-unknown-linux-gnueabihf
```

## Debugging Tips

### View cocotb waveforms

```bash
cd maia-hdl/test_cocotb/my_test
make
gtkwave dump.vcd
```

### Enable cocotb debug logging

```bash
COCOTB_LOG_LEVEL=DEBUG make
```

### Show Rust test output

```bash
cargo test -- --nocapture --test-threads=1
```

### Run single Rust test

```bash
cargo test specific_test_name -- --exact
```

### Profile Rust tests

```bash
cargo test --release
cargo flamegraph --test test_name
```

## Common Issues

### Issue: Cocotb test hangs

**Solution**: Add timeout
```python
@cocotb.test(timeout_time=1000, timeout_unit='ns')
async def my_test(dut):
    # Test code
```

### Issue: "module not found" in cocotb

**Solution**: Check Makefile PYTHONPATH
```makefile
export PYTHONPATH := $(PWD)/../..:$(PYTHONPATH)
```

### Issue: Rust tests interfere with each other

**Solution**: Run sequentially
```bash
cargo test -- --test-threads=1
```

### Issue: ARM cross-compile fails

**Solution**: Use cross tool
```bash
cargo install cross
cross test --target armv7-unknown-linux-gnueabihf
```

## Test Coverage

### Rust Coverage

```bash
# Install tarpaulin
cargo install cargo-tarpaulin

# Generate coverage report
cargo tarpaulin --out Html
open tarpaulin-report.html
```

### Python Coverage

```bash
pip install coverage
coverage run -m unittest discover
coverage report
coverage html
```

## File Locations

```
maia-sdr/
├── maia-hdl/
│   ├── test/                         # Pure Amaranth tests
│   │   ├── test_fft.py
│   │   ├── test_fir.py
│   │   └── amaranth_sim.py
│   └── test_cocotb/                  # Cocotb tests
│       ├── Makefile
│       ├── axi.py
│       ├── backpressure.py
│       ├── memory.py
│       └── */test_*.py
├── maia-httpd/
│   ├── src/**/*.rs                   # Unit tests in #[cfg(test)]
│   └── tests/**/*.rs                 # Integration tests
├── maia-wasm/
│   └── src/**/*.rs                   # Unit tests in #[cfg(test)]
└── .github/workflows/
    ├── maia-hdl.yml
    ├── maia-httpd.yml
    └── maia-wasm.yml
```

## Resources

- Full Testing Guide: [docs/testing-guide.md](testing-guide.md)
- Cocotb Documentation: https://docs.cocotb.org/
- Amaranth Documentation: https://amaranth-lang.org/docs/
- Rust Testing: https://doc.rust-lang.org/book/ch11-00-testing.html
- wasm-bindgen Testing: https://rustwasm.github.io/wasm-bindgen/wasm-bindgen-test/

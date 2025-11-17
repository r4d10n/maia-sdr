# Maia SDR Build Systems Documentation

This document provides comprehensive documentation for all build systems used across the Maia SDR project components.

## Table of Contents

1. [Overview](#overview)
2. [FPGA HDL Build System](#fpga-hdl-build-system)
3. [Rust Components Build](#rust-components-build)
4. [WASM Frontend Build](#wasm-frontend-build)
5. [Kernel Module Build](#kernel-module-build)
6. [CI/CD Pipeline](#cicd-pipeline)
7. [Cross-Compilation for ARM](#cross-compilation-for-arm)
8. [Development Environment Setup](#development-environment-setup)

---

## Overview

The Maia SDR project consists of multiple components with different build systems:

- **maia-hdl**: Python/Amaranth → Verilog → Vivado IP cores and bitstreams
- **maia-httpd**: Rust application with ARM cross-compilation support
- **maia-wasm**: Rust → WebAssembly frontend
- **maia-kmod**: Linux kernel module
- **maia-pac**: Auto-generated Rust PAC from SVD files
- **maia-json**: Shared Rust JSON API library

### Build System Technologies

- **Amaranth HDL**: Python-based hardware description language
- **Vivado**: Xilinx FPGA toolchain (Tcl-based)
- **Cargo**: Rust build system and package manager
- **wasm-pack**: WebAssembly build tool for Rust
- **cross**: Docker-based cross-compilation tool
- **Make**: Build orchestration for HDL and kernel module
- **GitHub Actions**: CI/CD automation

---

## FPGA HDL Build System

### Architecture

The FPGA build system converts Amaranth HDL (Python) to Verilog, then packages it as Vivado IP cores and generates complete FPGA projects.

```
Amaranth HDL (Python) → Verilog → Vivado IP Core → Vivado Project → Bitstream
```

### Directory Structure

```
maia-hdl/
├── maia_hdl/           # Python package with Amaranth modules
│   ├── maia_sdr.py     # Top-level IP core
│   ├── ddc.py          # Digital Down Converter
│   ├── spectrometer.py # Spectrometer module
│   ├── recorder.py     # IQ recorder
│   └── ...             # Other HDL modules
├── ip/                 # IP core generation
│   └── maia-sdr/       # Maia SDR IP core
│       ├── Makefile    # Build IP cores
│       └── package_ip.tcl  # Vivado IP packaging script
├── projects/           # Complete FPGA projects
│   ├── pluto/          # ADALM Pluto project
│   ├── pluto_iio/      # Pluto with IIO support
│   ├── plutoplus/      # Pluto+ project
│   └── plutoplus_iio/  # Pluto+ with IIO
├── test/               # Pure Amaranth tests (unittest)
└── test_cocotb/        # Mixed Amaranth/Verilog tests (cocotb)
```

### Amaranth to Verilog Conversion

Each Amaranth module can be converted to Verilog independently:

```python
# Example: maia_hdl/maia_sdr.py main function
def main():
    args = parse_args()
    config = getattr(configs, args.config)()
    top = MaiaSDR(config)
    platform = PlutoPlatform()
    with open(args.output_file, 'w') as f:
        f.write(amaranth.back.verilog.convert(
            top, platform=platform, ports=top.ports()))
```

### Building IP Cores

IP cores are built from `maia-hdl/ip/` directory:

```bash
cd maia-hdl/ip
make  # Build all IP cores
```

Or for a specific IP core:

```bash
cd maia-hdl/ip/maia-sdr
make  # Build Maia SDR IP core with all configs
```

#### IP Core Build Process (maia-hdl/ip/maia-sdr/Makefile)

```makefile
VIVADO := vivado -mode batch -source
IP_CORE_VERSION := $(shell PYTHONPATH="../../:${PYTHONPATH}" python3 -m maia_hdl.maia_sdr_version)

configs = default maia_iio

all: $(configs)

$(configs):
	mkdir -p $@
	# Generate Verilog from Amaranth
	PYTHONPATH="../../:${PYTHONPATH}" python3 -m maia_hdl.maia_sdr --config $@ $@/maia_sdr.v
	# Package as Vivado IP core
	cd $@ && IP_CORE_VERSION=$(IP_CORE_VERSION) MAIA_SDR_CONFIG=$@ $(VIVADO) ../package_ip.tcl
```

**Build Steps:**
1. Create configuration directory
2. Run Amaranth module as Python script to generate Verilog
3. Execute Vivado in batch mode with packaging TCL script
4. Create IP core with proper interfaces and metadata

#### IP Core Packaging (package_ip.tcl)

The TCL script:
- Creates Vivado project
- Adds generated Verilog files
- Defines IP core metadata (vendor, version, description)
- Configures clock interfaces (sampling_clk, clk, clk2x, clk3x, s_axi_lite_clk)
- Configures AXI4-Lite slave interface (s_axi_lite)
- Configures AXI4 master interfaces (m_axi_spectrometer, m_axi_recorder)
- Configures interrupt interface
- Associates interfaces with appropriate clocks

### Building Complete FPGA Projects

Projects are built from `maia-hdl/projects/` directory:

```bash
cd maia-hdl/projects/pluto
make  # Build complete Pluto project
```

#### Project Build Process

Each project includes:
- **Makefile**: Project-specific dependencies
- **system_project.tcl**: Creates Vivado project
- **system_bd.tcl**: Creates block diagram
- **system_top.v**: Top-level Verilog wrapper
- **system_constr.xdc**: Timing and pin constraints

Example project Makefile (projects/pluto/Makefile):
```makefile
PROJECT_NAME := pluto

M_DEPS += ../../adi-hdl/library/common/ad_iobuf.v
M_DEPS += ../../adi-hdl/library/axi_ad9361/axi_ad9361_delay.tcl
M_DEPS += ip_cores

LIB_DEPS += axi_ad9361

include ../../adi-hdl/projects/scripts/project-xilinx.mk

ip_cores:
	$(MAKE) -C ../../ip
```

**Build Steps:**
1. Build required IP cores
2. Source ADI HDL scripts
3. Create Vivado project with adi_project_create
4. Add project files
5. Create block diagram (system_bd.tcl)
6. Run synthesis
7. Run place and route
8. Generate bitstream

### SVD Generation for PAC

The IP core register map is exported to SVD (System View Description) format:

```bash
cd maia-hdl
python3 generate_maia_sdr_svd.py
```

This generates `maia-sdr.svd` which is used to create the Rust PAC (Peripheral Access Crate).

### Testing

#### Pure Amaranth Tests

Using Python's unittest framework:

```bash
cd maia-hdl
python3 -m unittest        # Run all tests
python3 -m unittest -v     # Verbose output
```

Test files are in `maia-hdl/test/test_*.py`.

#### Cocotb Tests (Mixed Amaranth/Verilog)

Using cocotb for simulation-based testing:

```bash
cd maia-hdl/test_cocotb
make                       # Run all cocotb tests

# Check for failures
grep --include=results.xml -r -e failure .
```

Each test directory contains:
- **Makefile**: Test configuration
- **verilog.py**: Generates Verilog from Amaranth
- **test_*.py**: Python test using cocotb
- **tb.v**: Testbench wrapper (optional)

Example cocotb Makefile:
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

### Requirements

- **Python 3.9+** with Amaranth HDL
- **Vivado** (version determined by ADI HDL submodule)
- **yosys** (for Verilog generation)
- **Icarus Verilog** (for cocotb tests)
- **cocotb** (for mixed tests)

All requirements except Vivado are included in the `maia-sdr-devel` Docker image.

---

## Rust Components Build

### Overview

Maia SDR has three main Rust components:
1. **maia-httpd**: HTTP server running on Zynq ARM CPU
2. **maia-pac**: Peripheral Access Crate (auto-generated)
3. **maia-json**: Shared JSON API types

### Directory Structure

```
maia-httpd/
├── Cargo.toml          # Main crate configuration
├── Cross.toml          # Cross-compilation configuration
├── .cargo/
│   └── config.toml     # Target-specific rustflags
├── src/                # Main application source
├── maia-pac/           # Peripheral Access Crate
│   ├── Cargo.toml
│   ├── justfile        # Code generation script
│   └── svd/
│       └── maia-sdr.svd
└── maia-json/          # Shared JSON types
    ├── Cargo.toml
    └── src/
```

### Building maia-httpd

#### Native Build (x86_64)

```bash
cd maia-httpd
cargo build             # Debug build
cargo build --release   # Release build
cargo test              # Run tests
```

#### ARM Cross-Compilation

See [Cross-Compilation for ARM](#cross-compilation-for-arm) section.

#### Cargo.toml Configuration

Key features:
- **Edition 2024**: Latest Rust edition
- **LTO enabled**: Link-time optimization for smaller binaries
- **Strip symbols**: Removes debug symbols in release
- **uclibc feature**: Optional support for uclibc toolchain

```toml
[package]
name = "maia-httpd"
version = "0.6.1"
edition = "2024"

[features]
default = []
uclibc = []

[profile.release]
codegen-units = 1
lto = true
strip = "symbols"
```

#### Key Dependencies

- **axum**: Web framework
- **tokio**: Async runtime
- **maia-pac**: Hardware register access
- **maia-json**: API types
- **aws-lc-rs**: TLS with bindgen for cross-compilation

### Building maia-pac

The Peripheral Access Crate is auto-generated from SVD files using svd2rust.

#### Prerequisites

```bash
cargo install svd2rust
cargo install form
cargo install just
```

#### Generation Process

```bash
cd maia-httpd/maia-pac

# 1. Generate SVD from Amaranth HDL (if updated)
cd ../../../maia-hdl
python3 generate_maia_sdr_svd.py
cp maia-sdr.svd ../maia-httpd/maia-pac/svd/

# 2. Generate Rust code from SVD
cd ../maia-httpd/maia-pac
just  # Runs: svd2rust + cargo fmt
```

The justfile contains:
```makefile
# generate code from svd
default:
    svd2rust --edition 2024 --target none -i svd/maia-sdr.svd -o src/
    cargo fmt
```

**Generated files:**
- `src/lib.rs`: PAC library
- Register access types and methods
- Type-safe peripheral interfaces

### Building maia-json

Shared library for JSON API types:

```bash
cd maia-httpd/maia-json
cargo build
cargo test
```

This crate is used by both maia-httpd and maia-wasm for consistent API types.

---

## WASM Frontend Build

### Overview

The maia-wasm crate compiles to WebAssembly and provides the web UI with WebGL2 waterfall rendering.

### Directory Structure

```
maia-wasm/
├── Cargo.toml          # WASM crate configuration
├── src/
│   ├── lib.rs          # WASM entry point
│   ├── waterfall.rs    # WebGL2 waterfall renderer
│   ├── ui.rs           # UI logic
│   ├── websocket.rs    # WebSocket client
│   └── ...
├── assets/             # Static assets
└── waterfall-example/  # Standalone example
```

### Building with wasm-pack

#### Prerequisites

```bash
# Install wasm-pack
curl https://rustwasm.github.io/wasm-pack/installer/init.sh -sSf | sh

# Add WASM target
rustup target add wasm32-unknown-unknown
```

#### Build Commands

```bash
cd maia-wasm

# Development build
wasm-pack build --target web

# Release build (optimized)
wasm-pack build --target web --release

# Output is in pkg/ directory
```

#### Output Files

The `pkg/` directory contains:
- `maia_wasm.js`: JavaScript bindings
- `maia_wasm_bg.wasm`: WebAssembly binary
- `maia_wasm.d.ts`: TypeScript definitions
- `package.json`: NPM package metadata

### Cargo.toml Configuration

```toml
[package]
name = "maia-wasm"
version = "0.7.1"
edition = "2024"

[lib]
crate-type = ["cdylib", "lib"]  # cdylib for WASM, lib for tests

[dependencies]
wasm-bindgen = "0.2"
web-sys = { version = "0.3.72", features = [...] }
js-sys = "0.3"
maia-json = { path = "../maia-httpd/maia-json" }

[profile.release]
codegen-units = 1
lto = true
```

### Key Features

- **cdylib**: Compiles to C-compatible dynamic library (WASM)
- **web-sys features**: Extensive list of Web APIs used
- **LTO**: Reduces WASM binary size significantly

### Integration

The built WASM files are served by maia-httpd and loaded by the browser:

```javascript
import init from './pkg/maia_wasm.js';
await init();
```

### Testing

```bash
cd maia-wasm

# Run native tests (not WASM)
cargo test

# Format check
cargo fmt -- --check

# Linting
cargo clippy --all-targets --all-features
```

---

## Kernel Module Build

### Overview

The maia-kmod is a Linux kernel module that manages DMA buffers for data exchange between FPGA and CPU.

### Directory Structure

```
maia-kmod/
├── Makefile            # Kernel module build
└── maia-sdr.c         # Module source code
```

### Build Process

#### Prerequisites

- Linux kernel headers
- Cross-compilation toolchain (for ARM)

#### Environment Variables

```bash
export KERNEL_SRC=/path/to/kernel/source
export ARCH=arm
export CROSS_COMPILE=arm-linux-gnueabihf-
```

#### Build Commands

```bash
cd maia-kmod

# Build module
make

# Clean
make clean
```

### Makefile Details

```makefile
obj-m += maia-sdr.o

PWD := $(CURDIR)

all:
	make -C $(KERNEL_SRC) ARCH=$(ARCH) CROSS_COMPILE=$(CROSS_COMPILE) M=$(PWD) modules

clean:
	make -C $(KERNEL_SRC) ARCH=$(ARCH) CROSS_COMPILE=$(CROSS_COMPILE) M=$(PWD) clean
```

**Build Process:**
1. Invokes kernel build system
2. Compiles module against kernel headers
3. Generates `maia-sdr.ko` kernel object

### Module Features

- **DMA buffer management**: Allocates and maps DMA buffers
- **mmap support**: Allows userspace memory mapping
- **Cache invalidation**: IOCTL for cache coherency
- **Device tree integration**: Parses reserved memory regions

### Loading the Module

```bash
# Insert module
sudo insmod maia-sdr.ko

# Check if loaded
lsmod | grep maia

# Remove module
sudo rmmod maia-sdr
```

---

## CI/CD Pipeline

### Overview

GitHub Actions workflows automate building, testing, and publishing for all components.

### Workflow Files

```
.github/workflows/
├── maia-hdl.yml           # HDL tests and PyPI publishing
├── maia-httpd.yml         # Rust server build and test
├── maia-wasm.yml          # WASM build and test
├── maia-pac.yml           # PAC publishing
├── maia-json.yml          # JSON lib build and test
├── plutosdr-fw.yml        # Full firmware build
└── plutosdr-fw-pr-comment.yml  # PR firmware artifact comment
```

### maia-hdl Workflow

**Triggers:** Push, Pull Request

**Jobs:**
1. **python-formatting**: Check code style with pycodestyle
2. **python-tests**: Run unittest tests
3. **cocotb-tests**: Run cocotb simulation tests
4. **publish**: Publish to PyPI on tags

```yaml
jobs:
  python-tests:
    runs-on: ubuntu-latest
    container:
      image: ghcr.io/maia-sdr/maia-sdr-devel:latest
    steps:
    - uses: actions/checkout@v4
    - name: Run Python unittest
      run: |
        cd maia-hdl
        python3 -m unittest -v

  cocotb-tests:
    runs-on: ubuntu-latest
    container:
      image: ghcr.io/maia-sdr/maia-sdr-devel:latest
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

### maia-httpd Workflow

**Triggers:** Push, Pull Request

**Jobs:**
1. **armv7**: Cross-compile and test for ARM
2. **x86_64**: Native build and test
3. **publish**: Publish to crates.io on tags

```yaml
jobs:
  armv7:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: Install cross
      run: cargo install cross
    - name: Install armv7-unknown-linux-gnueabihf Rust target
      run: rustup target add armv7-unknown-linux-gnueabihf
    - name: Format
      run: cargo fmt -- --check
    - name: Clippy
      run: cross clippy --target armv7-unknown-linux-gnueabihf --all-targets --all-features -- -D warnings
    - name: Doc
      run: RUSTDOCFLAGS="-D warnings" cross doc --target armv7-unknown-linux-gnueabihf
    - name: Build
      run: cross build --verbose --target armv7-unknown-linux-gnueabihf
    - name: Run tests
      run: cross test --verbose --target armv7-unknown-linux-gnueabihf
```

### maia-wasm Workflow

**Triggers:** Push, Pull Request

**Jobs:**
1. **wasm**: Build with wasm-pack
2. **x86_64**: Run native tests
3. **publish**: Publish to crates.io on tags

```yaml
jobs:
  wasm:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: Install wasm32-unknown-unknown Rust target
      run: rustup target add wasm32-unknown-unknown
    - name: Install wasm-pack
      run: curl https://rustwasm.github.io/wasm-pack/installer/init.sh -sSf | sh
    - name: Build with wasm-pack
      run: wasm-pack build --target web
```

### plutosdr-fw Workflow

**Triggers:** Push/PR to main branch

**Infrastructure:** Self-hosted runner with Vivado

**Build Process:**
1. Checkout plutosdr-fw repository with submodules
2. Replace maia-sdr submodule with current branch
3. Build complete firmware with Docker Compose
4. Upload artifacts (pluto.dfu, pluto.frm)

```yaml
jobs:
  build-fw:
    runs-on: [self-hosted, vivado]
    steps:
    - name: Checkout plutosdr-fw
      uses: actions/checkout@v4
      with:
        repository: maia-sdr/plutosdr-fw
        submodules: recursive
    - name: Checkout maia-sdr
      uses: actions/checkout@v4
      with:
        path: maia-sdr
        fetch-depth: 0  # Needed for git describe
        submodules: recursive
    - name: Build firmware
      run: |
        DOCKER_USER="$(id -u):$(id -g)" docker compose run --rm build
    - name: Upload artifacts
      uses: actions/upload-artifact@v4
      with:
        name: pluto-firmware
        path: |
          build/pluto.dfu
          build/pluto.frm
```

### Publishing Workflows

All components support automated publishing when version tags are pushed:

- **maia-hdl**: `maia-hdl-*` tag → PyPI
- **maia-httpd**: `maia-httpd-*` tag → crates.io
- **maia-wasm**: `maia-wasm-*` tag → crates.io
- **maia-pac**: `maia-pac-*` tag → crates.io
- **maia-json**: `maia-json-*` tag → crates.io

Publishing requires secrets:
- `PYPI_API_TOKEN`: For PyPI publishing
- `CARGO_REGISTRY_TOKEN`: For crates.io publishing

---

## Cross-Compilation for ARM

### Overview

Maia SDR targets ARM Cortex-A9 processors in the Zynq-7000 SoC (ADALM Pluto). Cross-compilation is essential for development on x86_64 machines.

### Target Configuration

**Target triple:** `armv7-unknown-linux-gnueabihf`
- **armv7**: ARMv7 architecture
- **unknown**: Unknown vendor
- **linux**: Linux OS
- **gnueabihf**: GNU EABI with hardware float

### Cross Tool

The `cross` tool simplifies cross-compilation using Docker:

```bash
# Install cross
cargo install cross

# Add target
rustup target add armv7-unknown-linux-gnueabihf
```

### Custom Docker Image

Maia SDR uses a custom Docker image for the uclibc toolchain used in Pluto firmware.

**Cross.toml:**
```toml
[target.armv7-unknown-linux-gnueabihf]
image = "ghcr.io/maia-sdr/cross-armv7-unknown-linux-gnueabihf-maia-sdr:latest"
```

### Rust Compiler Flags

**.cargo/config.toml:**
```toml
[target.armv7-unknown-linux-gnueabihf]
rustflags = [
    "-C", "target-feature=+v7,+neon,+vfp2,+vfp3",
    "-C", "target-cpu=cortex-a9"
]
```

**Optimizations:**
- **v7**: ARMv7 instruction set
- **neon**: NEON SIMD extensions
- **vfp2/vfp3**: Vector Floating Point
- **cortex-a9**: Specific CPU optimizations

### Cross-Compilation Commands

```bash
cd maia-httpd

# Build
cross build --release --target armv7-unknown-linux-gnueabihf

# Run tests (in QEMU)
cross test --target armv7-unknown-linux-gnueabihf

# Check/clippy
cross clippy --target armv7-unknown-linux-gnueabihf

# Generate docs
cross doc --target armv7-unknown-linux-gnueabihf
```

### Output Location

Built binaries are in:
```
target/armv7-unknown-linux-gnueabihf/release/maia-httpd
```

### Kernel Module Cross-Compilation

For the kernel module:

```bash
cd maia-kmod

# Set environment
export KERNEL_SRC=/path/to/pluto/linux
export ARCH=arm
export CROSS_COMPILE=arm-linux-gnueabihf-

# Build
make
```

The kernel source should match the Pluto firmware kernel version.

### Bitstream Deployment

FPGA bitstreams must be built with Vivado (no cross-compilation needed):

```bash
cd maia-hdl/projects/pluto
make  # Requires Vivado
```

The resulting bitstream is loaded into the Pluto firmware image.

---

## Development Environment Setup

### Prerequisites by Component

#### FPGA HDL Development

```bash
# Python environment
python3 -m venv venv
source venv/bin/activate
pip install amaranth numpy scipy pycodestyle

# Simulation tools
# Install yosys, Icarus Verilog, cocotb
# OR use Docker:
docker pull ghcr.io/maia-sdr/maia-sdr-devel:latest
```

#### Rust Development

```bash
# Install Rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh

# Add targets
rustup target add armv7-unknown-linux-gnueabihf
rustup target add wasm32-unknown-unknown

# Install tools
cargo install cross
cargo install wasm-pack
cargo install svd2rust
cargo install just
```

#### Kernel Module Development

```bash
# Install kernel headers
sudo apt-get install linux-headers-$(uname -r)

# Cross-compilation toolchain
sudo apt-get install gcc-arm-linux-gnueabihf
```

### Docker Development Environment

The maia-sdr-devel Docker image includes all tools except Vivado:

```bash
docker pull ghcr.io/maia-sdr/maia-sdr-devel:latest

# Run interactive shell
docker run -it --rm -v $(pwd):/work ghcr.io/maia-sdr/maia-sdr-devel:latest

# Inside container:
cd /work/maia-hdl
python3 -m unittest
cd test_cocotb
make
```

### Vivado Installation

Vivado is required for FPGA builds. Version should match ADI HDL submodule requirements.

```bash
# Clone with submodules
git clone --recursive https://github.com/maia-sdr/maia-sdr.git

# Check ADI HDL required Vivado version
cat maia-hdl/adi-hdl/README.md
```

### Quick Start Guide

#### 1. Clone Repository

```bash
git clone --recursive https://github.com/maia-sdr/maia-sdr.git
cd maia-sdr
```

#### 2. Build Components

```bash
# HDL tests (requires Docker or dev environment)
cd maia-hdl
python3 -m unittest

# Rust server (native)
cd ../maia-httpd
cargo build --release

# WASM frontend
cd ../maia-wasm
wasm-pack build --target web --release

# Kernel module (requires kernel headers)
cd ../maia-kmod
export KERNEL_SRC=/lib/modules/$(uname -r)/build
make
```

#### 3. Run CI Checks Locally

```bash
# HDL formatting
cd maia-hdl
pycodestyle --exclude adi-hdl/ .

# Rust formatting
cd ../maia-httpd
cargo fmt -- --check
cargo clippy --all-targets --all-features

cd ../maia-wasm
cargo fmt -- --check
cargo clippy --all-targets --all-features
```

### IDE Setup

#### VS Code

Recommended extensions:
- **rust-analyzer**: Rust language support
- **Python**: Python language support
- **Better TOML**: TOML syntax
- **GitLens**: Git integration

#### Settings

```json
{
    "rust-analyzer.cargo.target": "armv7-unknown-linux-gnueabihf",
    "rust-analyzer.check.command": "clippy",
    "python.linting.enabled": true,
    "python.linting.pycodestyleEnabled": true
}
```

---

## Troubleshooting

### Common Build Issues

#### HDL Build Errors

**Problem:** Missing Amaranth or dependencies
```bash
# Solution: Install via pip
pip install amaranth numpy scipy
```

**Problem:** Vivado not found
```bash
# Solution: Add Vivado to PATH
export PATH=/tools/Xilinx/Vivado/2021.2/bin:$PATH
```

**Problem:** Submodules not initialized
```bash
# Solution: Initialize submodules
git submodule update --init --recursive
```

#### Rust Build Errors

**Problem:** Cross-compilation fails
```bash
# Solution: Ensure cross is installed and Docker is running
cargo install cross
docker ps  # Verify Docker daemon
```

**Problem:** aws-lc-rs build failure
```bash
# Solution: Ensure bindgen dependencies
sudo apt-get install libclang-dev
```

#### WASM Build Errors

**Problem:** wasm-pack not found
```bash
# Solution: Install wasm-pack
curl https://rustwasm.github.io/wasm-pack/installer/init.sh -sSf | sh
```

**Problem:** Target not installed
```bash
# Solution: Add WASM target
rustup target add wasm32-unknown-unknown
```

#### Kernel Module Build Errors

**Problem:** Kernel headers not found
```bash
# Solution: Install correct headers
sudo apt-get install linux-headers-$(uname -r)
```

**Problem:** Cross-compile toolchain missing
```bash
# Solution: Install ARM toolchain
sudo apt-get install gcc-arm-linux-gnueabihf
```

---

## Build System Maintenance

### Updating Dependencies

#### Python/Amaranth

```bash
cd maia-hdl
# Update pyproject.toml dependencies
pip install --upgrade amaranth numpy scipy
```

#### Rust Crates

```bash
cd maia-httpd
cargo update  # Update within semver compatibility
cargo outdated  # Check for major updates
```

#### Submodules (ADI HDL)

```bash
cd maia-hdl/adi-hdl
git checkout main
git pull
cd ../..
git add maia-hdl/adi-hdl
git commit -m "Update ADI HDL submodule"
```

### Version Bumping

Version is tracked in multiple files:

1. **maia-hdl**: `pyproject.toml` and `maia_hdl/maia_sdr.py`
2. **maia-httpd**: `Cargo.toml`
3. **maia-wasm**: `Cargo.toml`
4. **maia-pac**: `Cargo.toml`
5. **maia-json**: `Cargo.toml`

Coordinate versions when releasing firmware.

### CI/CD Maintenance

#### Updating Workflow Versions

```yaml
# Update checkout action
- uses: actions/checkout@v4  # Keep up to date

# Update Rust toolchain
- uses: actions-rs/toolchain@v1
  with:
    toolchain: stable  # Or pin to specific version
```

#### Docker Image Updates

The `maia-sdr-devel` image should be updated when dependencies change:
- Amaranth version
- cocotb version
- yosys version
- Icarus Verilog version

---

## References

### Documentation

- [Amaranth HDL Documentation](https://amaranth-lang.org/docs/)
- [Cargo Book](https://doc.rust-lang.org/cargo/)
- [wasm-pack Documentation](https://rustwasm.github.io/wasm-pack/)
- [cross Documentation](https://github.com/cross-rs/cross)
- [Vivado User Guide](https://www.xilinx.com/support/documentation/)
- [Linux Kernel Module Programming Guide](https://sysprog21.github.io/lkmpg/)

### Related Repositories

- [ADI HDL](https://github.com/analogdevicesinc/hdl)
- [plutosdr-fw](https://github.com/maia-sdr/plutosdr-fw)
- [Amaranth](https://github.com/amaranth-lang/amaranth)

### Community

- [GitHub Issues](https://github.com/maia-sdr/maia-sdr/issues)
- [GitHub Discussions](https://github.com/maia-sdr/maia-sdr/discussions)
- [Maia SDR Website](https://maia-sdr.org)

# Maia SDR Build Quick Reference

Quick reference guide for common build commands and workflows.

## Component Quick Links

| Component | Language | Build Tool | Output |
|-----------|----------|------------|--------|
| maia-hdl | Python/Amaranth | Make + Vivado | Verilog, IP cores, Bitstreams |
| maia-httpd | Rust | Cargo/Cross | ARM binary |
| maia-wasm | Rust | wasm-pack | WebAssembly |
| maia-kmod | C | Make | Kernel module |
| maia-pac | Rust (generated) | svd2rust | PAC library |
| maia-json | Rust | Cargo | Shared library |

## Common Build Commands

### FPGA HDL

```bash
# Build all IP cores
cd maia-hdl/ip
make

# Build specific IP core
cd maia-hdl/ip/maia-sdr
make

# Build complete FPGA project
cd maia-hdl/projects/pluto
make

# Run tests
cd maia-hdl
python3 -m unittest -v                    # Pure Amaranth tests
cd test_cocotb && make                    # Cocotb tests

# Generate SVD file
cd maia-hdl
python3 generate_maia_sdr_svd.py

# Clean all
cd maia-hdl
make clean
```

### Rust HTTP Server

```bash
cd maia-httpd

# Native build
cargo build                               # Debug
cargo build --release                     # Release
cargo test                                # Tests
cargo fmt                                 # Format
cargo clippy                              # Lint

# ARM cross-compilation
cross build --release --target armv7-unknown-linux-gnueabihf
cross test --target armv7-unknown-linux-gnueabihf
cross clippy --target armv7-unknown-linux-gnueabihf

# Documentation
cargo doc --open
cross doc --target armv7-unknown-linux-gnueabihf
```

### WASM Frontend

```bash
cd maia-wasm

# Build WASM
wasm-pack build --target web              # Debug
wasm-pack build --target web --release    # Release

# Native tests
cargo test

# Checks
cargo fmt -- --check
cargo clippy --all-targets --all-features

# Documentation
cargo doc --open
```

### Kernel Module

```bash
cd maia-kmod

# Native build (requires kernel headers)
export KERNEL_SRC=/lib/modules/$(uname -r)/build
make

# ARM cross-compilation
export KERNEL_SRC=/path/to/pluto/linux
export ARCH=arm
export CROSS_COMPILE=arm-linux-gnueabihf-
make

# Clean
make clean
```

### PAC (Peripheral Access Crate)

```bash
cd maia-httpd/maia-pac

# Regenerate from SVD (requires svd2rust and just)
just

# Or manually:
svd2rust --edition 2024 --target none -i svd/maia-sdr.svd -o src/
cargo fmt
```

### JSON Library

```bash
cd maia-httpd/maia-json

# Build and test
cargo build
cargo test
cargo fmt -- --check
cargo clippy
```

## Development Workflows

### Full Local Build

```bash
# 1. Clone with submodules
git clone --recursive https://github.com/maia-sdr/maia-sdr.git
cd maia-sdr

# 2. Test HDL
cd maia-hdl
python3 -m unittest

# 3. Build Rust server
cd ../maia-httpd
cargo build --release

# 4. Build WASM
cd ../maia-wasm
wasm-pack build --target web --release
```

### ARM Cross-Compilation Workflow

```bash
# 1. Install prerequisites
cargo install cross
rustup target add armv7-unknown-linux-gnueabihf

# 2. Build all Rust components for ARM
cd maia-httpd
cross build --release --target armv7-unknown-linux-gnueabihf

# 3. Build kernel module for ARM
cd ../maia-kmod
export KERNEL_SRC=/path/to/pluto/linux
export ARCH=arm
export CROSS_COMPILE=arm-linux-gnueabihf-
make
```

### FPGA Complete Build

```bash
# 1. Ensure submodules are initialized
git submodule update --init --recursive

# 2. Build IP cores
cd maia-hdl/ip
make

# 3. Build FPGA project
cd ../projects/pluto
make

# Output: pluto.runs/impl_1/system_top.bit
```

### PAC Update Workflow

```bash
# 1. Update Amaranth HDL
cd maia-hdl/maia_hdl
# Make register changes...

# 2. Generate SVD
cd ..
python3 generate_maia_sdr_svd.py

# 3. Copy to PAC
cp maia-sdr.svd ../maia-httpd/maia-pac/svd/

# 4. Regenerate PAC
cd ../maia-httpd/maia-pac
just

# 5. Verify builds
cargo build
cd ..
cargo build
```

### CI Simulation (Local)

```bash
# Run all checks that CI runs

# HDL checks
cd maia-hdl
pycodestyle --exclude adi-hdl/ .
python3 -m unittest
cd test_cocotb && make
grep --include=results.xml -r -e failure .  # Should be empty

# maia-httpd checks
cd ../../maia-httpd
cargo fmt -- --check
cargo clippy --all-targets --all-features -- -D warnings
cargo build --verbose
cargo test --verbose
cross build --target armv7-unknown-linux-gnueabihf
cross test --target armv7-unknown-linux-gnueabihf

# maia-wasm checks
cd ../maia-wasm
cargo fmt -- --check
cargo clippy --all-targets --all-features -- -D warnings
cargo test --verbose
wasm-pack build --target web

# maia-json checks
cd ../maia-httpd/maia-json
cargo fmt -- --check
cargo clippy --all-targets --all-features -- -D warnings
cargo test --verbose
```

## Docker Workflows

### Using Development Container

```bash
# Pull image
docker pull ghcr.io/maia-sdr/maia-sdr-devel:latest

# Run HDL tests
docker run -it --rm \
  -v $(pwd):/work \
  ghcr.io/maia-sdr/maia-sdr-devel:latest \
  bash -c "cd /work/maia-hdl && python3 -m unittest"

# Run cocotb tests
docker run -it --rm \
  -v $(pwd):/work \
  ghcr.io/maia-sdr/maia-sdr-devel:latest \
  bash -c "cd /work/maia-hdl/test_cocotb && export PATH=\$PATH:/opt/oss-cad-suite/bin && make"

# Interactive shell
docker run -it --rm \
  -v $(pwd):/work \
  ghcr.io/maia-sdr/maia-sdr-devel:latest \
  bash
```

### Cross-Compilation with Docker

```bash
# Cross uses Docker automatically
cd maia-httpd
cross build --release --target armv7-unknown-linux-gnueabihf

# Custom image (configured in Cross.toml)
cross build --release --target armv7-unknown-linux-gnueabihf
```

## Environment Variables

### HDL Build

```bash
# Add to PYTHONPATH for local development
export PYTHONPATH=/path/to/maia-sdr/maia-hdl:$PYTHONPATH

# Vivado path
export PATH=/tools/Xilinx/Vivado/2021.2/bin:$PATH
```

### Kernel Module

```bash
# Kernel source location
export KERNEL_SRC=/lib/modules/$(uname -r)/build

# ARM cross-compilation
export ARCH=arm
export CROSS_COMPILE=arm-linux-gnueabihf-
```

### Rust

```bash
# Enable colors in cargo output
export CARGO_TERM_COLOR=always

# Rust backtrace
export RUST_BACKTRACE=1

# Rust log level
export RUST_LOG=debug
```

## File Locations

### Build Outputs

```
# HDL IP cores
maia-hdl/ip/maia-sdr/default/maia_sdr_default_0.6.2.zip
maia-hdl/ip/maia-sdr/maia_iio/maia_sdr_maia_iio_0.6.2.zip

# FPGA projects
maia-hdl/projects/pluto/pluto.cache/
maia-hdl/projects/pluto/pluto.hw/
maia-hdl/projects/pluto/pluto.runs/
maia-hdl/projects/pluto/pluto.runs/impl_1/system_top.bit

# Rust binaries
maia-httpd/target/debug/maia-httpd
maia-httpd/target/release/maia-httpd
maia-httpd/target/armv7-unknown-linux-gnueabihf/release/maia-httpd

# WASM outputs
maia-wasm/pkg/maia_wasm.js
maia-wasm/pkg/maia_wasm_bg.wasm
maia-wasm/pkg/maia_wasm.d.ts

# Kernel module
maia-kmod/maia-sdr.ko

# Test results
maia-hdl/test_cocotb/**/results.xml
target/debug/deps/*.profraw
```

### Configuration Files

```
# Rust configurations
maia-httpd/Cargo.toml              # Package manifest
maia-httpd/Cross.toml              # Cross-compilation config
maia-httpd/.cargo/config.toml      # Target-specific flags

# Python configuration
maia-hdl/pyproject.toml            # Package metadata

# CI/CD
.github/workflows/*.yml            # GitHub Actions

# HDL project configs
maia-hdl/projects/*/system_bd.tcl
maia-hdl/projects/*/system_constr.xdc
```

## Version Information

### Check Versions

```bash
# Amaranth
python3 -c "import amaranth; print(amaranth.__version__)"

# Rust
rustc --version
cargo --version

# Vivado
vivado -version

# wasm-pack
wasm-pack --version

# cross
cross --version

# Kernel version
uname -r
```

### Show Package Versions

```bash
# Python package
cd maia-hdl
python3 -c "import maia_hdl; print(maia_hdl.__version__)"

# Rust crates
cd maia-httpd
cargo metadata --format-version 1 | jq -r '.packages[] | "\(.name): \(.version)"'

# IP core version
cd maia-hdl
python3 -m maia_hdl.maia_sdr_version
```

## Troubleshooting Commands

### Verify Prerequisites

```bash
# Check Python
python3 --version
pip list | grep amaranth

# Check Rust
rustc --version
rustup show
rustup target list --installed

# Check Docker
docker --version
docker ps

# Check kernel headers
ls /lib/modules/$(uname -r)/build

# Check cross toolchain
arm-linux-gnueabihf-gcc --version
```

### Clean Everything

```bash
# HDL clean
cd maia-hdl
make clean

# Rust clean
cd ../maia-httpd
cargo clean
cd ../maia-wasm
cargo clean

# Kernel module clean
cd ../maia-kmod
make clean
```

### Fix Common Issues

```bash
# Update submodules
git submodule update --init --recursive

# Update Rust toolchain
rustup update

# Reinstall cross
cargo install cross --force

# Reinstall wasm-pack
curl https://rustwasm.github.io/wasm-pack/installer/init.sh -sSf | sh

# Update Python packages
pip install --upgrade amaranth numpy scipy
```

## Performance Optimization

### Rust Build Optimization

```bash
# Parallel builds (default is CPU count)
CARGO_BUILD_JOBS=8 cargo build

# Faster linker (mold)
cargo install mold
RUSTFLAGS="-C link-arg=-fuse-ld=mold" cargo build

# Incremental compilation (default in debug)
CARGO_INCREMENTAL=1 cargo build
```

### FPGA Build Optimization

```bash
# Parallel Vivado synthesis
# Set in system_project.tcl:
# set_param general.maxThreads 8

# Use implementation strategy
# Already set in projects:
# set_property strategy Performance_ExplorePostRoutePhysOpt [get_runs impl_1]
```

### Cocotb Test Optimization

```bash
# Parallel test execution
cd maia-hdl/test_cocotb
make -j$(nproc)
```

## Publishing Checklist

Before creating release tags:

1. Update version in all relevant files
2. Update CHANGELOG.md
3. Run full CI locally
4. Create git tag
5. Push tag to trigger publish workflow

```bash
# Example: Release maia-httpd v0.6.2
# 1. Update Cargo.toml version
# 2. Update CHANGELOG.md
# 3. Run checks
cd maia-httpd
cargo test
cross test --target armv7-unknown-linux-gnueabihf

# 4. Commit
git add Cargo.toml CHANGELOG.md
git commit -m "maia-httpd: bump to v0.6.2"

# 5. Tag
git tag maia-httpd-v0.6.2

# 6. Push
git push origin main
git push origin maia-httpd-v0.6.2
```

## Useful Aliases

Add to `~/.bashrc` or `~/.zshrc`:

```bash
# Maia SDR development aliases
alias maia-hdl-test='cd ~/maia-sdr/maia-hdl && python3 -m unittest'
alias maia-httpd-build='cd ~/maia-sdr/maia-httpd && cross build --release --target armv7-unknown-linux-gnueabihf'
alias maia-wasm-build='cd ~/maia-sdr/maia-wasm && wasm-pack build --target web --release'
alias maia-clean-all='cd ~/maia-sdr && (cd maia-hdl && make clean) && (cd maia-httpd && cargo clean) && (cd maia-wasm && cargo clean) && (cd maia-kmod && make clean)'
```

## Additional Resources

- **Full Documentation**: See `BUILD_SYSTEMS.md` for detailed explanations
- **API Documentation**: Run `cargo doc --open` in any Rust crate
- **HDL Documentation**: See individual module docstrings
- **Online Docs**: https://maia-sdr.org/
- **Issues**: https://github.com/maia-sdr/maia-sdr/issues

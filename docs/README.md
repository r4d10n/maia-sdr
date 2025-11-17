# Maia SDR Comprehensive Documentation

This directory contains extensive technical documentation for the Maia SDR project, covering gateware (FPGA), firmware (Rust), web interface (WebAssembly), and system integration.

## 📚 Documentation Index

### 🎯 Getting Started

1. **[Repository Overview](../README.md)** - Start here for project introduction
2. **[BUILD_QUICK_REFERENCE.md](BUILD_QUICK_REFERENCE.md)** - Quick commands for building all components
3. **[testing-quick-reference.md](testing-quick-reference.md)** - Quick testing commands

### 🔧 FPGA/Gateware Development

#### Core Architecture
- **[IP_CORES_AND_INTEGRATION.md](IP_CORES_AND_INTEGRATION.md)** (17 KB)
  - Maia SDR custom IP core architecture
  - Xilinx IP integration (Processing System 7, Clock Wizard, etc.)
  - ADI HDL IP cores (AXI AD9361, DMAC)
  - IP configuration and parameterization

- **[AXI_BUS_ARCHITECTURE.md](AXI_BUS_ARCHITECTURE.md)** (35 KB)
  - AXI4-Lite register interface (32-bit control)
  - AXI3 DMA architecture (64-bit data transfers)
  - AXI-Stream data flow
  - Complete timing diagrams

- **[ZYNQ_PS_PL_ARCHITECTURE.md](ZYNQ_PS_PL_ARCHITECTURE.md)** (55 KB)
  - Zynq PS-PL interconnect
  - Clock and reset topology
  - Interrupt handling
  - Why Amaranth fits perfectly with Zynq/Vivado
  - Leveraging Zynq features for performance

#### Hardware Details
- **[MEMORY_ARCHITECTURE.md](MEMORY_ARCHITECTURE.md)** (37 KB)
  - DDR RAM usage (400 MiB limit explained)
  - BRAM allocation in FPGA
  - Buffer management strategies
  - Cache coherency and invalidation
  - Optimization techniques

- **[CONFIGURATION_SYSTEM.md](CONFIGURATION_SYSTEM.md)** (34 KB)
  - Complete FPGA register map
  - Runtime reconfiguration flow
  - UI to FPGA configuration path
  - Parameter validation

- **[REGISTER_QUICK_REFERENCE.md](REGISTER_QUICK_REFERENCE.md)** (7 KB)
  - Quick register map reference
  - Common configuration tasks
  - API endpoints for registers

### 🏗️ Build Systems

- **[BUILD_SYSTEMS.md](BUILD_SYSTEMS.md)** (26 KB)
  - Complete build documentation
  - Vivado project generation from Amaranth
  - Rust/Cargo cross-compilation
  - WASM compilation pipeline
  - Kernel module builds
  - CI/CD workflows

- **[BUILD_ARCHITECTURE.md](BUILD_ARCHITECTURE.md)** (24 KB)
  - Build flow diagrams
  - Component dependencies
  - Integration points
  - Performance optimizations

- **[BUILD_DOCUMENTATION_INDEX.md](BUILD_DOCUMENTATION_INDEX.md)** (13 KB)
  - Detailed build documentation navigation
  - Task-based quick access
  - Troubleshooting index

### 💻 Firmware (maia-httpd)

- **[maia-httpd-api-documentation.md](maia-httpd-api-documentation.md)** (24 KB)
  - Complete REST API reference
  - All HTTP endpoints documented
  - Request/response schemas
  - curl examples for every operation
  - WebSocket streaming API

- **[maia-httpd-analysis-summary.md](maia-httpd-analysis-summary.md)** (12 KB)
  - Rust application architecture
  - Async/await with Tokio
  - HTTP server framework (Axum)
  - Hardware interface (UIO/IIO)
  - Error handling patterns
  - Security considerations

### 🌐 Web Interface (maia-wasm)

- **[README-WASM.md](README-WASM.md)** (12 KB)
  - WASM documentation overview
  - Quick start guide
  - Architecture summary

- **[wasm-architecture.md](wasm-architecture.md)** (36 KB)
  - Rust to WebAssembly compilation
  - JavaScript interop (7 patterns)
  - Custom UI framework
  - State management
  - Performance optimizations

- **[building-wasm-applications.md](building-wasm-applications.md)** (32 KB)
  - Hands-on guide with code examples
  - WebGL2 rendering implementation
  - Real-time data processing
  - Multi-touch gesture recognition
  - Testing and debugging

- **[waterfall-webgl2-implementation.md](waterfall-webgl2-implementation.md)** (41 KB)
  - Complete WebGL2 rendering pipeline
  - Shader code (vertex & fragment)
  - Colormap implementation
  - 61.44 Msps optimization techniques
  - Texture management
  - User interaction handling

- **[websocket-protocol.md](websocket-protocol.md)** (21 KB)
  - WebSocket streaming architecture
  - Real-time FFT data delivery
  - Message formats and protocols
  - Backpressure handling
  - Performance characteristics

### 🧪 Testing

- **[testing-guide.md](testing-guide.md)** (26 KB)
  - HDL testing with cocotb
  - Amaranth simulation
  - Rust unit/integration tests
  - WASM testing strategies
  - CI/CD pipeline
  - Writing tests for new features

- **[testing-quick-reference.md](testing-quick-reference.md)** (8.5 KB)
  - Quick test commands
  - Test templates
  - Common patterns
  - Debugging tips

## 📖 Documentation by Use Case

### "I want to add a new modulator/demodulator to the FPGA"

1. Start with **ZYNQ_PS_PL_ARCHITECTURE.md** - Understand the system
2. Read **AXI_BUS_ARCHITECTURE.md** - Learn the interface protocols
3. Check **MEMORY_ARCHITECTURE.md** - Understand resource constraints
4. Study **IP_CORES_AND_INTEGRATION.md** - See how modules integrate
5. Follow **BUILD_SYSTEMS.md** - Build and test your changes
6. Use **testing-guide.md** - Write cocotb tests

### "I want to improve the web visualization"

1. Read **wasm-architecture.md** - Understand the WASM architecture
2. Study **waterfall-webgl2-implementation.md** - Learn the rendering pipeline
3. Check **websocket-protocol.md** - Understand data streaming
4. Follow **building-wasm-applications.md** - Practical implementation guide
5. Use **maia-httpd-api-documentation.md** - API integration

### "I want to optimize data streaming/transfer"

1. Read **MEMORY_ARCHITECTURE.md** - Memory layout and DMA
2. Study **AXI_BUS_ARCHITECTURE.md** - DMA implementation details
3. Check **websocket-protocol.md** - Network streaming
4. Review **ZYNQ_PS_PL_ARCHITECTURE.md** - PS-PL bandwidth analysis

### "I want to build an application on Maia architecture"

1. Start with **maia-httpd-api-documentation.md** - Learn the API
2. Read **websocket-protocol.md** - Real-time data streaming
3. Check **CONFIGURATION_SYSTEM.md** - Parameter control
4. Study **building-wasm-applications.md** - If building web UI

### "I want to learn Amaranth HDL for FPGA development"

1. Read **ZYNQ_PS_PL_ARCHITECTURE.md** - Section on "Why Amaranth fits well"
2. Study the source code in `maia-hdl/maia_hdl/` - Real examples
3. Check **IP_CORES_AND_INTEGRATION.md** - Integration patterns
4. Use **testing-guide.md** - Testing Amaranth designs

### "I want to understand Amaranth + Vivado workflow"

1. Read **ZYNQ_PS_PL_ARCHITECTURE.md** - Complete workflow
2. Study **BUILD_SYSTEMS.md** - Vivado project generation
3. Check **IP_CORES_AND_INTEGRATION.md** - IP packaging
4. Follow **BUILD_QUICK_REFERENCE.md** - Build commands

## 📊 Documentation Statistics

- **Total Documentation**: ~478 KB across 20 files
- **Total Lines**: ~11,000+ lines of detailed technical documentation
- **ASCII Diagrams**: 150+ diagrams showing architecture, data flow, timing
- **Code Examples**: 300+ code snippets from the actual codebase
- **Coverage**: Every major component analyzed in depth

## 🎯 Key Features Documented

### Gateware (Amaranth HDL)
- ✅ Complete FFT implementation (R2²SDF, 4096-point)
- ✅ Digital Down Converter (3-stage FIR decimator)
- ✅ Spectrum integrator with custom floating-point
- ✅ IQ recorder with 3 bit-depth modes
- ✅ DMA engines (ring buffer and streaming)
- ✅ AXI4-Lite register bridge
- ✅ Clock domain crossing mechanisms

### Firmware (Rust)
- ✅ Async HTTP/HTTPS server (Axum + Tokio)
- ✅ RESTful API (20+ endpoints)
- ✅ WebSocket streaming
- ✅ FPGA control via UIO
- ✅ AD9361 control via IIO
- ✅ SigMF recording format
- ✅ DDC filter design (Parks-McClellan)

### Web Interface (WebAssembly)
- ✅ Custom UI framework (no React/Vue)
- ✅ WebGL2 waterfall rendering (60 FPS)
- ✅ Real-time spectrum display
- ✅ Multi-touch gesture support
- ✅ WebSocket client
- ✅ RESTful API client
- ✅ localStorage preferences

### System Integration
- ✅ Zynq PS-PL architecture
- ✅ Multi-clock domain design (5 domains)
- ✅ 400 MiB DDR3 memory management
- ✅ Cache coherency handling
- ✅ Interrupt-driven architecture
- ✅ Cross-compilation for ARM
- ✅ Complete CI/CD pipeline

## 🚀 Quick Start Paths

### For Developers New to the Project
1. Read the main [README.md](../README.md)
2. Skim **BUILD_QUICK_REFERENCE.md**
3. Pick a use case above and follow that path

### For Contributors
1. **BUILD_SYSTEMS.md** - Set up development environment
2. **testing-guide.md** - Learn testing workflows
3. Pick the component you want to contribute to:
   - FPGA: **ZYNQ_PS_PL_ARCHITECTURE.md**
   - Firmware: **maia-httpd-analysis-summary.md**
   - Web UI: **wasm-architecture.md**

### For Advanced Users
All documentation is comprehensive and suitable for:
- Understanding implementation details
- Optimizing performance
- Extending functionality
- Debugging issues
- Learning design patterns

## 📝 Documentation Conventions

### ASCII Diagrams
All documents include extensive ASCII art diagrams showing:
- System architecture
- Data flow
- Memory layout
- Timing diagrams
- State machines
- Module hierarchies

### Code Examples
- Real code from the repository (not pseudo-code)
- File paths and line numbers included
- Working examples that can be copy-pasted
- Explanations of design decisions

### References
- Links to relevant files in the repository
- Cross-references between documents
- External specification links (SigMF, AXI, IIO)

## 🔗 External Resources

- **Maia SDR Website**: https://maia-sdr.org
- **GitHub Repository**: https://github.com/maia-sdr/maia-sdr
- **SigMF Specification**: https://github.com/gnuradio/SigMF
- **Amaranth HDL**: https://github.com/amaranth-lang/amaranth
- **ADALM Pluto**: https://www.analog.com/en/design-center/evaluation-hardware-and-software/evaluation-boards-kits/adalm-pluto.html

## 📧 Contributing to Documentation

If you find errors or want to improve documentation:
1. Check the existing docs for the component
2. Make your changes
3. Submit a pull request
4. Follow the existing style and format

## 📜 License

Documentation follows the same licenses as the code:
- Gateware docs: MIT (follows maia-hdl)
- Firmware/WASM docs: MIT OR Apache-2.0 (follows maia-httpd/maia-wasm)

---

**Last Updated**: November 2025
**Project Version**: v0.12.0
**Documentation Version**: 1.0

**Total Analysis Time**: 20 parallel agents × comprehensive codebase analysis
**Created By**: Automated comprehensive repository analysis

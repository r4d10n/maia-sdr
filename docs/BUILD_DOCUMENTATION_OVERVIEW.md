# Maia SDR Build Systems - Documentation Overview

Comprehensive build system documentation has been created for the Maia SDR project.

## 📚 Documentation Files

All build documentation is located in the `/docs` directory:

| File | Size | Lines | Purpose |
|------|------|-------|---------|
| **BUILD_SYSTEMS.md** | 26 KB | 1161 | Main comprehensive guide |
| **BUILD_QUICK_REFERENCE.md** | 11 KB | 564 | Command reference |
| **BUILD_ARCHITECTURE.md** | 24 KB | 631 | Architecture & diagrams |
| **BUILD_DOCUMENTATION_INDEX.md** | 13 KB | 316 | Navigation guide |
| **BUILD_DOCUMENTATION_SUMMARY.md** | (new) | (new) | This overview |

**Total**: ~75 KB of comprehensive build documentation

## 🎯 Quick Start

### New to Maia SDR?
1. Start here: [`docs/BUILD_DOCUMENTATION_INDEX.md`](docs/BUILD_DOCUMENTATION_INDEX.md)
2. Follow: Quick Start Scenarios
3. Reference: [`docs/BUILD_QUICK_REFERENCE.md`](docs/BUILD_QUICK_REFERENCE.md)

### Need a specific command?
Go to: [`docs/BUILD_QUICK_REFERENCE.md`](docs/BUILD_QUICK_REFERENCE.md)

### Want to understand the architecture?
Read: [`docs/BUILD_ARCHITECTURE.md`](docs/BUILD_ARCHITECTURE.md)

### Need detailed information?
See: [`docs/BUILD_SYSTEMS.md`](docs/BUILD_SYSTEMS.md)

## 📖 What's Documented

### ✅ Complete Coverage

**1. Vivado Project Generation from Amaranth**
- Amaranth HDL (Python) to Verilog conversion
- IP core packaging with Vivado TCL scripts
- Complete FPGA project builds
- Block diagram generation
- Synthesis, implementation, and bitstream generation

**2. Rust/Cargo Build Process**
- Native x86_64 builds
- ARM cross-compilation with `cross`
- Cargo configuration and optimization
- Release profiles with LTO
- All Rust crates (httpd, pac, json, wasm)

**3. WASM Compilation and Bundling**
- wasm-pack build process
- WebAssembly target configuration
- JavaScript bindings generation
- TypeScript definitions
- Integration with maia-httpd

**4. Kernel Module Build**
- Native Linux builds
- ARM cross-compilation
- Kernel header dependencies
- Module installation

**5. CI/CD Pipeline**
- GitHub Actions workflows
- Component-specific jobs
- Testing strategies
- Publishing automation
- Self-hosted runner setup

**6. Cross-Compilation for ARM**
- Target configuration (armv7-unknown-linux-gnueabihf)
- Custom Docker images
- Compiler flags optimization
- NEON/VFP2/VFP3 support
- Cortex-A9 specific tuning

## 🔧 Build Systems Covered

| Component | Language | Build Tool | Documented |
|-----------|----------|------------|------------|
| maia-hdl | Python/Amaranth | Make + Vivado | ✅ |
| maia-httpd | Rust | Cargo/Cross | ✅ |
| maia-wasm | Rust | wasm-pack | ✅ |
| maia-kmod | C | Make | ✅ |
| maia-pac | Rust (generated) | svd2rust | ✅ |
| maia-json | Rust | Cargo | ✅ |
| CI/CD | YAML | GitHub Actions | ✅ |

## 📊 Documentation Features

### Comprehensive
- **2,672 total lines** of documentation
- **Every component** covered in detail
- **Multiple perspectives** (beginner to advanced)
- **Practical examples** throughout

### Well-Organized
- **4 complementary documents**
- **Clear navigation** between topics
- **Consistent structure**
- **Easy to search**

### Practical
- **Real commands** ready to copy/paste
- **Troubleshooting guides** for common issues
- **Workflow examples** for typical tasks
- **Performance tips** for faster builds

### Visual
- **ASCII art diagrams** for build flows
- **Dependency graphs** showing relationships
- **Tables** for quick reference
- **Code examples** with syntax

## 🚀 Common Tasks

### Building Components

```bash
# FPGA IP cores
cd maia-hdl/ip && make

# FPGA complete project
cd maia-hdl/projects/pluto && make

# Rust server (native)
cd maia-httpd && cargo build --release

# Rust server (ARM)
cd maia-httpd && cross build --release --target armv7-unknown-linux-gnueabihf

# WASM frontend
cd maia-wasm && wasm-pack build --target web --release

# Kernel module
cd maia-kmod && make
```

See [`BUILD_QUICK_REFERENCE.md`](docs/BUILD_QUICK_REFERENCE.md) for more commands.

### Running Tests

```bash
# HDL tests
cd maia-hdl && python3 -m unittest

# Cocotb tests
cd maia-hdl/test_cocotb && make

# Rust tests
cd maia-httpd && cargo test
cd maia-wasm && cargo test
```

See [`BUILD_SYSTEMS.md § Testing`](docs/BUILD_SYSTEMS.md#testing) for details.

### Updating Generated Code

```bash
# Update PAC from Amaranth HDL
cd maia-hdl && python3 generate_maia_sdr_svd.py
cp maia-sdr.svd ../maia-httpd/maia-pac/svd/
cd ../maia-httpd/maia-pac && just
```

See [`BUILD_QUICK_REFERENCE.md § PAC Update Workflow`](docs/BUILD_QUICK_REFERENCE.md#pac-update-workflow).

## 🎨 ASCII Art Diagrams

The documentation includes visual diagrams:

- **Component Dependency Graph**: Shows how all components relate
- **Complete Firmware Build Flow**: End-to-end build process
- **FPGA HDL Build Flow**: Amaranth → Verilog → Vivado → Bitstream
- **PAC Generation Flow**: Amaranth → SVD → svd2rust → Rust PAC
- **Rust Cross-Compilation Flow**: Source → Docker → ARM binary
- **WASM Build Flow**: Rust → wasm-pack → WebAssembly + JS
- **CI/CD Pipeline Flow**: Git push → Workflows → Artifacts

All in [`BUILD_ARCHITECTURE.md`](docs/BUILD_ARCHITECTURE.md).

## 🔍 Finding Information

### By Role

**New Developer?**
→ [`BUILD_DOCUMENTATION_INDEX.md § For New Developers`](docs/BUILD_DOCUMENTATION_INDEX.md#for-new-developers)

**Component Maintainer?**
→ [`BUILD_DOCUMENTATION_INDEX.md § For Component Maintainers`](docs/BUILD_DOCUMENTATION_INDEX.md#for-component-maintainers)

**CI/CD Maintainer?**
→ [`BUILD_DOCUMENTATION_INDEX.md § For CI/CD Maintainers`](docs/BUILD_DOCUMENTATION_INDEX.md#for-cicd-maintainers)

**Release Manager?**
→ [`BUILD_DOCUMENTATION_INDEX.md § For Release Managers`](docs/BUILD_DOCUMENTATION_INDEX.md#for-release-managers)

### By Task

**Build something?**
→ [`BUILD_QUICK_REFERENCE.md § Common Build Commands`](docs/BUILD_QUICK_REFERENCE.md#common-build-commands)

**Understand architecture?**
→ [`BUILD_ARCHITECTURE.md § Architecture Overview`](docs/BUILD_ARCHITECTURE.md#architecture-overview)

**Fix build error?**
→ [`BUILD_QUICK_REFERENCE.md § Troubleshooting Commands`](docs/BUILD_QUICK_REFERENCE.md#troubleshooting-commands)

**Set up environment?**
→ [`BUILD_SYSTEMS.md § Development Environment Setup`](docs/BUILD_SYSTEMS.md#development-environment-setup)

## 📦 Integration Points

The build documentation explains critical integration points:

1. **HDL → PAC**: SVD file generation and conversion
2. **PAC → httpd**: Cargo workspace dependencies
3. **JSON → httpd/WASM**: Shared API types
4. **WASM → httpd**: Serving built artifacts
5. **Bitstream → Firmware**: FPGA integration
6. **Kernel Module → Firmware**: Driver integration

See [`BUILD_ARCHITECTURE.md § Build System Integration Points`](docs/BUILD_ARCHITECTURE.md#build-system-integration-points).

## 🛠️ Troubleshooting

Common issues are documented with solutions:

- Missing dependencies → Install commands
- Submodule issues → Update commands
- Cross-compilation fails → Docker verification
- WASM build errors → wasm-pack installation
- Vivado not found → PATH configuration
- Kernel headers missing → Installation guide

See [`BUILD_SYSTEMS.md § Troubleshooting`](docs/BUILD_SYSTEMS.md#troubleshooting) and [`BUILD_QUICK_REFERENCE.md § Troubleshooting Commands`](docs/BUILD_QUICK_REFERENCE.md#troubleshooting-commands).

## 🎓 Learning Path

**Recommended progression:**

1. **Orientation** (15 min)
   - Read: [`BUILD_DOCUMENTATION_INDEX.md`](docs/BUILD_DOCUMENTATION_INDEX.md)
   - Scan: [`BUILD_QUICK_REFERENCE.md`](docs/BUILD_QUICK_REFERENCE.md) Component Quick Links

2. **Setup** (30 min)
   - Follow: [`BUILD_SYSTEMS.md § Development Environment Setup`](docs/BUILD_SYSTEMS.md#development-environment-setup)
   - Test: Build a simple component

3. **Deep Dive** (1-2 hours)
   - Read: Component-specific sections in [`BUILD_SYSTEMS.md`](docs/BUILD_SYSTEMS.md)
   - Review: Relevant diagrams in [`BUILD_ARCHITECTURE.md`](docs/BUILD_ARCHITECTURE.md)

4. **Practice** (ongoing)
   - Use: [`BUILD_QUICK_REFERENCE.md`](docs/BUILD_QUICK_REFERENCE.md) for daily commands
   - Reference: [`BUILD_SYSTEMS.md`](docs/BUILD_SYSTEMS.md) when needed

## 📝 Documentation Maintenance

### When to Update
- Build process changes
- New dependencies added
- CI/CD modifications
- Tool upgrades
- New platforms supported

### How to Update
1. Identify affected document(s)
2. Update relevant section(s)
3. Update cross-references
4. Test commands
5. Commit changes

See [`BUILD_DOCUMENTATION_INDEX.md § Documentation Maintenance`](docs/BUILD_DOCUMENTATION_INDEX.md#documentation-maintenance).

## 🌟 Highlights

### What Makes This Documentation Special

✨ **Complete Coverage**: Every build system documented
✨ **Multiple Formats**: Quick reference + detailed guide + architecture
✨ **Practical Focus**: Real commands, not just theory
✨ **Visual Aids**: ASCII diagrams for complex flows
✨ **Well-Indexed**: Easy to find what you need
✨ **Beginner-Friendly**: Clear explanations and examples
✨ **Advanced Content**: Architecture and optimization details
✨ **Maintained**: Part of the repository, versioned with code

## 📬 Feedback

To improve this documentation:
- **File issues**: https://github.com/maia-sdr/maia-sdr/issues
- **Submit PRs**: Corrections and additions welcome
- **Discuss**: https://github.com/maia-sdr/maia-sdr/discussions

## 📚 Related Documentation

This build documentation complements:
- **Main README**: Project overview
- **IP_CORES_AND_INTEGRATION.md**: HDL architecture
- **maia-httpd-api-documentation.md**: Runtime API
- **wasm-architecture.md**: Frontend architecture
- **websocket-protocol.md**: Communication protocol

## 🔗 External Resources

- **Maia SDR Website**: https://maia-sdr.org/
- **GitHub Repository**: https://github.com/maia-sdr/maia-sdr/
- **Amaranth Docs**: https://amaranth-lang.org/docs/
- **Cargo Book**: https://doc.rust-lang.org/cargo/
- **wasm-pack Docs**: https://rustwasm.github.io/wasm-pack/

---

**Documentation Created**: 2025-11-17  
**Maia SDR Version**: 0.12.0  
**Total Lines**: 2,672 lines across 4 documents  
**Total Size**: ~75 KB

**Start exploring**: [`docs/BUILD_DOCUMENTATION_INDEX.md`](docs/BUILD_DOCUMENTATION_INDEX.md)

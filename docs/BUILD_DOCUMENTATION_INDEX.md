# Maia SDR Build Documentation Index

This index provides a comprehensive guide to all build system documentation for the Maia SDR project.

## Documentation Overview

The build documentation is organized into three main documents:

| Document | Purpose | Target Audience |
|----------|---------|-----------------|
| **BUILD_SYSTEMS.md** | Comprehensive guide to all build systems | Developers, maintainers |
| **BUILD_QUICK_REFERENCE.md** | Quick command reference | All users |
| **BUILD_ARCHITECTURE.md** | Architecture and flow diagrams | Architects, advanced developers |

## Quick Navigation

### For New Developers

**Start here:**
1. Read [BUILD_SYSTEMS.md § Development Environment Setup](BUILD_SYSTEMS.md#development-environment-setup)
2. Follow [BUILD_QUICK_REFERENCE.md § Quick Start Guide](BUILD_QUICK_REFERENCE.md#quick-start-guide)
3. Review [BUILD_ARCHITECTURE.md § Architecture Overview](BUILD_ARCHITECTURE.md#architecture-overview)

**Then explore:**
- Component-specific build processes
- CI/CD pipeline documentation
- Cross-compilation guides

### For Component Maintainers

**HDL Maintainers:**
- [BUILD_SYSTEMS.md § FPGA HDL Build System](BUILD_SYSTEMS.md#fpga-hdl-build-system)
- [BUILD_QUICK_REFERENCE.md § FPGA HDL](BUILD_QUICK_REFERENCE.md#fpga-hdl)
- [BUILD_ARCHITECTURE.md § FPGA HDL Build Flow](BUILD_ARCHITECTURE.md#fpga-hdl-build-flow)

**Rust Backend Maintainers:**
- [BUILD_SYSTEMS.md § Rust Components Build](BUILD_SYSTEMS.md#rust-components-build)
- [BUILD_QUICK_REFERENCE.md § Rust HTTP Server](BUILD_QUICK_REFERENCE.md#rust-http-server)
- [BUILD_ARCHITECTURE.md § Rust Cross-Compilation Flow](BUILD_ARCHITECTURE.md#rust-cross-compilation-flow)

**WASM Frontend Maintainers:**
- [BUILD_SYSTEMS.md § WASM Frontend Build](BUILD_SYSTEMS.md#wasm-frontend-build)
- [BUILD_QUICK_REFERENCE.md § WASM Frontend](BUILD_QUICK_REFERENCE.md#wasm-frontend)
- [BUILD_ARCHITECTURE.md § WASM Build Flow](BUILD_ARCHITECTURE.md#wasm-build-flow)

**Kernel Module Maintainers:**
- [BUILD_SYSTEMS.md § Kernel Module Build](BUILD_SYSTEMS.md#kernel-module-build)
- [BUILD_QUICK_REFERENCE.md § Kernel Module](BUILD_QUICK_REFERENCE.md#kernel-module)

### For CI/CD Maintainers

**Focus areas:**
- [BUILD_SYSTEMS.md § CI/CD Pipeline](BUILD_SYSTEMS.md#cicd-pipeline)
- [BUILD_ARCHITECTURE.md § CI/CD Pipeline Flow](BUILD_ARCHITECTURE.md#cicd-pipeline-flow)
- [BUILD_QUICK_REFERENCE.md § CI Simulation](BUILD_QUICK_REFERENCE.md#ci-simulation-local)

### For Release Managers

**Checklist:**
- [BUILD_SYSTEMS.md § Version Bumping](BUILD_SYSTEMS.md#version-bumping)
- [BUILD_QUICK_REFERENCE.md § Publishing Checklist](BUILD_QUICK_REFERENCE.md#publishing-checklist)

## Document Contents

### BUILD_SYSTEMS.md (Comprehensive Guide)

**Sections:**
1. Overview
   - Component overview
   - Build system technologies
2. FPGA HDL Build System
   - Architecture
   - Amaranth to Verilog conversion
   - IP core building
   - Complete FPGA projects
   - SVD generation
   - Testing (unittest and cocotb)
3. Rust Components Build
   - maia-httpd (HTTP server)
   - maia-pac (PAC generation)
   - maia-json (shared library)
4. WASM Frontend Build
   - wasm-pack usage
   - Configuration
   - Integration
5. Kernel Module Build
   - Makefile details
   - Module features
6. CI/CD Pipeline
   - Workflow files
   - Job descriptions
   - Publishing
7. Cross-Compilation for ARM
   - Target configuration
   - Custom Docker images
   - Compiler flags
8. Development Environment Setup
   - Prerequisites
   - Docker setup
   - IDE configuration
9. Troubleshooting
   - Common issues
   - Solutions
10. Build System Maintenance
    - Updating dependencies
    - Version management

### BUILD_QUICK_REFERENCE.md (Command Reference)

**Sections:**
1. Component Quick Links (table)
2. Common Build Commands
   - FPGA HDL
   - Rust HTTP Server
   - WASM Frontend
   - Kernel Module
   - PAC
   - JSON Library
3. Development Workflows
   - Full local build
   - ARM cross-compilation
   - FPGA complete build
   - PAC update
   - CI simulation
4. Docker Workflows
   - Development container
   - Cross-compilation
5. Environment Variables
6. File Locations
   - Build outputs
   - Configuration files
7. Version Information
8. Troubleshooting Commands
9. Performance Optimization
10. Publishing Checklist
11. Useful Aliases

### BUILD_ARCHITECTURE.md (Architecture Guide)

**Sections:**
1. Architecture Overview
   - Component dependency graph
   - Technology stack
2. Build Flow Diagrams
   - Complete firmware build
   - FPGA HDL build
   - Amaranth elaboration
   - PAC generation
   - Rust cross-compilation
   - WASM build
   - CI/CD pipeline
3. Build System Integration Points
   - HDL → PAC
   - PAC → httpd
   - JSON → httpd/WASM
   - WASM → httpd
   - Bitstream → Firmware
   - Kernel module → Firmware
4. Build Dependencies
   - External dependencies
   - Internal dependencies
5. Build Optimization Strategies
   - Parallel execution
   - Incremental builds
   - Caching
   - Build time comparison
6. Build System Limitations
   - Known constraints
   - Reproducibility
7. Build System Testing
   - Test levels
8. Future Enhancements

## Common Tasks by Documentation Section

### Build a Component

| Task | Quick Reference | Full Documentation | Architecture |
|------|----------------|-------------------|--------------|
| Build FPGA IP core | [Commands](BUILD_QUICK_REFERENCE.md#fpga-hdl) | [IP Core Build](BUILD_SYSTEMS.md#building-ip-cores) | [HDL Flow](BUILD_ARCHITECTURE.md#fpga-hdl-build-flow) |
| Build FPGA project | [Commands](BUILD_QUICK_REFERENCE.md#fpga-hdl) | [FPGA Projects](BUILD_SYSTEMS.md#building-complete-fpga-projects) | [HDL Flow](BUILD_ARCHITECTURE.md#fpga-hdl-build-flow) |
| Build Rust server | [Commands](BUILD_QUICK_REFERENCE.md#rust-http-server) | [Rust Build](BUILD_SYSTEMS.md#building-maia-httpd) | [Rust Flow](BUILD_ARCHITECTURE.md#rust-cross-compilation-flow) |
| Build WASM | [Commands](BUILD_QUICK_REFERENCE.md#wasm-frontend) | [WASM Build](BUILD_SYSTEMS.md#building-with-wasm-pack) | [WASM Flow](BUILD_ARCHITECTURE.md#wasm-build-flow) |
| Build kernel module | [Commands](BUILD_QUICK_REFERENCE.md#kernel-module) | [Kernel Build](BUILD_SYSTEMS.md#build-process) | [Integration](BUILD_ARCHITECTURE.md#build-system-integration-points) |

### Cross-Compile for ARM

| Task | Quick Reference | Full Documentation | Architecture |
|------|----------------|-------------------|--------------|
| Setup cross-compilation | [Commands](BUILD_QUICK_REFERENCE.md#cross-compilation-with-docker) | [Cross-Compilation Setup](BUILD_SYSTEMS.md#cross-compilation-for-arm) | [Cross Flow](BUILD_ARCHITECTURE.md#rust-cross-compilation-flow) |
| Build ARM binary | [Commands](BUILD_QUICK_REFERENCE.md#arm-cross-compilation-workflow) | [Cross Commands](BUILD_SYSTEMS.md#cross-compilation-commands) | [Integration](BUILD_ARCHITECTURE.md#rust-cross-compilation-flow) |

### Run Tests

| Task | Quick Reference | Full Documentation |
|------|----------------|-------------------|
| Run Python tests | [Commands](BUILD_QUICK_REFERENCE.md#fpga-hdl) | [Testing](BUILD_SYSTEMS.md#testing) |
| Run cocotb tests | [Commands](BUILD_QUICK_REFERENCE.md#fpga-hdl) | [Cocotb Tests](BUILD_SYSTEMS.md#cocotb-tests-mixed-amaranthverilog) |
| Run Rust tests | [Commands](BUILD_QUICK_REFERENCE.md#rust-http-server) | [Rust Build](BUILD_SYSTEMS.md#building-maia-httpd) |
| Run CI locally | [Commands](BUILD_QUICK_REFERENCE.md#ci-simulation-local) | [CI Pipeline](BUILD_SYSTEMS.md#cicd-pipeline) |

### Update Generated Code

| Task | Quick Reference | Full Documentation | Architecture |
|------|----------------|-------------------|--------------|
| Update PAC from SVD | [Workflow](BUILD_QUICK_REFERENCE.md#pac-update-workflow) | [PAC Build](BUILD_SYSTEMS.md#building-maia-pac) | [PAC Flow](BUILD_ARCHITECTURE.md#pac-generation-flow) |
| Generate SVD from HDL | [Commands](BUILD_QUICK_REFERENCE.md#fpga-hdl) | [SVD Generation](BUILD_SYSTEMS.md#svd-generation-for-pac) | [Integration](BUILD_ARCHITECTURE.md#1-hdl--pac-integration) |

### Deploy and Release

| Task | Quick Reference | Full Documentation |
|------|----------------|-------------------|
| Release checklist | [Checklist](BUILD_QUICK_REFERENCE.md#publishing-checklist) | [Publishing](BUILD_SYSTEMS.md#publishing-workflows) |
| Update versions | [Version Info](BUILD_QUICK_REFERENCE.md#version-information) | [Version Bumping](BUILD_SYSTEMS.md#version-bumping) |

## Troubleshooting Guide

### Build Errors

| Error Type | Quick Fix | Documentation |
|------------|-----------|---------------|
| Missing dependencies | [Fix Commands](BUILD_QUICK_REFERENCE.md#troubleshooting-commands) | [Prerequisites](BUILD_SYSTEMS.md#development-environment-setup) |
| Submodule issues | [Fix Commands](BUILD_QUICK_REFERENCE.md#fix-common-issues) | [Troubleshooting](BUILD_SYSTEMS.md#troubleshooting) |
| Cross-compilation fails | [Verify Prerequisites](BUILD_QUICK_REFERENCE.md#verify-prerequisites) | [Cross-Compilation](BUILD_SYSTEMS.md#cross-compilation-for-arm) |
| WASM build errors | [Fix Commands](BUILD_QUICK_REFERENCE.md#fix-common-issues) | [WASM Errors](BUILD_SYSTEMS.md#wasm-build-errors) |

### Performance Issues

| Issue | Solution | Documentation |
|-------|----------|---------------|
| Slow builds | [Performance Optimization](BUILD_QUICK_REFERENCE.md#performance-optimization) | [Optimization](BUILD_ARCHITECTURE.md#build-optimization-strategies) |
| Disk space | [Clean Everything](BUILD_QUICK_REFERENCE.md#clean-everything) | [Build Outputs](BUILD_QUICK_REFERENCE.md#build-outputs) |

## Additional Resources

### External Documentation

- **Amaranth HDL**: https://amaranth-lang.org/docs/
- **Cargo Book**: https://doc.rust-lang.org/cargo/
- **wasm-pack**: https://rustwasm.github.io/wasm-pack/
- **cross**: https://github.com/cross-rs/cross
- **Vivado**: https://www.xilinx.com/support/documentation/

### Project Documentation

- **Main README**: [../README.md](../README.md)
- **IP Cores Documentation**: [IP_CORES_AND_INTEGRATION.md](IP_CORES_AND_INTEGRATION.md)
- **httpd API Documentation**: [maia-httpd-api-documentation.md](maia-httpd-api-documentation.md)
- **WASM Architecture**: [wasm-architecture.md](wasm-architecture.md)
- **WebSocket Protocol**: [websocket-protocol.md](websocket-protocol.md)

### Online Resources

- **Maia SDR Website**: https://maia-sdr.org/
- **GitHub Repository**: https://github.com/maia-sdr/maia-sdr/
- **GitHub Issues**: https://github.com/maia-sdr/maia-sdr/issues
- **GitHub Discussions**: https://github.com/maia-sdr/maia-sdr/discussions

## Documentation Maintenance

### Updating This Documentation

When making changes to the build system, update the relevant documentation:

1. **Command changes**: Update BUILD_QUICK_REFERENCE.md
2. **Process changes**: Update BUILD_SYSTEMS.md
3. **Architecture changes**: Update BUILD_ARCHITECTURE.md
4. **New features**: Update all three documents as appropriate

### Review Schedule

Documentation should be reviewed:
- When major build system changes occur
- Before each release
- When new dependencies are added
- When CI/CD workflows are updated

---

## Quick Start for Common Scenarios

### Scenario 1: "I want to build everything locally"

1. Read: [BUILD_SYSTEMS.md § Development Environment Setup](BUILD_SYSTEMS.md#development-environment-setup)
2. Follow: [BUILD_QUICK_REFERENCE.md § Full Local Build](BUILD_QUICK_REFERENCE.md#full-local-build)
3. Troubleshoot: [BUILD_QUICK_REFERENCE.md § Verify Prerequisites](BUILD_QUICK_REFERENCE.md#verify-prerequisites)

### Scenario 2: "I modified the Amaranth HDL and need to update the PAC"

1. Follow: [BUILD_QUICK_REFERENCE.md § PAC Update Workflow](BUILD_QUICK_REFERENCE.md#pac-update-workflow)
2. Reference: [BUILD_SYSTEMS.md § Building maia-pac](BUILD_SYSTEMS.md#building-maia-pac)
3. Understand: [BUILD_ARCHITECTURE.md § PAC Generation Flow](BUILD_ARCHITECTURE.md#pac-generation-flow)

### Scenario 3: "I need to cross-compile for ARM"

1. Setup: [BUILD_SYSTEMS.md § Cross-Compilation for ARM](BUILD_SYSTEMS.md#cross-compilation-for-arm)
2. Commands: [BUILD_QUICK_REFERENCE.md § ARM Cross-Compilation Workflow](BUILD_QUICK_REFERENCE.md#arm-cross-compilation-workflow)
3. Architecture: [BUILD_ARCHITECTURE.md § Rust Cross-Compilation Flow](BUILD_ARCHITECTURE.md#rust-cross-compilation-flow)

### Scenario 4: "I'm working on the CI/CD pipeline"

1. Overview: [BUILD_SYSTEMS.md § CI/CD Pipeline](BUILD_SYSTEMS.md#cicd-pipeline)
2. Test locally: [BUILD_QUICK_REFERENCE.md § CI Simulation](BUILD_QUICK_REFERENCE.md#ci-simulation-local)
3. Flow: [BUILD_ARCHITECTURE.md § CI/CD Pipeline Flow](BUILD_ARCHITECTURE.md#cicd-pipeline-flow)

### Scenario 5: "I need to debug a build failure"

1. Check: [BUILD_QUICK_REFERENCE.md § Troubleshooting Commands](BUILD_QUICK_REFERENCE.md#troubleshooting-commands)
2. Diagnose: [BUILD_SYSTEMS.md § Troubleshooting](BUILD_SYSTEMS.md#troubleshooting)
3. Clean: [BUILD_QUICK_REFERENCE.md § Clean Everything](BUILD_QUICK_REFERENCE.md#clean-everything)

---

**Last Updated**: 2025-11-17  
**Documentation Version**: 1.0  
**Covers Maia SDR Version**: 0.12.0

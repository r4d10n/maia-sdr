# FM Modem User Guide

**Multichannel FM Reception and Transmission for Maia SDR**

Version 1.0 | Last Updated: November 2025

---

## Table of Contents

1. [Introduction](#introduction)
2. [Quick Start](#quick-start)
3. [Installation](#installation)
4. [Configuration](#configuration)
5. [Receiving FM Broadcasts](#receiving-fm-broadcasts)
6. [Transmitting FM Signals](#transmitting-fm-signals)
7. [Web Interface](#web-interface)
8. [Performance Tuning](#performance-tuning)
9. [Troubleshooting](#troubleshooting)
10. [Real-World Examples](#real-world-examples)
11. [FAQ](#faq)

---

## Introduction

The Maia SDR FM modem enables simultaneous reception and demodulation of multiple FM channels using a polyphase channelizer architecture. This allows you to monitor the entire FM broadcast band (88-108 MHz) and listen to multiple stations concurrently.

### Key Features

- **Multichannel Reception**: Receive up to 8 FM channels simultaneously
- **Wideband Processing**: Process 4.8 MHz bandwidth (covers entire FM band)
- **Real-time Audio**: Stream demodulated audio to your web browser
- **High Quality**: SINAD > 40 dB, broadcast FM quality
- **Low Latency**: < 100 ms end-to-end (FPGA → browser)
- **Stereo Support**: Full FM stereo with pilot tone decoding (optional)

### Hardware Requirements

- **Platform**: ADALM Pluto (Zynq-7010) or compatible
- **Memory**: 512 MB DDR3 (16 MB reserved for audio buffers)
- **Network**: 100 Mbps Ethernet or USB 2.0
- **Antenna**: Suitable FM antenna (88-108 MHz)

### Software Requirements

- **Firmware**: Maia SDR v0.12.0 or later
- **Browser**: Modern browser with Web Audio API support
  - Chrome 90+
  - Firefox 88+
  - Safari 14+

---

## Quick Start

### 5-Minute FM Reception

1. **Connect Your Pluto**
   ```bash
   # Connect via USB or Ethernet
   # Default IP: 192.168.2.1 (USB) or 192.168.1.10 (Ethernet)
   ```

2. **Access Web Interface**
   ```
   Open browser: http://192.168.2.1
   Navigate to: FM Modem tab
   ```

3. **Configure FM Receiver**
   - Set center frequency: `98.0 MHz` (middle of FM band)
   - Set sample rate: `4.8 MHz`
   - Enable FM modem: `ON`
   - Select channels: `8 channels`

4. **Tune to Station**
   - Click channel 3
   - Set frequency: `88.5 MHz` (or your local station)
   - Adjust volume
   - Click "Play" to start audio

5. **Listen!**
   - Audio streams to browser via WebSocket
   - Adjust volume, select different channels
   - Monitor spectrum and waterfall

---

## Installation

### Firmware Installation

1. **Download Latest Release**
   ```bash
   wget https://github.com/maia-sdr/maia-sdr/releases/latest/pluto.zip
   unzip pluto.zip
   ```

2. **Flash to Pluto**
   ```bash
   # Via DFU mode
   dfu-util -a firmware.dfu -D maia-sdr-pluto-v0.12.0.dfu

   # Or via SD card
   cp maia-sdr-pluto.frm /media/PLUTO/
   sync
   eject /media/PLUTO
   ```

3. **Verify Installation**
   ```bash
   ssh root@192.168.2.1
   cat /sys/kernel/debug/maia-sdr/version
   # Should show: v0.12.0 or later
   ```

### Web UI Installation

The web UI is included in the firmware. Access it at:
```
http://192.168.2.1
```

No additional installation required.

---

## Configuration

### FM Modem Configuration

#### Via Web Interface

1. **Open FM Modem Settings**
   ```
   Navigate to: Settings → FM Modem
   ```

2. **Basic Settings**
   - **Enable FM Modem**: ON
   - **Number of Channels**: 4, 8, or 16
   - **Channelizer FFT Size**: 32 (default)
   - **Polyphase Filter Length**: 16 taps (default)

3. **Demodulation Settings**
   - **FM Deviation**: 75 kHz (wideband) or 5 kHz (narrowband)
   - **De-emphasis**: 75 μs (North America) or 50 μs (Europe)
   - **Audio Bandwidth**: 15 kHz (wideband FM)
   - **Stereo Decode**: ON/OFF

4. **Audio Settings**
   - **Sample Rate**: 48 kHz (default)
   - **Buffer Size**: 1024 samples (default)
   - **Channels**: Mono or Stereo

#### Via HTTP API

```bash
# Enable FM modem
curl -X PATCH http://192.168.2.1/api/fm_modem \
  -H 'Content-Type: application/json' \
  -d '{
    "rx_enabled": true,
    "num_channels": 8,
    "channelizer": {
      "M": 32,
      "L": 16
    }
  }'

# Configure channel 0
curl -X PATCH http://192.168.2.1/api/fm_modem/channels/0 \
  -H 'Content-Type: application/json' \
  -d '{
    "enabled": true,
    "frequency": 88500000,
    "deviation": 75000,
    "deemphasis": "75us"
  }'
```

### ADC/DAC Configuration

The FM modem works with the AD9361 RF frontend:

```bash
# Set center frequency to middle of FM band
curl -X PATCH http://192.168.2.1/api/ad9361 \
  -H 'Content-Type: application/json' \
  -d '{
    "rx_lo_freq": 98000000,
    "rx_sampling_freq": 4800000,
    "rx_rf_bandwidth": 5000000
  }'
```

**Recommended Settings for FM Broadcast:**
- **RX LO Frequency**: 98 MHz (center of 88-108 MHz)
- **Sample Rate**: 4.8 MHz (covers entire FM band)
- **RF Bandwidth**: 5 MHz
- **Gain Mode**: AGC Fast Attack
- **Gain**: Auto (or manual 40-60 dB)

---

## Receiving FM Broadcasts

### Step-by-Step Guide

#### 1. Antenna Setup

For best results:
- Use a dipole antenna cut for ~100 MHz
- Length: ~1.5 meters (each element 75 cm)
- Orientation: Horizontal for best reception
- Location: Near window, elevated if possible

#### 2. Find Local Stations

```bash
# Scan FM band
curl http://192.168.2.1/api/fm_modem/scan \
  -X POST \
  -H 'Content-Type: application/json' \
  -d '{
    "start_freq": 88000000,
    "stop_freq": 108000000,
    "step": 200000
  }'

# Response includes detected stations
```

Web interface provides automatic scanning with visual display.

#### 3. Configure Channels

**Scenario: Listen to 4 FM stations**

Stations in your area:
- 88.5 MHz - Classical
- 91.5 MHz - News
- 95.5 MHz - Rock
- 101.1 MHz - Jazz

Configuration:
```json
{
  "center_freq": 95000000,
  "num_channels": 8,
  "channels": [
    {"id": 0, "freq": 88500000, "enabled": true},
    {"id": 1, "freq": 91500000, "enabled": true},
    {"id": 2, "freq": 95500000, "enabled": true},
    {"id": 3, "freq": 101100000, "enabled": true}
  ]
}
```

#### 4. Monitor Audio Quality

The web interface shows real-time quality metrics:
- **Signal Strength**: RSSI in dBm
- **SNR**: Signal-to-noise ratio
- **SINAD**: Signal to noise and distortion
- **Multipath**: Indicator for multipath interference
- **Pilot Lock**: Stereo pilot tone detected

**Target Values:**
- RSSI: > -80 dBm (good), > -60 dBm (excellent)
- SNR: > 30 dB (good), > 50 dB (excellent)
- SINAD: > 40 dB (broadcast quality)

#### 5. Adjust for Best Quality

If audio quality is poor:

1. **Check antenna**
   - Reorient for best signal
   - Move to better location
   - Check connections

2. **Adjust gain**
   ```bash
   curl -X PATCH http://192.168.2.1/api/ad9361 \
     -d '{"rx_gain": 50}'
   ```

3. **Fine-tune frequency**
   - Adjust ±5 kHz for best clarity
   - Some stations have frequency offset

4. **Change de-emphasis**
   - Try both 50 μs and 75 μs
   - Depends on broadcaster's settings

---

## Transmitting FM Signals

**Note**: FM transmission requires appropriate licensing in most jurisdictions. Ensure compliance with local regulations.

### Basic TX Setup

1. **Enable Transmitter**
   ```bash
   curl -X PATCH http://192.168.2.1/api/fm_modem \
     -H 'Content-Type: application/json' \
     -d '{
       "tx_enabled": true,
       "tx_power": -20
     }'
   ```

2. **Configure TX Channel**
   ```bash
   curl -X PATCH http://192.168.2.1/api/fm_modem/tx/0 \
     -H 'Content-Type: application/json' \
     -d '{
       "frequency": 107900000,
       "deviation": 75000,
       "preemphasis": "75us",
       "stereo": true
     }'
   ```

3. **Stream Audio**
   - Connect to WebSocket: `ws://192.168.2.1/fm_audio_tx`
   - Send PCM audio: 48 kHz, 16-bit, stereo
   - Format: Interleaved L/R samples

### Web Interface TX

1. Open FM Modem → Transmit tab
2. Select audio source:
   - Microphone (live)
   - File upload (MP3, WAV)
   - Line input (if available)
3. Set frequency and power
4. Click "Transmit"

### Safety Considerations

- **Start with low power**: -20 dBm (0.01 mW)
- **Use dummy load** for testing
- **Monitor for harmonics** with spectrum analyzer
- **Comply with regulations**: FCC Part 15 (US), etc.

---

## Web Interface

### Dashboard Overview

```
┌─────────────────────────────────────────────────────────────┐
│ Maia SDR - FM Modem                                         │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ Spectrum / Waterfall Display                         │  │
│  │                                                       │  │
│  │         [Frequency spectrum with channel markers]    │  │
│  │                                                       │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                             │
│  Channel Controls:                                         │
│  ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐ ┌─────┐         │
│  │ CH0 │ │ CH1 │ │ CH2 │ │ CH3 │ │ CH4 │ │ CH5 │ ...     │
│  │88.5 │ │91.5 │ │95.5 │ │     │ │     │ │     │         │
│  │ ▶ 🔇│ │ ⏸ 🔊│ │ ⏸ 🔊│ │  -  │ │  -  │ │  -  │         │
│  └─────┘ └─────┘ └─────┘ └─────┘ └─────┘ └─────┘         │
│                                                             │
│  Audio Controls:                                           │
│  Master Volume: ████████░░ 80%                            │
│  Output Device: [Browser Default        ▼]                │
│                                                             │
│  Status:                                                   │
│  ● FM Modem: Active | Channels: 3/8 | Latency: 45 ms     │
└─────────────────────────────────────────────────────────────┘
```

### Channel Controls

Each channel has:
- **Frequency**: Tune to station
- **Play/Pause**: Start/stop audio
- **Volume**: Per-channel volume (0-100%)
- **Mute**: Quick mute toggle
- **Solo**: Mute all others
- **Stereo**: Stereo indicator
- **Signal**: Signal strength meter

### Keyboard Shortcuts

- `Space`: Play/pause current channel
- `M`: Mute current channel
- `S`: Solo current channel
- `↑/↓`: Adjust volume
- `←/→`: Previous/next channel
- `1-8`: Select channel 1-8
- `F`: Toggle fullscreen

---

## Performance Tuning

### Optimizing Audio Quality

#### 1. Reduce Latency

For minimum latency (<50 ms):

```bash
# Use smaller audio buffers
curl -X PATCH http://192.168.2.1/api/fm_modem \
  -d '{
    "audio_buffer_size": 512,
    "audio_num_buffers": 2
  }'
```

Trade-off: Smaller buffers = more CPU usage, risk of dropouts

#### 2. Maximize Quality

For best audio quality (SINAD > 50 dB):

```bash
# Increase polyphase filter length
curl -X PATCH http://192.168.2.1/api/fm_modem \
  -d '{
    "channelizer": {
      "M": 32,
      "L": 32
    }
  }'
```

Trade-off: Longer filters = more DSP resources, higher latency

#### 3. Reduce CPU Usage

For minimal CPU load (<5%):

```bash
# Reduce number of active channels
curl -X PATCH http://192.168.2.1/api/fm_modem \
  -d '{
    "num_channels": 4,
    "channel_enable": 15
  }'
```

#### 4. Network Optimization

For unstable network connections:

```bash
# Increase buffer lookahead
curl -X PATCH http://192.168.2.1/api/fm_modem \
  -d '{
    "audio_num_buffers": 8,
    "websocket_buffer_ms": 200
  }'
```

### Resource Monitoring

Monitor system resources:

```bash
# CPU usage
cat /proc/loadavg

# Memory usage
free -h

# FPGA resources
cat /sys/kernel/debug/maia-sdr/fpga_temp
cat /sys/kernel/debug/maia-sdr/fpga_resources

# Network bandwidth
iftop -i eth0
```

---

## Troubleshooting

### Common Issues

#### No Audio Output

**Symptoms**: FM modem enabled, channel active, but no audio in browser

**Solutions**:

1. **Check browser permissions**
   - Allow audio playback
   - Check browser console for errors

2. **Verify WebSocket connection**
   ```bash
   # Check WebSocket status
   curl http://192.168.2.1/api/fm_modem/websocket
   ```

3. **Check DMA status**
   ```bash
   cat /sys/kernel/debug/maia-sdr/audio_dma_status
   # Should show: active, no overflow
   ```

4. **Restart audio streaming**
   - Disable/enable channel in web UI
   - Refresh browser page

#### Poor Audio Quality

**Symptoms**: Audio is distorted, noisy, or garbled

**Solutions**:

1. **Check signal strength**
   - RSSI should be > -80 dBm
   - If weak, adjust antenna or gain

2. **Verify frequency**
   - Fine-tune ±5 kHz
   - Check for frequency offset

3. **Adjust de-emphasis**
   ```bash
   # Try different de-emphasis
   curl -X PATCH http://192.168.2.1/api/fm_modem/channels/0 \
     -d '{"deemphasis": "50us"}'
   ```

4. **Check for overload**
   ```bash
   cat /sys/kernel/debug/maia-sdr/ad9361_rssi
   # If > -10 dBm, reduce gain
   ```

#### Choppy or Stuttering Audio

**Symptoms**: Audio plays but with interruptions

**Solutions**:

1. **Check network bandwidth**
   ```bash
   iftop -i eth0
   # Should show steady ~800 kbps for 8 channels
   ```

2. **Increase buffer size**
   ```bash
   curl -X PATCH http://192.168.2.1/api/fm_modem \
     -d '{"audio_buffer_size": 2048}'
   ```

3. **Reduce number of channels**
   - Disable unused channels
   - Free up bandwidth and CPU

4. **Check for DMA overflow**
   ```bash
   cat /sys/kernel/debug/maia-sdr/audio_dma_overflow
   # Should be 0
   ```

#### FM Modem Won't Enable

**Symptoms**: Cannot enable FM modem, error in web UI

**Solutions**:

1. **Check FPGA configuration**
   ```bash
   cat /sys/kernel/debug/maia-sdr/fpga_status
   # Should show: configured, no errors
   ```

2. **Verify firmware version**
   ```bash
   cat /sys/kernel/debug/maia-sdr/version
   # Must be v0.12.0 or later
   ```

3. **Check kernel module**
   ```bash
   lsmod | grep maia
   # Should show: maia_sdr, maia_audio
   ```

4. **Restart maia-httpd**
   ```bash
   systemctl restart maia-httpd
   ```

### Diagnostic Commands

```bash
# Full system status
curl http://192.168.2.1/api/status

# FM modem status
curl http://192.168.2.1/api/fm_modem

# Channel status
curl http://192.168.2.1/api/fm_modem/channels

# FPGA registers
cat /sys/kernel/debug/maia-sdr/registers

# Kernel log
dmesg | grep maia

# Application log
journalctl -u maia-httpd -f
```

---

## Real-World Examples

### Example 1: Monitor Entire FM Band

**Scenario**: Monitor all FM stations in your city (88-108 MHz)

**Setup**:
```bash
# Configure for maximum coverage
curl -X PATCH http://192.168.2.1/api/ad9361 \
  -d '{
    "rx_lo_freq": 98000000,
    "rx_sampling_freq": 4800000
  }'

curl -X PATCH http://192.168.2.1/api/fm_modem \
  -d '{
    "rx_enabled": true,
    "num_channels": 16,
    "scan_mode": true
  }'
```

**Result**: Web UI shows all active stations with signal strength

### Example 2: Portable FM Receiver

**Scenario**: Use Pluto as car FM receiver with multiple presets

**Setup**:
```bash
# Save favorite stations
curl -X POST http://192.168.2.1/api/fm_modem/presets \
  -d '{
    "name": "Favorites",
    "channels": [
      {"freq": 88500000, "name": "Classical"},
      {"freq": 91500000, "name": "News"},
      {"freq": 95500000, "name": "Rock"},
      {"freq": 101100000, "name": "Jazz"}
    ]
  }'

# Load preset
curl -X GET http://192.168.2.1/api/fm_modem/presets/Favorites
```

### Example 3: FM Broadcast Monitor

**Scenario**: 24/7 monitoring of broadcast quality

**Setup**:
```bash
# Enable logging
curl -X PATCH http://192.168.2.1/api/fm_modem \
  -d '{
    "logging": {
      "enabled": true,
      "metrics": ["rssi", "snr", "sinad", "pilot"],
      "interval": 60
    }
  }'

# Retrieve logs
curl http://192.168.2.1/api/fm_modem/logs \
  > fm_quality_$(date +%Y%m%d).csv
```

### Example 4: Low-Power FM Transmitter

**Scenario**: Personal FM transmitter for phone → car radio (within regulations)

**Setup**:
```bash
# Configure low-power TX
curl -X PATCH http://192.168.2.1/api/fm_modem \
  -d '{
    "tx_enabled": true,
    "tx_power": -20,
    "tx_channels": [{
      "freq": 87500000,
      "deviation": 75000,
      "stereo": true
    }]
  }'

# Stream from phone via WebSocket
# Use mobile app or web interface
```

---

## FAQ

### General Questions

**Q: How many channels can I receive simultaneously?**
A: Up to 8 channels on Zynq-7010 (Pluto), up to 16 on Zynq-7020.

**Q: What's the audio quality like?**
A: Broadcast FM quality, SINAD > 40 dB with good signal.

**Q: Can I receive stereo FM?**
A: Yes, stereo decoding is supported (with pilot tone).

**Q: What's the latency?**
A: Typically 50-100 ms end-to-end (FPGA → browser).

### Technical Questions

**Q: What channelizer algorithm is used?**
A: Polyphase filterbank (PFB) with FFT.

**Q: What FM demodulator is used?**
A: Arctangent discriminator with CORDIC.

**Q: How much bandwidth does audio streaming use?**
A: ~96 kB/s per channel (768 kbps for 8 channels).

**Q: Can I use this with GNU Radio?**
A: Yes, via ZMQ or network streaming.

### Compatibility Questions

**Q: Does this work with PlutoSDR+?**
A: Yes, and supports more channels (Zynq-7020).

**Q: Can I use with USRP/HackRF?**
A: Not directly, but firmware can be adapted.

**Q: Does it work on Raspberry Pi?**
A: No, requires FPGA for real-time processing.

---

## Additional Resources

### Documentation
- [FM Modem API Reference](FM_MODEM_API.md)
- [FM Modem Architecture](FM_MODEM_ARCHITECTURE.md)
- [Maia SDR Main Documentation](README.md)

### Community
- GitHub: https://github.com/maia-sdr/maia-sdr
- Discord: https://discord.gg/maia-sdr
- Forum: https://forum.maia-sdr.org

### Support
- Issues: https://github.com/maia-sdr/maia-sdr/issues
- Email: support@maia-sdr.org

---

**Document Version**: 1.0
**Last Updated**: November 2025
**Copyright**: Maia SDR Project, MIT License

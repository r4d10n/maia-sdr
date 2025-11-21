# FM Modem API Reference

**HTTP REST API and WebSocket Protocol for Maia SDR FM Modem**

Version 1.0 | Last Updated: November 2025

---

## Table of Contents

1. [Overview](#overview)
2. [Authentication](#authentication)
3. [HTTP REST API](#http-rest-api)
4. [WebSocket Protocol](#websocket-protocol)
5. [Data Formats](#data-formats)
6. [Error Handling](#error-handling)
7. [Code Examples](#code-examples)
8. [Rate Limits](#rate-limits)

---

## Overview

The FM Modem API provides programmatic control and monitoring of the multichannel FM receiver/transmitter. The API consists of:

- **HTTP REST API**: Configuration and control
- **WebSocket Streams**: Real-time audio and telemetry data

### Base URL

```
http://<pluto-ip>/api/fm_modem
```

Default IPs:
- USB: `http://192.168.2.1/api/fm_modem`
- Ethernet: `http://192.168.1.10/api/fm_modem`

### Content Type

All HTTP requests and responses use JSON:
```
Content-Type: application/json
```

---

## Authentication

### API Key (Optional)

If authentication is enabled:

```bash
curl -H "Authorization: Bearer <api-key>" \
  http://192.168.2.1/api/fm_modem
```

Generate API key:
```bash
curl -X POST http://192.168.2.1/api/auth/key \
  -u admin:password
```

---

## HTTP REST API

### FM Modem Status

#### GET /api/fm_modem

Get current FM modem status and configuration.

**Request:**
```bash
curl http://192.168.2.1/api/fm_modem
```

**Response:**
```json
{
  "rx_enabled": true,
  "tx_enabled": false,
  "num_channels": 8,
  "channelizer": {
    "M": 32,
    "L": 16,
    "input_rate": 4800000,
    "channel_rate": 150000,
    "channel_spacing": 150000
  },
  "demod_config": {
    "deviation": 75000,
    "deemphasis": "75us",
    "audio_rate": 48000,
    "stereo_enabled": true
  },
  "audio_dma": {
    "buffer_size": 4096,
    "num_buffers": 4,
    "current_buffer": 2,
    "overflow": false,
    "bytes_written": 2048576
  },
  "active_channels": 3,
  "status": "active",
  "latency_ms": 48.2,
  "cpu_usage": 8.5
}
```

**Status Codes:**
- `200 OK`: Success
- `404 Not Found`: FM modem not available
- `500 Internal Server Error`: Hardware error

---

#### PATCH /api/fm_modem

Update FM modem configuration.

**Request:**
```bash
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
```

**Parameters:**

| Field | Type | Description | Default |
|-------|------|-------------|---------|
| `rx_enabled` | boolean | Enable RX path | `false` |
| `tx_enabled` | boolean | Enable TX path | `false` |
| `num_channels` | integer | Number of channels (1-16) | `8` |
| `channelizer.M` | integer | FFT size (4, 8, 16, 32, 64) | `32` |
| `channelizer.L` | integer | Filter length (8-32) | `16` |
| `demod_config.deviation` | integer | FM deviation (Hz) | `75000` |
| `demod_config.deemphasis` | string | De-emphasis ("50us", "75us", "none") | `"75us"` |
| `demod_config.stereo_enabled` | boolean | Enable stereo decode | `true` |

**Response:**
```json
{
  "status": "updated",
  "config": { /* updated configuration */ }
}
```

**Status Codes:**
- `200 OK`: Configuration updated
- `400 Bad Request`: Invalid parameters
- `409 Conflict`: Cannot update while active

---

### Channel Management

#### GET /api/fm_modem/channels

List all FM channels.

**Request:**
```bash
curl http://192.168.2.1/api/fm_modem/channels
```

**Response:**
```json
{
  "channels": [
    {
      "id": 0,
      "enabled": true,
      "frequency": 88500000,
      "deviation": 75000,
      "deemphasis": "75us",
      "stereo": true,
      "squelch": -100,
      "volume": 1.0,
      "muted": false,
      "status": {
        "rssi": -65.2,
        "snr": 48.5,
        "sinad": 45.8,
        "pilot_lock": true,
        "multipath": 0.12
      }
    },
    {
      "id": 1,
      "enabled": false,
      /* ... */
    }
  ]
}
```

---

#### GET /api/fm_modem/channels/:id

Get specific channel configuration and status.

**Request:**
```bash
curl http://192.168.2.1/api/fm_modem/channels/0
```

**Response:**
```json
{
  "id": 0,
  "enabled": true,
  "frequency": 88500000,
  "deviation": 75000,
  "deemphasis": "75us",
  "stereo": true,
  "squelch": -100,
  "volume": 1.0,
  "muted": false,
  "status": {
    "rssi": -65.2,
    "snr": 48.5,
    "sinad": 45.8,
    "pilot_lock": true,
    "multipath": 0.12,
    "audio_peak": 0.75
  }
}
```

**Status Codes:**
- `200 OK`: Success
- `404 Not Found`: Channel not found

---

#### PATCH /api/fm_modem/channels/:id

Update channel configuration.

**Request:**
```bash
curl -X PATCH http://192.168.2.1/api/fm_modem/channels/0 \
  -H 'Content-Type: application/json' \
  -d '{
    "enabled": true,
    "frequency": 88500000,
    "volume": 0.8,
    "muted": false
  }'
```

**Parameters:**

| Field | Type | Range | Description |
|-------|------|-------|-------------|
| `enabled` | boolean | - | Enable channel |
| `frequency` | integer | 87500000-108000000 | Frequency (Hz) |
| `deviation` | integer | 5000-75000 | FM deviation (Hz) |
| `deemphasis` | string | "50us", "75us", "none" | De-emphasis filter |
| `stereo` | boolean | - | Enable stereo |
| `squelch` | float | -120.0 - 0.0 | Squelch threshold (dBm) |
| `volume` | float | 0.0 - 2.0 | Volume gain |
| `muted` | boolean | - | Mute channel |

**Response:**
```json
{
  "status": "updated",
  "channel": { /* updated channel config */ }
}
```

**Status Codes:**
- `200 OK`: Updated successfully
- `400 Bad Request`: Invalid parameters
- `404 Not Found`: Channel not found

---

### Scanning

#### POST /api/fm_modem/scan

Scan FM band for active stations.

**Request:**
```bash
curl -X POST http://192.168.2.1/api/fm_modem/scan \
  -H 'Content-Type: application/json' \
  -d '{
    "start_freq": 88000000,
    "stop_freq": 108000000,
    "step": 200000,
    "threshold": -90
  }'
```

**Parameters:**

| Field | Type | Description | Default |
|-------|------|-------------|---------|
| `start_freq` | integer | Start frequency (Hz) | `87500000` |
| `stop_freq` | integer | Stop frequency (Hz) | `108000000` |
| `step` | integer | Step size (Hz) | `200000` |
| `threshold` | float | RSSI threshold (dBm) | `-90` |

**Response:**
```json
{
  "scan_id": "scan-20251121-123456",
  "status": "in_progress",
  "progress": 0.0,
  "stations": []
}
```

**Poll for results:**
```bash
curl http://192.168.2.1/api/fm_modem/scan/scan-20251121-123456
```

**Final Response:**
```json
{
  "scan_id": "scan-20251121-123456",
  "status": "completed",
  "progress": 1.0,
  "stations": [
    {
      "frequency": 88500000,
      "rssi": -65.2,
      "name": "Classical FM",
      "rds": {
        "pi": "0x1234",
        "ps": "CLASSICAL",
        "rt": "Your Classical Music Station"
      }
    },
    {
      "frequency": 91500000,
      "rssi": -72.8,
      "name": "News Radio",
      "rds": null
    }
  ]
}
```

**Status Codes:**
- `202 Accepted`: Scan started
- `200 OK`: Scan completed
- `409 Conflict`: Scan already in progress

---

### Presets

#### GET /api/fm_modem/presets

List saved presets.

**Response:**
```json
{
  "presets": [
    {
      "name": "Favorites",
      "channels": [
        {"freq": 88500000, "name": "Classical"},
        {"freq": 91500000, "name": "News"}
      ]
    }
  ]
}
```

---

#### POST /api/fm_modem/presets

Save new preset.

**Request:**
```bash
curl -X POST http://192.168.2.1/api/fm_modem/presets \
  -H 'Content-Type: application/json' \
  -d '{
    "name": "Morning Commute",
    "channels": [
      {"freq": 88500000, "name": "Classical"},
      {"freq": 91500000, "name": "News"},
      {"freq": 95500000, "name": "Traffic"}
    ]
  }'
```

**Response:**
```json
{
  "status": "created",
  "preset": { /* saved preset */ }
}
```

---

#### GET /api/fm_modem/presets/:name

Load preset.

**Request:**
```bash
curl http://192.168.2.1/api/fm_modem/presets/Favorites
```

**Response:**
```json
{
  "status": "loaded",
  "channels": [ /* channel configuration applied */ ]
}
```

---

### Transmit (TX) Control

#### GET /api/fm_modem/tx

Get TX status.

**Response:**
```json
{
  "enabled": false,
  "power_dbm": -20,
  "channels": [
    {
      "id": 0,
      "enabled": false,
      "frequency": 107900000,
      "deviation": 75000,
      "preemphasis": "75us",
      "stereo": true
    }
  ]
}
```

---

#### PATCH /api/fm_modem/tx

Configure TX.

**Request:**
```bash
curl -X PATCH http://192.168.2.1/api/fm_modem/tx \
  -H 'Content-Type: application/json' \
  -d '{
    "enabled": true,
    "power_dbm": -20,
    "channels": [{
      "id": 0,
      "enabled": true,
      "frequency": 107900000,
      "deviation": 75000
    }]
  }'
```

**Parameters:**

| Field | Type | Range | Description |
|-------|------|-------|-------------|
| `enabled` | boolean | - | Enable TX |
| `power_dbm` | float | -30 - 0 | TX power (dBm) |
| `channels[].frequency` | integer | 87500000-108000000 | TX frequency |
| `channels[].deviation` | integer | 5000-75000 | FM deviation |
| `channels[].preemphasis` | string | "50us", "75us", "none" | Pre-emphasis |
| `channels[].stereo` | boolean | - | Stereo encode |

**Response:**
```json
{
  "status": "updated",
  "tx": { /* updated TX config */ }
}
```

---

### Logs and Telemetry

#### GET /api/fm_modem/logs

Get FM modem logs.

**Request:**
```bash
curl "http://192.168.2.1/api/fm_modem/logs?start=2025-11-20T00:00:00Z&end=2025-11-21T00:00:00Z"
```

**Query Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `start` | ISO8601 | Start time |
| `end` | ISO8601 | End time |
| `channel` | integer | Filter by channel |
| `metric` | string | Filter by metric (rssi, snr, sinad) |
| `format` | string | Output format (json, csv) |

**Response (JSON):**
```json
{
  "logs": [
    {
      "timestamp": "2025-11-21T12:34:56Z",
      "channel": 0,
      "rssi": -65.2,
      "snr": 48.5,
      "sinad": 45.8
    }
  ]
}
```

**Response (CSV):**
```csv
timestamp,channel,rssi,snr,sinad
2025-11-21T12:34:56Z,0,-65.2,48.5,45.8
```

---

## WebSocket Protocol

### Audio Stream (RX)

#### Connection

```javascript
const ws = new WebSocket('ws://192.168.2.1/fm_audio');
```

#### Message Format

**Header (4 bytes):**
```
[magic] [num_channels] [sample_rate_khz] [bits_per_sample]
0xAA    8              48                 16
```

**Audio Data:**
```
Interleaved PCM samples (little-endian)
[ch0_L] [ch0_H] [ch1_L] [ch1_H] [ch2_L] [ch2_H] ...
```

**Example:**
```javascript
ws.onmessage = (event) => {
  const data = new Uint8Array(event.data);

  // Parse header
  const magic = data[0];
  const numChannels = data[1];
  const sampleRateKhz = data[2];
  const bitsPerSample = data[3];

  // Parse audio
  const audioData = new Int16Array(
    data.buffer,
    4,  // skip header
    (data.byteLength - 4) / 2
  );

  // De-interleave channels
  const channels = [];
  for (let ch = 0; ch < numChannels; ch++) {
    const channel = [];
    for (let i = ch; i < audioData.length; i += numChannels) {
      channel.push(audioData[i]);
    }
    channels.push(channel);
  }

  // Play audio
  playAudio(channels, sampleRateKhz * 1000);
};
```

---

### Audio Stream (TX)

#### Connection

```javascript
const ws = new WebSocket('ws://192.168.2.1/fm_audio_tx');
```

#### Message Format

Same format as RX, but client sends audio to server.

**Example:**
```javascript
// Generate audio (48 kHz, 16-bit, 2 channels)
const sampleRate = 48000;
const numChannels = 2;
const numSamples = 1024;

// Create header
const header = new Uint8Array([0xAA, numChannels, 48, 16]);

// Create audio data
const audioData = new Int16Array(numSamples * numChannels);
for (let i = 0; i < numSamples; i++) {
  audioData[i * 2] = Math.sin(2 * Math.PI * 1000 * i / sampleRate) * 16384;  // L
  audioData[i * 2 + 1] = audioData[i * 2];  // R
}

// Combine header and audio
const message = new Uint8Array(4 + audioData.byteLength);
message.set(header, 0);
message.set(new Uint8Array(audioData.buffer), 4);

// Send
ws.send(message.buffer);
```

---

### Telemetry Stream

#### Connection

```javascript
const ws = new WebSocket('ws://192.168.2.1/fm_telemetry');
```

#### Message Format (JSON)

```json
{
  "timestamp": 1637501696123,
  "channels": [
    {
      "id": 0,
      "rssi": -65.2,
      "snr": 48.5,
      "sinad": 45.8,
      "pilot_lock": true,
      "audio_peak": 0.75
    }
  ]
}
```

**Update Rate**: 10 Hz (configurable)

---

## Data Formats

### Frequency

All frequencies in Hz (integer):
```json
{
  "frequency": 88500000  // 88.5 MHz
}
```

### Power Levels

RSSI and power in dBm (float):
```json
{
  "rssi": -65.2,
  "tx_power": -20.0
}
```

### Audio Volume

Volume as linear gain (0.0 - 2.0):
```json
{
  "volume": 1.0  // Unity gain (0 dB)
}
```

### Timestamps

ISO 8601 format (UTC):
```json
{
  "timestamp": "2025-11-21T12:34:56.789Z"
}
```

### Audio Format

PCM specification:
```json
{
  "sample_rate": 48000,
  "bits_per_sample": 16,
  "channels": 2,
  "encoding": "pcm_s16le"
}
```

---

## Error Handling

### HTTP Error Responses

All errors return JSON:
```json
{
  "error": {
    "code": "INVALID_FREQUENCY",
    "message": "Frequency 110000000 Hz out of range (87.5-108 MHz)",
    "details": {
      "min_freq": 87500000,
      "max_freq": 108000000,
      "provided": 110000000
    }
  }
}
```

### Common Error Codes

| Code | HTTP Status | Description |
|------|-------------|-------------|
| `INVALID_FREQUENCY` | 400 | Frequency out of range |
| `INVALID_DEVIATION` | 400 | Deviation out of range |
| `CHANNEL_NOT_FOUND` | 404 | Channel ID not found |
| `FM_MODEM_DISABLED` | 409 | FM modem not enabled |
| `SCAN_IN_PROGRESS` | 409 | Scan already running |
| `DMA_OVERFLOW` | 500 | Audio DMA overflow |
| `FPGA_ERROR` | 500 | FPGA communication error |

### WebSocket Errors

Connection errors:
```javascript
ws.onerror = (error) => {
  console.error('WebSocket error:', error);
};

ws.onclose = (event) => {
  if (!event.wasClean) {
    console.error('Connection closed unexpectedly:', event.code);
  }
};
```

**Close Codes:**

| Code | Description |
|------|-------------|
| 1000 | Normal closure |
| 1001 | Going away (server restart) |
| 1006 | Abnormal closure (connection lost) |
| 1011 | Server error |

---

## Code Examples

### Python Example

```python
import requests
import json

# FM Modem configuration
base_url = 'http://192.168.2.1/api/fm_modem'

# Enable FM modem with 4 channels
config = {
    'rx_enabled': True,
    'num_channels': 4,
    'channelizer': {
        'M': 32,
        'L': 16
    }
}

response = requests.patch(base_url, json=config)
print(f"Status: {response.status_code}")
print(f"Config: {json.dumps(response.json(), indent=2)}")

# Configure channel 0
channel_config = {
    'enabled': True,
    'frequency': 88500000,
    'volume': 0.8,
    'muted': False
}

response = requests.patch(f'{base_url}/channels/0', json=channel_config)
print(f"Channel 0: {json.dumps(response.json(), indent=2)}")

# Get channel status
response = requests.get(f'{base_url}/channels/0')
status = response.json()
print(f"RSSI: {status['status']['rssi']} dBm")
print(f"SNR: {status['status']['snr']} dB")
```

### JavaScript Example

```javascript
// FM Modem API client
class FmModemClient {
  constructor(baseUrl = 'http://192.168.2.1/api/fm_modem') {
    this.baseUrl = baseUrl;
  }

  async getStatus() {
    const response = await fetch(this.baseUrl);
    return response.json();
  }

  async updateConfig(config) {
    const response = await fetch(this.baseUrl, {
      method: 'PATCH',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(config)
    });
    return response.json();
  }

  async getChannel(id) {
    const response = await fetch(`${this.baseUrl}/channels/${id}`);
    return response.json();
  }

  async updateChannel(id, config) {
    const response = await fetch(`${this.baseUrl}/channels/${id}`, {
      method: 'PATCH',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(config)
    });
    return response.json();
  }

  connectAudioStream() {
    const ws = new WebSocket('ws://192.168.2.1/fm_audio');

    ws.onopen = () => console.log('Audio stream connected');
    ws.onerror = (error) => console.error('Audio error:', error);

    return ws;
  }
}

// Usage
const client = new FmModemClient();

// Enable FM modem
await client.updateConfig({
  rx_enabled: true,
  num_channels: 8
});

// Tune channel 0 to 88.5 MHz
await client.updateChannel(0, {
  enabled: true,
  frequency: 88500000,
  volume: 0.8
});

// Connect audio stream
const audioWs = client.connectAudioStream();
audioWs.onmessage = (event) => {
  // Process audio data
  const audioData = new Uint8Array(event.data);
  // ... play audio
};
```

### Rust Example

```rust
use reqwest;
use serde::{Deserialize, Serialize};

#[derive(Serialize)]
struct FmModemConfig {
    rx_enabled: bool,
    num_channels: u8,
}

#[derive(Serialize)]
struct ChannelConfig {
    enabled: bool,
    frequency: u32,
    volume: f32,
}

#[derive(Deserialize)]
struct ChannelStatus {
    rssi: f32,
    snr: f32,
    sinad: f32,
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let client = reqwest::Client::new();
    let base_url = "http://192.168.2.1/api/fm_modem";

    // Enable FM modem
    let config = FmModemConfig {
        rx_enabled: true,
        num_channels: 8,
    };

    let response = client
        .patch(base_url)
        .json(&config)
        .send()
        .await?;

    println!("FM Modem enabled: {}", response.status().is_success());

    // Configure channel
    let channel_config = ChannelConfig {
        enabled: true,
        frequency: 88_500_000,
        volume: 0.8,
    };

    client
        .patch(&format!("{}/channels/0", base_url))
        .json(&channel_config)
        .send()
        .await?;

    // Get status
    let status: ChannelStatus = client
        .get(&format!("{}/channels/0", base_url))
        .send()
        .await?
        .json()
        .await?;

    println!("RSSI: {} dBm", status.rssi);
    println!("SNR: {} dB", status.snr);

    Ok(())
}
```

---

## Rate Limits

### HTTP API

- **Rate Limit**: 100 requests/minute per IP
- **Burst**: Up to 10 requests/second
- **Headers**:
  ```
  X-RateLimit-Limit: 100
  X-RateLimit-Remaining: 95
  X-RateLimit-Reset: 1637501760
  ```

### WebSocket

- **Connection Limit**: 5 concurrent connections per IP
- **Message Rate**: Unlimited (server throttles as needed)
- **Bandwidth**: ~1 Mbps per audio stream

---

## Additional Resources

- [FM Modem User Guide](FM_MODEM_USER_GUIDE.md)
- [FM Modem Architecture](FM_MODEM_ARCHITECTURE.md)
- [Main API Documentation](maia-httpd-api-documentation.md)

---

**Document Version**: 1.0
**Last Updated**: November 2025
**Copyright**: Maia SDR Project, MIT License

//! FM modem audio streaming.
//!
//! This module implements WebSocket endpoints for streaming FM audio to and from
//! the browser. It provides two endpoints:
//! - `/fm_audio` - RX audio stream (FPGA → browser)
//! - `/fm_audio_tx` - TX audio stream (browser → FPGA)
//!
//! The audio format uses binary WebSocket frames with a 4-byte header followed by
//! interleaved 16-bit PCM samples (little-endian).

use anyhow::Result;
use axum::{
    extract::{
        State,
        ws::{Message, WebSocket, WebSocketUpgrade},
    },
    response::Response,
};
use bytes::{Bytes, BytesMut, BufMut};
use futures::{stream::StreamExt, SinkExt};
use tokio::sync::broadcast;
use tokio_stream::wrappers::{BroadcastStream, errors::BroadcastStreamRecvError};
use tracing::Instrument;

// Audio format constants
const AUDIO_MAGIC: u8 = 0xAA; // Magic byte to identify audio packets
const AUDIO_SAMPLE_RATE_KHZ: u8 = 48; // 48 kHz sample rate
const AUDIO_BITS_PER_SAMPLE: u8 = 16; // 16-bit PCM

/// Audio packet header (4 bytes).
///
/// Format: [magic, num_channels, sample_rate_khz, bits_per_sample]
#[derive(Debug, Clone, Copy)]
pub struct AudioHeader {
    pub magic: u8,
    pub num_channels: u8,
    pub sample_rate_khz: u8,
    pub bits_per_sample: u8,
}

impl AudioHeader {
    /// Creates a new audio header.
    pub fn new(num_channels: u8) -> AudioHeader {
        AudioHeader {
            magic: AUDIO_MAGIC,
            num_channels,
            sample_rate_khz: AUDIO_SAMPLE_RATE_KHZ,
            bits_per_sample: AUDIO_BITS_PER_SAMPLE,
        }
    }

    /// Serializes the header to bytes.
    pub fn to_bytes(&self) -> [u8; 4] {
        [
            self.magic,
            self.num_channels,
            self.sample_rate_khz,
            self.bits_per_sample,
        ]
    }

    /// Deserializes a header from bytes.
    pub fn from_bytes(bytes: &[u8]) -> Result<AudioHeader> {
        if bytes.len() < 4 {
            anyhow::bail!("header too short: expected 4 bytes, got {}", bytes.len());
        }
        let header = AudioHeader {
            magic: bytes[0],
            num_channels: bytes[1],
            sample_rate_khz: bytes[2],
            bits_per_sample: bytes[3],
        };
        if header.magic != AUDIO_MAGIC {
            anyhow::bail!("invalid magic byte: expected {:#02x}, got {:#02x}",
                AUDIO_MAGIC, header.magic);
        }
        Ok(header)
    }
}

/// Encodes interleaved PCM audio samples into a binary WebSocket message.
///
/// The format is:
/// - 4-byte header: [magic, num_channels, sample_rate_khz, bits_per_sample]
/// - Interleaved 16-bit PCM samples (little-endian)
///
/// For example, stereo audio: [header][L0_lo, L0_hi, R0_lo, R0_hi, L1_lo, L1_hi, R1_lo, R1_hi, ...]
pub fn encode_audio_packet(num_channels: u8, samples: &[i16]) -> Bytes {
    let header = AudioHeader::new(num_channels);
    let mut buf = BytesMut::with_capacity(4 + samples.len() * 2);

    // Write header
    buf.put_slice(&header.to_bytes());

    // Write samples (little-endian)
    for &sample in samples {
        buf.put_i16_le(sample);
    }

    buf.freeze()
}

/// Decodes a binary WebSocket message into audio header and PCM samples.
///
/// Returns the header and a slice of the raw audio data (interleaved 16-bit PCM).
pub fn decode_audio_packet(data: &[u8]) -> Result<(AudioHeader, Vec<i16>)> {
    if data.len() < 4 {
        anyhow::bail!("packet too short: expected at least 4 bytes, got {}", data.len());
    }

    let header = AudioHeader::from_bytes(&data[0..4])?;

    // Validate that the data length is valid for 16-bit samples
    let audio_data = &data[4..];
    if audio_data.len() % 2 != 0 {
        anyhow::bail!("invalid audio data length: {} is not divisible by 2", audio_data.len());
    }

    // Decode 16-bit little-endian samples
    let mut samples = Vec::with_capacity(audio_data.len() / 2);
    for chunk in audio_data.chunks_exact(2) {
        let sample = i16::from_le_bytes([chunk[0], chunk[1]]);
        samples.push(sample);
    }

    // Validate sample count is divisible by number of channels
    if samples.len() % header.num_channels as usize != 0 {
        anyhow::bail!(
            "sample count {} is not divisible by channel count {}",
            samples.len(),
            header.num_channels
        );
    }

    Ok((header, samples))
}

/// WebSocket handler for RX audio stream (FPGA → browser).
///
/// This endpoint broadcasts audio data from the FM demodulator to all connected
/// WebSocket clients. Multiple clients can connect simultaneously and each will
/// receive the same audio stream.
///
/// The audio is sent as binary WebSocket frames with the format described above.
/// If a client lags behind (cannot consume audio fast enough), old frames are
/// dropped and the client is notified via a log message.
pub async fn rx_handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response {
    let span = tracing::debug_span!("fm_audio_rx");
    let receiver = sender.subscribe();
    ws.on_upgrade(move |socket| handle_rx(socket, receiver).instrument(span))
}

async fn handle_rx(socket: WebSocket, receiver: broadcast::Receiver<Bytes>) {
    if let Err(error) = handle_rx_socket(socket, receiver).await {
        tracing::error!(%error, "RX audio client error");
    }
}

async fn handle_rx_socket(socket: WebSocket, receiver: broadcast::Receiver<Bytes>) -> Result<()> {
    tracing::info!("FM audio RX WebSocket handshake");
    let (ws_send, ws_recv) = socket.split();

    // Future to forward audio packets from the receiver to the WebSocket.
    // This implements lag handling: if a client falls behind, lagged packets
    // are dropped and we log the event.
    let send = BroadcastStream::new(receiver)
        .filter_map(|x| async move {
            match x {
                Ok(bytes) => Some(Ok(Message::Binary(bytes))),
                Err(BroadcastStreamRecvError::Lagged(lagged)) => {
                    tracing::info!("FM audio RX client lagged {} packets", lagged);
                    None
                }
            }
        })
        .forward(ws_send);

    // Future to receive messages from the WebSocket and ignore them.
    // This is needed to make the lower layers reply to ping messages automatically.
    let mut receive = ws_recv.skip_while(|r| futures::future::ready(r.is_ok()));

    tokio::select! {
        ret = send => ret?,
        ret = receive.next() => match ret {
            None => anyhow::bail!("no more WebSocket messages to receive"),
            Some(Ok(_)) => unreachable!(), // we've skipped all the Ok messages
            Some(Err(e)) => Err(e)?,
        },
    };
    Ok(())
}

/// WebSocket handler for TX audio stream (browser → FPGA).
///
/// This endpoint receives audio data from the browser and forwards it to the
/// FM modulator. The audio must be in the same format as the RX stream (binary
/// frames with header + interleaved PCM).
///
/// The handler validates each audio packet and sends it to a broadcast channel
/// where it can be consumed by the FM modulator. If the modulator cannot keep up,
/// packets may be dropped.
pub async fn tx_handler(
    State(sender): State<broadcast::Sender<Bytes>>,
    ws: WebSocketUpgrade,
) -> Response {
    let span = tracing::debug_span!("fm_audio_tx");
    ws.on_upgrade(move |socket| handle_tx(socket, sender).instrument(span))
}

async fn handle_tx(socket: WebSocket, sender: broadcast::Sender<Bytes>) {
    if let Err(error) = handle_tx_socket(socket, sender).await {
        tracing::error!(%error, "TX audio client error");
    }
}

async fn handle_tx_socket(socket: WebSocket, sender: broadcast::Sender<Bytes>) -> Result<()> {
    tracing::info!("FM audio TX WebSocket handshake");
    let (mut ws_send, mut ws_recv) = socket.split();

    let mut packet_count: u64 = 0;
    let mut error_count: u64 = 0;

    // Receive audio packets from the browser
    while let Some(msg_result) = ws_recv.next().await {
        match msg_result {
            Ok(Message::Binary(data)) => {
                // Validate the packet format
                match decode_audio_packet(&data) {
                    Ok((header, samples)) => {
                        packet_count += 1;

                        if packet_count % 100 == 0 {
                            tracing::debug!(
                                packet_count,
                                channels = header.num_channels,
                                samples = samples.len(),
                                "received FM audio TX packet"
                            );
                        }

                        // Forward the raw packet to the FM modulator
                        // It's ok if send returns Err, because there might be
                        // no receiver handles at this moment.
                        let _ = sender.send(data);
                    }
                    Err(e) => {
                        error_count += 1;
                        tracing::warn!(%e, error_count, "invalid FM audio TX packet");

                        // Send error response to client
                        let error_msg = format!("Error: invalid audio packet: {}", e);
                        if let Err(send_err) = ws_send.send(Message::Text(error_msg.into())).await {
                            tracing::error!(%send_err, "failed to send error message to client");
                            break;
                        }
                    }
                }
            }
            Ok(Message::Text(text)) => {
                tracing::debug!("received text message: {}", text);
            }
            Ok(Message::Ping(_)) | Ok(Message::Pong(_)) => {
                // Handled automatically
            }
            Ok(Message::Close(_)) => {
                tracing::info!(packet_count, error_count, "FM audio TX client closed connection");
                break;
            }
            Err(e) => {
                tracing::error!(%e, "WebSocket error");
                Err(e)?;
            }
        }
    }

    tracing::info!(packet_count, error_count, "FM audio TX WebSocket closed");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_audio_header_round_trip() {
        let header = AudioHeader::new(2);
        let bytes = header.to_bytes();
        assert_eq!(bytes, [0xAA, 2, 48, 16]);

        let decoded = AudioHeader::from_bytes(&bytes).unwrap();
        assert_eq!(decoded.magic, header.magic);
        assert_eq!(decoded.num_channels, header.num_channels);
        assert_eq!(decoded.sample_rate_khz, header.sample_rate_khz);
        assert_eq!(decoded.bits_per_sample, header.bits_per_sample);
    }

    #[test]
    fn test_audio_header_invalid_magic() {
        let bytes = [0xFF, 2, 48, 16];
        let result = AudioHeader::from_bytes(&bytes);
        assert!(result.is_err());
        assert!(result.unwrap_err().to_string().contains("invalid magic byte"));
    }

    #[test]
    fn test_encode_decode_audio_packet() {
        let num_channels = 2;
        let samples = vec![0x1234_i16, -0x5678_i16, 0x0000, -1];

        let encoded = encode_audio_packet(num_channels, &samples);
        let (header, decoded_samples) = decode_audio_packet(&encoded).unwrap();

        assert_eq!(header.num_channels, num_channels);
        assert_eq!(header.sample_rate_khz, 48);
        assert_eq!(header.bits_per_sample, 16);
        assert_eq!(decoded_samples, samples);
    }

    #[test]
    fn test_decode_audio_packet_too_short() {
        let data = [0xAA, 2]; // Only 2 bytes
        let result = decode_audio_packet(&data);
        assert!(result.is_err());
    }

    #[test]
    fn test_decode_audio_packet_odd_length() {
        let data = [0xAA, 2, 48, 16, 0x34, 0x12, 0xFF]; // Odd number of audio bytes
        let result = decode_audio_packet(&data);
        assert!(result.is_err());
        assert!(result.unwrap_err().to_string().contains("not divisible by 2"));
    }

    #[test]
    fn test_decode_audio_packet_channel_mismatch() {
        // 3 samples (6 bytes) but 2 channels (should be even number of samples)
        let data = vec![0xAA, 2, 48, 16, 0x34, 0x12, 0x78, 0x56, 0x00, 0x00];
        let result = decode_audio_packet(&data);
        // 3 samples / 2 channels = 1.5, should error
        assert!(result.is_err());
        assert!(result.unwrap_err().to_string().contains("not divisible by channel count"));
    }

    #[test]
    fn test_encode_stereo_audio() {
        // Test stereo audio: [L0, R0, L1, R1]
        let samples = vec![100, -100, 200, -200];
        let encoded = encode_audio_packet(2, &samples);

        // Check header
        assert_eq!(encoded[0], 0xAA); // magic
        assert_eq!(encoded[1], 2);    // 2 channels
        assert_eq!(encoded[2], 48);   // 48 kHz
        assert_eq!(encoded[3], 16);   // 16-bit

        // Check samples (little-endian)
        let (_, decoded) = decode_audio_packet(&encoded).unwrap();
        assert_eq!(decoded, samples);
    }

    #[test]
    fn test_encode_mono_audio() {
        let samples = vec![1000, -1000, 2000, -2000];
        let encoded = encode_audio_packet(1, &samples);

        assert_eq!(encoded[1], 1); // 1 channel

        let (header, decoded) = decode_audio_packet(&encoded).unwrap();
        assert_eq!(header.num_channels, 1);
        assert_eq!(decoded, samples);
    }

    #[test]
    fn test_encode_8_channel_audio() {
        // Test 8 channels with 16 samples total (2 samples per channel)
        let samples: Vec<i16> = (0..16).map(|i| i * 100).collect();
        let encoded = encode_audio_packet(8, &samples);

        assert_eq!(encoded[1], 8); // 8 channels

        let (header, decoded) = decode_audio_packet(&encoded).unwrap();
        assert_eq!(header.num_channels, 8);
        assert_eq!(decoded, samples);
    }
}

// FM Audio Processor AudioWorklet
// Multi-channel FM demodulator for Web Audio API
// This processor receives FM I/Q samples via WebSocket and performs:
// - FM demodulation (discriminator)
// - DC blocking
// - De-emphasis filtering (75 μs for FM broadcast)
// - Multi-channel mixing and output

class FmProcessor extends AudioWorkletProcessor {
    constructor(options) {
        super();

        // Configuration
        this.numChannels = 16;
        this.sampleRate = sampleRate; // From AudioWorkletGlobalScope

        // FM demodulator state for each channel
        this.channels = [];
        for (let i = 0; i < this.numChannels; i++) {
            this.channels.push({
                frequency: 100e6, // Default 100 MHz
                lastPhase: 0,
                lastI: 0,
                lastQ: 0,

                // DC blocking filter state (high-pass)
                dcBlock: {
                    x1: 0,
                    y1: 0,
                    alpha: 0.95 // Cutoff ~20 Hz at 48 kHz
                },

                // De-emphasis filter state (low-pass, 75 μs time constant)
                deemphasis: {
                    y1: 0,
                    alpha: 1.0 / (1.0 + this.sampleRate * 75e-6)
                },

                // Audio output gain
                gain: 1.0,
                muted: false,
                enabled: false,
            });
        }

        // Circular buffer for incoming I/Q data from WebSocket
        // Each channel gets interleaved I/Q samples: [I0, Q0, I1, Q1, ...]
        this.iqBuffer = new Float32Array(8192);
        this.iqWritePos = 0;
        this.iqReadPos = 0;
        this.iqBufferSize = this.iqBuffer.length;

        // Statistics
        this.processedSamples = 0;
        this.droppedSamples = 0;

        // Setup message port for communication
        this.port.onmessage = (event) => {
            this.handleMessage(event.data);
        };

        console.log(`FmProcessor initialized: ${this.numChannels} channels, ${this.sampleRate} Hz`);
    }

    /**
     * Handles messages from the main thread
     */
    handleMessage(message) {
        switch (message.type) {
            case 'audioData':
                // Receive FM I/Q samples from WebSocket
                this.receiveIQData(message.data);
                break;

            case 'setFrequency':
                // Update channel frequency
                this.setChannelFrequency(message.channel, message.frequency);
                break;

            case 'setGain':
                // Update channel gain
                this.setChannelGain(message.channel, message.gain);
                break;

            case 'setMute':
                // Update channel mute state
                this.setChannelMute(message.channel, message.muted);
                break;

            case 'getStats':
                // Return processing statistics
                this.port.postMessage({
                    type: 'stats',
                    processedSamples: this.processedSamples,
                    droppedSamples: this.droppedSamples,
                    bufferLevel: this.getBufferLevel()
                });
                break;

            default:
                console.warn('FmProcessor: Unknown message type:', message.type);
        }
    }

    /**
     * Receives I/Q data and stores in circular buffer
     */
    receiveIQData(data) {
        const samples = new Float32Array(data);
        const space = this.getBufferSpace();

        if (samples.length > space) {
            this.droppedSamples += samples.length - space;
            console.warn(`FmProcessor: Buffer overflow, dropped ${samples.length - space} samples`);
            return;
        }

        // Write samples to circular buffer
        for (let i = 0; i < samples.length; i++) {
            this.iqBuffer[this.iqWritePos] = samples[i];
            this.iqWritePos = (this.iqWritePos + 1) % this.iqBufferSize;
        }
    }

    /**
     * Sets the frequency for a channel
     */
    setChannelFrequency(channel, frequency) {
        if (channel < 0 || channel >= this.numChannels) {
            console.error('Invalid channel:', channel);
            return;
        }

        this.channels[channel].frequency = frequency;
        this.channels[channel].enabled = true;

        console.log(`Channel ${channel} frequency set to ${frequency / 1e6} MHz`);
    }

    /**
     * Sets the gain for a channel
     */
    setChannelGain(channel, gain) {
        if (channel < 0 || channel >= this.numChannels) {
            console.error('Invalid channel:', channel);
            return;
        }

        this.channels[channel].gain = Math.max(0, Math.min(1, gain));
    }

    /**
     * Sets the mute state for a channel
     */
    setChannelMute(channel, muted) {
        if (channel < 0 || channel >= this.numChannels) {
            console.error('Invalid channel:', channel);
            return;
        }

        this.channels[channel].muted = muted;
    }

    /**
     * Gets available space in buffer (number of samples)
     */
    getBufferSpace() {
        if (this.iqWritePos >= this.iqReadPos) {
            return this.iqBufferSize - (this.iqWritePos - this.iqReadPos) - 1;
        } else {
            return this.iqReadPos - this.iqWritePos - 1;
        }
    }

    /**
     * Gets current buffer level (number of samples available)
     */
    getBufferLevel() {
        if (this.iqWritePos >= this.iqReadPos) {
            return this.iqWritePos - this.iqReadPos;
        } else {
            return this.iqBufferSize - (this.iqReadPos - this.iqWritePos);
        }
    }

    /**
     * Reads a sample from the circular buffer
     */
    readSample() {
        if (this.iqReadPos === this.iqWritePos) {
            return 0; // Buffer empty
        }

        const sample = this.iqBuffer[this.iqReadPos];
        this.iqReadPos = (this.iqReadPos + 1) % this.iqBufferSize;
        return sample;
    }

    /**
     * FM demodulation using phase discriminator
     */
    demodulate(channel, I, Q) {
        const state = this.channels[channel];

        // Phase discriminator: arctan(Q/I)
        const phase = Math.atan2(Q, I);

        // Calculate phase difference
        let phaseDiff = phase - state.lastPhase;
        state.lastPhase = phase;

        // Unwrap phase (handle 2π discontinuities)
        while (phaseDiff > Math.PI) phaseDiff -= 2 * Math.PI;
        while (phaseDiff < -Math.PI) phaseDiff += 2 * Math.PI;

        // Alternative: Differential demodulation (more stable)
        // const crossProduct = I * state.lastQ - Q * state.lastI;
        // const dotProduct = I * state.lastI + Q * state.lastQ;
        // const phaseDiff = Math.atan2(crossProduct, dotProduct);
        // state.lastI = I;
        // state.lastQ = Q;

        return phaseDiff;
    }

    /**
     * DC blocking filter (1st order high-pass)
     */
    dcBlock(channel, input) {
        const state = this.channels[channel].dcBlock;

        // y[n] = x[n] - x[n-1] + α * y[n-1]
        const output = input - state.x1 + state.alpha * state.y1;

        state.x1 = input;
        state.y1 = output;

        return output;
    }

    /**
     * De-emphasis filter (1st order low-pass, 75 μs time constant)
     */
    deemphasis(channel, input) {
        const state = this.channels[channel].deemphasis;

        // y[n] = α * x[n] + (1-α) * y[n-1]
        const output = state.alpha * input + (1 - state.alpha) * state.y1;

        state.y1 = output;

        return output;
    }

    /**
     * Main audio processing function
     */
    process(inputs, outputs, parameters) {
        const output = outputs[0];
        if (!output || output.length === 0) {
            return true;
        }

        const blockSize = output[0].length;
        const numOutputChannels = Math.min(output.length, 2); // Stereo output

        // Check if we have enough I/Q samples
        const requiredSamples = blockSize * 2; // I/Q pairs
        const availableSamples = this.getBufferLevel();

        if (availableSamples < requiredSamples) {
            // Not enough data, output silence
            for (let ch = 0; ch < numOutputChannels; ch++) {
                output[ch].fill(0);
            }
            return true;
        }

        // Clear output buffers
        for (let ch = 0; ch < numOutputChannels; ch++) {
            output[ch].fill(0);
        }

        // Process each enabled FM channel
        let activeChannels = 0;
        for (let ch = 0; ch < this.numChannels; ch++) {
            const channelState = this.channels[ch];

            if (!channelState.enabled || channelState.muted) {
                continue;
            }

            activeChannels++;

            // Output channel assignment (round-robin for stereo)
            const outChannel = ch % numOutputChannels;

            // Process audio block
            for (let i = 0; i < blockSize; i++) {
                // Get I/Q samples
                const I = this.readSample();
                const Q = this.readSample();

                // FM demodulation
                let audio = this.demodulate(ch, I, Q);

                // DC blocking
                audio = this.dcBlock(ch, audio);

                // De-emphasis filtering
                audio = this.deemphasis(ch, audio);

                // Apply gain and mix to output
                output[outChannel][i] += audio * channelState.gain * 0.3;
            }
        }

        // Normalize output if multiple channels active
        if (activeChannels > 1) {
            const normFactor = 1.0 / Math.sqrt(activeChannels);
            for (let ch = 0; ch < numOutputChannels; ch++) {
                for (let i = 0; i < blockSize; i++) {
                    output[ch][i] *= normFactor;
                }
            }
        }

        // Soft clipping to prevent harsh distortion
        for (let ch = 0; ch < numOutputChannels; ch++) {
            for (let i = 0; i < blockSize; i++) {
                const sample = output[ch][i];
                // Tanh soft clipping
                output[ch][i] = Math.tanh(sample);
            }
        }

        this.processedSamples += blockSize;

        return true;
    }
}

// Register the AudioWorklet processor
registerProcessor('fm-processor', FmProcessor);

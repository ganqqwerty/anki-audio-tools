class AqeAudibleProbe extends AudioWorkletProcessor {
  sequence = 0;

  process(inputs, outputs) {
    const channels = inputs[0] || [];
    const frames = outputs[0][0].length;
    const mono = new Float32Array(frames);
    for (const channel of channels) {
      for (let i = 0; i < frames; i++) mono[i] += channel[i] / channels.length;
    }
    this.port.postMessage({ frame: currentFrame, sequence: this.sequence++, channels: channels.length, mono }, [mono.buffer]);
    return true;
  }
}

registerProcessor("aqe-audible-probe", AqeAudibleProbe);

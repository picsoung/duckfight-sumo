// A small synthesized metal bell, armed by the operator's Start/Sound click.
// No remote audio, microphone access, or downloaded sound assets are used.
export class BoutSound {
  constructor() {
    this.enabled = true;
  }

  arm() {
    if (!this.enabled) return;
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    this.context ||= new Audio();
    if (!this.master) {
      this.master = this.context.createGain();
      this.master.gain.value = 0.65;
      this.master.connect(this.context.destination);
    }
    void this.context.resume().catch(() => {});
  }

  toggle() {
    this.enabled = !this.enabled;
    if (this.master)
      this.master.gain.setValueAtTime(
        this.enabled ? 0.65 : 0,
        this.context.currentTime,
      );
    if (this.enabled) this.arm();
    return this.enabled;
  }

  bell() {
    if (!this.enabled || this.context?.state !== 'running') return false;
    const now = this.context.currentTime;
    // Inharmonic partials and independently decaying envelopes give a gong-like strike.
    for (const [frequency, level, decay] of [
      [587, 0.24, 1.8],
      [845, 0.14, 1.4],
      [1410, 0.1, 1.1],
      [2135, 0.07, 0.7],
      [3170, 0.04, 0.35],
    ]) {
      const oscillator = this.context.createOscillator();
      const envelope = this.context.createGain();
      oscillator.type = 'sine';
      oscillator.frequency.setValueAtTime(frequency, now);
      envelope.gain.setValueAtTime(0.0001, now);
      envelope.gain.exponentialRampToValueAtTime(level, now + 0.004);
      envelope.gain.exponentialRampToValueAtTime(0.0001, now + decay);
      oscillator.connect(envelope);
      envelope.connect(this.master);
      oscillator.onended = () => {
        oscillator.disconnect();
        envelope.disconnect();
      };
      oscillator.start(now);
      oscillator.stop(now + decay + 0.02);
    }
    return true;
  }
}

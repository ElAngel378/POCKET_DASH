// The Game Boy on the page: binjgb (Ben Smith, MIT licence, https://github.com/binji/binjgb)
const BINJGB = 'https://cdn.jsdelivr.net/gh/binji/binjgb@666cb0c8cd52b9a34fcea8f4b3ff00f26dcba447/docs/';
const TICKS_PER_SECOND = 4194304, MAX_STEP = 5 / 60;
const AUDIO_FRAMES = 2048, LATENCY = 0.08, CGB_COLOURS = 2;
const NEW_FRAME = 1, AUDIO_FULL = 2, DONE = 4;

let modulePromise = null, audioCtx = null;

function loadModule() {
  modulePromise ??= new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = BINJGB + 'binjgb.js';
    s.onload = () => Binjgb({ locateFile: f => BINJGB + f }).then(resolve, reject);
    s.onerror = () => { modulePromise = null; reject(new Error('The Game Boy emulator could not be downloaded.')); };
    document.head.append(s);
  });
  return modulePromise;
}

export class Emulator {
  // colour: false runs it as the original Game Boy (the game looks at what machine it is on)
  static async start(rom, canvas, { colour = true, volume = 0.5 } = {}) {
    audioCtx ??= new AudioContext();
    audioCtx.resume();
    const m = await loadModule();
    return new Emulator(m, rom, canvas, colour, volume);
  }

  constructor(m, rom, canvas, colour, volume) {
    Object.assign(this, { m, volume, last: 0, over: 0, soundAt: 0, frames: 0 });
    this.romPtr = m._malloc(rom.length);
    const memory = new Uint8Array(m.HEAP8.buffer, this.romPtr, rom.length);
    memory.set(rom);
    if (!colour) {
      memory[0x143] = memory[0x146] = 0;       // no Color, no Super Game Boy (binjgb would be one)
      let sum = 0;
      for (let i = 0x134; i < 0x14D; i++) sum = (sum - memory[i] - 1) & 255;
      memory[0x14D] = sum;
    }
    this.e = m._emulator_new_simple(this.romPtr, rom.length, audioCtx.sampleRate, AUDIO_FRAMES, CGB_COLOURS);
    if (!this.e) { m._free(this.romPtr); throw new Error('The emulator did not accept the ROM.'); }
    this.joypad = m._joypad_new();
    m._emulator_set_default_joypad_callback(this.e, this.joypad);
    this.ctx = canvas.getContext('2d');
    this.image = this.ctx.createImageData(160, 144);
    this.raf = requestAnimationFrame(t => this.step(t));
  }

  press(button, down) { this.m['_set_joyp_' + button](this.e, down); }

  step(ms) {
    this.raf = requestAnimationFrame(t => this.step(t));
    const now = ms / 1000, dt = Math.min(Math.max(now - (this.last || now), 0), MAX_STEP);
    this.last = now;
    const until = this.m._emulator_get_ticks_f64(this.e) + dt * TICKS_PER_SECOND - this.over;
    for (;;) {
      const event = this.m._emulator_run_until_f64(this.e, until);
      if (event & NEW_FRAME) { this.frames++; this.fresh = true; }
      if (event & AUDIO_FULL) this.sound();
      if (event & DONE) break;
    }
    this.over = this.m._emulator_get_ticks_f64(this.e) - until;
    if (this.fresh) {
      this.fresh = false;
      this.image.data.set(new Uint8Array(this.m.HEAP8.buffer, this.m._get_frame_buffer_ptr(this.e), 160 * 144 * 4));
      this.ctx.putImageData(this.image, 0, 0);
    }
  }

  sound() {
    const now = audioCtx.currentTime;
    if (!this.volume || audioCtx.state !== 'running') { this.soundAt = 0; return; }
    if (this.soundAt < now) this.soundAt = now + LATENCY;
    const from = new Uint8Array(this.m.HEAP8.buffer, this.m._get_audio_buffer_ptr(this.e), AUDIO_FRAMES * 2);
    const buffer = audioCtx.createBuffer(2, AUDIO_FRAMES, audioCtx.sampleRate);
    for (let c = 0; c < 2; c++) {
      const to = buffer.getChannelData(c);
      for (let i = 0; i < AUDIO_FRAMES; i++) to[i] = from[2 * i + c] * this.volume / 255;
    }
    const source = audioCtx.createBufferSource();
    source.buffer = buffer;
    source.connect(audioCtx.destination);
    source.start(this.soundAt);
    this.soundAt += AUDIO_FRAMES / audioCtx.sampleRate;
  }

  stop() {
    cancelAnimationFrame(this.raf);
    this.m._emulator_delete(this.e);
    this.m._joypad_delete(this.joypad);
    this.m._free(this.romPtr);
    this.e = 0;
  }
}

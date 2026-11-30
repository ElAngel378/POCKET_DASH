"""Minimal headless libretro frontend (ctypes) for testing Pocket Dash on libretro cores."""
import ctypes as C, os

ENV_GET_CAN_DUPE = 3
ENV_SET_PIXEL_FORMAT = 10
ENV_GET_VARIABLE = 15
ENV_GET_SYSTEM_DIRECTORY = 9
ENV_GET_SAVE_DIRECTORY = 31
ENV_SET_MEMORY_MAPS = 36 | 0x10000

JOY = dict(B=0, Y=1, SELECT=2, START=3, UP=4, DOWN=5, LEFT=6, RIGHT=7, A=8)

class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]

class Variable(C.Structure):
    _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]

class MemDesc(C.Structure):
    _fields_ = [("flags", C.c_uint64), ("ptr", C.c_void_p), ("offset", C.c_size_t), ("start", C.c_size_t),
                ("select", C.c_size_t), ("disconnect", C.c_size_t), ("len", C.c_size_t), ("addrspace", C.c_char_p)]

class MemMap(C.Structure):
    _fields_ = [("descriptors", C.POINTER(MemDesc)), ("num", C.c_uint)]

ENV_CB = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VIDEO_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AUDIO_CB = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
AUDIOB_CB = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
POLL_CB = C.CFUNCTYPE(None)
STATE_CB = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)


class Core:
    def __init__(self, dll, rom, workdir, variables=None):
        self.vars = {k.encode(): v.encode() for k, v in (variables or {}).items()}
        self._keep = []
        self.held = set()
        self.frame = None
        self.fmt = 0
        self.maps = []
        self.sysdir = C.c_char_p(workdir.encode())
        self.lib = C.CDLL(dll)
        L = self.lib
        self._env = ENV_CB(self._env_cb)
        self._video = VIDEO_CB(self._video_cb)
        self._audio = AUDIO_CB(lambda l, r: None)
        self.audio = bytearray()
        self._audiob = AUDIOB_CB(self._audiob_cb)
        self._poll = POLL_CB(lambda: None)
        self._state = STATE_CB(self._state_cb)
        L.retro_set_environment(self._env)
        L.retro_set_video_refresh(self._video)
        L.retro_set_audio_sample(self._audio)
        L.retro_set_audio_sample_batch(self._audiob)
        L.retro_set_input_poll(self._poll)
        L.retro_set_input_state(self._state)
        L.retro_init()
        data = open(rom, "rb").read()
        self._rom = C.create_string_buffer(data, len(data))
        gi = GameInfo(rom.encode(), C.cast(self._rom, C.c_void_p), len(data), None)
        L.retro_load_game.restype = C.c_bool
        assert L.retro_load_game(C.byref(gi)), "load failed"
        L.retro_get_memory_data.restype = C.c_void_p
        L.retro_get_memory_size.restype = C.c_size_t
        L.retro_serialize_size.restype = C.c_size_t
        L.retro_serialize.restype = C.c_bool
        L.retro_unserialize.restype = C.c_bool

    def _env_cb(self, cmd, data):
        if cmd == ENV_GET_CAN_DUPE:
            C.cast(data, C.POINTER(C.c_bool))[0] = True; return True
        if cmd == ENV_SET_PIXEL_FORMAT:
            self.fmt = C.cast(data, C.POINTER(C.c_int))[0]; return True
        if cmd in (ENV_GET_SYSTEM_DIRECTORY, ENV_GET_SAVE_DIRECTORY):
            C.cast(data, C.POINTER(C.c_char_p))[0] = self.sysdir.value; return True
        if cmd == ENV_GET_VARIABLE:
            v = C.cast(data, C.POINTER(Variable))[0]
            if v.key in self.vars:
                buf = C.c_char_p(self.vars[v.key]); self._keep.append(buf)
                C.cast(data, C.POINTER(Variable))[0].value = buf.value; return True
            return False
        if cmd == ENV_SET_MEMORY_MAPS:
            m = C.cast(data, C.POINTER(MemMap))[0]
            for i in range(m.num):
                d = m.descriptors[i]
                self.maps.append((d.start, d.len, d.ptr, d.offset, d.select, d.disconnect))
            return True
        return False

    def _audiob_cb(self, data, n):
        self.audio += C.string_at(data, n * 4)
        return n

    def _video_cb(self, data, w, h, pitch):
        if data:
            self.frame = (C.string_at(data, pitch * h), w, h, pitch)

    def _state_cb(self, port, dev, idx, id_):
        return 1 if (port == 0 and dev == 1 and id_ in self.held) else 0

    def run(self, n=1, keys=()):
        self.held = {JOY[k] for k in keys}
        for _ in range(n):
            self.lib.retro_run()

    # memory: system RAM (WRAM) at 0xC000
    def ram(self):
        p = self.lib.retro_get_memory_data(2)
        n = self.lib.retro_get_memory_size(2)
        return (C.c_uint8 * n).from_address(p)

    def _find(self, addr):
        for start, ln, ptr, off, sel, disc in self.maps:
            if ptr and start <= addr < start + ln:
                return ptr + off + (addr - start)
        if 0xC000 <= addr < 0xE000:
            return self.lib.retro_get_memory_data(2) + (addr - 0xC000)
        raise KeyError(hex(addr))

    def rd(self, addr, n=1):
        b = C.string_at(self._find(addr), n)
        return b[0] if n == 1 else b

    def rd16(self, addr):
        b = self.rd(addr, 2); return b[0] | b[1] << 8

    def wr(self, addr, v):
        C.cast(self._find(addr), C.POINTER(C.c_uint8))[0] = v & 0xFF

    def save(self):
        n = self.lib.retro_serialize_size()
        buf = C.create_string_buffer(n)
        assert self.lib.retro_serialize(buf, n)
        return buf.raw

    def load(self, s):
        buf = C.create_string_buffer(s, len(s))
        assert self.lib.retro_unserialize(buf, len(s))

    def png(self, path):
        from PIL import Image
        data, w, h, pitch = self.frame
        if self.fmt == 1:
            img = Image.frombuffer("RGBX", (w, h), data, "raw", "BGRX", pitch, 1).convert("RGB")
        else:
            img = Image.frombuffer("RGB", (w, h), data, "raw", "BGR;16" if self.fmt == 2 else "BGR;15", pitch, 1)
        img.save(path)

    def wav(self, path):
        import wave
        rate = 32768
        self.lib.retro_get_system_av_info.restype = None
        class AV(C.Structure):
            _fields_ = [("bw", C.c_uint), ("bh", C.c_uint), ("mw", C.c_uint), ("mh", C.c_uint), ("ar", C.c_float),
                        ("fps", C.c_double), ("rate", C.c_double)]
        av = AV(); self.lib.retro_get_system_av_info(C.byref(av)); rate = int(av.rate)
        w = wave.open(path, "wb"); w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(bytes(self.audio)); w.close()
        return rate

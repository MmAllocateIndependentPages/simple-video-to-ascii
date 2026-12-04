#!/usr/bin/env python3
"""converter"""
import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import lzma
import sys

import numpy as np

# ramp
RAMP = " .`',:;-~_^\"!+=<>/\\|()?[]{}*%&$#@"
CONTRAST = 0.35  # contrast
MAX_INK = 0.5  # coverage
CHAR_ASPECT = 0.5  # aspect

PLAYER = r'''#!/usr/bin/env python3
# player
import argparse, base64, json, lzma, os, shutil, subprocess, sys, tempfile, time

RAMP = __RAMP__
CONTRAST = __CONTRAST__
MAX_INK = __INK__
MARK = b"\n#" + b"@@ASCII_DATA@@\n"


def enable_vt():
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            m = ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(m)):
                k.SetConsoleMode(h, m.value | 0x0004)
        except Exception:
            pass


def load():
    with open(os.path.abspath(__file__), "rb") as f:
        raw = f.read()
    lines = raw[raw.rindex(MARK) + len(MARK):].split(b"\n")
    meta, audio, frames = None, None, []
    for ln in lines:
        if ln.startswith(b"#C"):
            frames.append(ln[2:].strip())
        elif ln.startswith(b"#M"):
            meta = json.loads(ln[2:].decode())
        elif ln.startswith(b"#A"):
            audio = ln[2:].strip()
    return meta, audio, frames


def fix_wav(w):
    i = w.find(b"data", 12)  # header
    if w[:4] != b"RIFF" or i < 0:
        return w
    w = bytearray(w)
    w[4:8] = (len(w) - 8).to_bytes(4, "little")
    w[i + 4:i + 8] = (len(w) - i - 8).to_bytes(4, "little")
    return bytes(w)


class Audio:
    def __init__(self, blob, ext):
        self.ext = ext
        self.path = os.path.join(tempfile.gettempdir(), "ascii_audio_%d.%s" % (os.getpid(), ext))
        data = base64.b64decode(blob)
        with open(self.path, "wb") as f:
            f.write(fix_wav(data) if ext == "wav" else data)
        self.alias = "asciiaudio%d" % os.getpid()
        self.mci = None
        self.winsound = False
        self.proc = None

    def cmd(self, s):
        return self.mci(s, self.buf, 128, None)

    def start(self):
        self.stop()
        if os.name == "nt":
            import ctypes
            self.mci = ctypes.windll.winmm.mciSendStringW
            self.buf = ctypes.create_unicode_buffer(128)
            kind = "waveaudio" if self.ext == "wav" else "mpegvideo"
            if self.cmd('open "%s" type %s alias %s' % (self.path, kind, self.alias)) == 0:
                self.cmd("set %s time format milliseconds" % self.alias)
                if self.cmd("play " + self.alias) == 0:
                    return
                self.cmd("close " + self.alias)
            self.mci = None
            if self.ext != "wav":
                return
            import winsound  # fallback
            winsound.PlaySound(self.path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.winsound = True
            return
        for c in (["afplay", self.path], ["paplay", self.path], ["aplay", "-q", self.path],
                  ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", self.path]):
            if shutil.which(c[0]):
                self.proc = subprocess.Popen(c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return

    def position(self):
        if self.mci and self.cmd("status %s position" % self.alias) == 0:
            try:
                return int(self.buf.value) / 1000.0
            except ValueError:
                return None
        return None

    def stop(self):
        if self.mci:
            self.cmd("stop " + self.alias)
            self.cmd("close " + self.alias)
            self.mci = None
        if self.winsound:
            import winsound
            winsound.PlaySound(None, 0)
            self.winsound = False
        if self.proc:
            self.proc.terminate()
            self.proc = None

    def close(self):
        self.stop()
        try:
            os.remove(self.path)
        except OSError:
            pass


def console_class():
    import ctypes
    hwnd = ctypes.windll.kernel32.GetConsoleWindow()
    buf = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetClassNameW(hwnd, buf, 64)
    return buf.value


def grow_conhost(w, h):
    import ctypes
    from ctypes import wintypes

    class COORD(ctypes.Structure):
        _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

    class FONT(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.ULONG), ("nFont", wintypes.DWORD),
                    ("dwFontSize", COORD), ("FontFamily", wintypes.UINT),
                    ("FontWeight", wintypes.UINT), ("FaceName", ctypes.c_wchar * 32)]

    k = ctypes.windll.kernel32
    k.GetLargestConsoleWindowSize.restype = COORD
    hout = k.GetStdHandle(-11)
    for size in range(24, 1, -1):  # shrink
        f = FONT()
        f.cbSize = ctypes.sizeof(FONT)
        f.dwFontSize = COORD(0, size)
        f.FontFamily = 54
        f.FontWeight = 400
        f.FaceName = "Consolas"
        k.SetCurrentConsoleFontEx(hout, False, ctypes.byref(f))
        big = k.GetLargestConsoleWindowSize(hout)
        if big.X >= w and big.Y >= h + 1:
            break
    os.system("mode con: cols=%d lines=%d" % (w, h + 1))
    ctypes.windll.user32.SetWindowPos(k.GetConsoleWindow(), 0, 0, 0, 0, 0, 0x0001 | 0x0004)


def make_room(w, h, args):
    cols, rows = shutil.get_terminal_size((w, h + 1))
    if cols >= w and rows >= h + 1:
        return False
    if os.name != "nt":
        sys.stdout.write("\x1b[8;%d;%dt" % (h + 1, w))  # resize
        sys.stdout.flush()
        time.sleep(0.3)
        return False
    if console_class() == "ConsoleWindowClass":
        grow_conhost(w, h)
        return False
    if args.inner or not shutil.which("conhost.exe"):
        return False
    py = sys.executable
    if py.lower().endswith("pythonw.exe"):
        py = py[:-len("pythonw.exe")] + "python.exe"
    subprocess.call(["conhost.exe", py, os.path.abspath(__file__)] + sys.argv[1:] + ["--inner"])
    return True


def layout(w, h, fit):
    nw, nh = w, h
    if fit:
        cols, rows = shutil.get_terminal_size((w, h + 1))
        rows -= 1
        s = min(1.0, cols / w, rows / h)
        nw, nh = max(1, int(w * s)), max(1, int(h * s))
    xs = [int(x * w / nw) for x in range(nw)]
    ys = [int(y * h / nh) for y in range(nh)]
    return [[yy * w + xx for xx in xs] for yy in ys]


L = len(RAMP) - 1
NUM = [str(c) for c in range(256)]
IDX = [round(y / 255 * L) for y in range(256)]


def shade_table():
    tab = []
    for i in range(L + 1):
        ink = i / L * MAX_INK
        k = max(ink, 1e-6)
        row = []
        for c in range(256):
            d = (255 - c) * CONTRAST if 2 * i < L else -c * CONTRAST
            up = min((255 - c) / (1 - k), c / k)
            down = min(c / (1 - k), (255 - c) / k)
            d = max(-down, min(up, d))
            bg = round(min(255, max(0, c - ink * d)))
            fg = round(min(255, max(0, c + (1 - ink) * d)))
            row.append((NUM[bg], NUM[fg]))
        tab.append(row)
    return tab


def make_exact(tab):
    def cell(r, g, b):
        i = IDX[(54 * r + 183 * g + 19 * b + 128) >> 8]
        t = tab[i]
        br, fr = t[r]
        bg, fg = t[g]
        bb, fb = t[b]
        return ("\x1b[48;2;" + br + ";" + bg + ";" + bb + ";38;2;" + fr + ";" + fg + ";" + fb
                + "m" + RAMP[i])
    return cell


def cell_classic(r, g, b):
    i = IDX[(54 * r + 183 * g + 19 * b + 128) >> 8]
    return "\x1b[38;2;" + NUM[r] + ";" + NUM[g] + ";" + NUM[b] + "m" + RAMP[i]


def render(d, rows, n, cache, cell):
    out = ["\x1b[H"]
    ap = out.append
    get = cache.get
    n2 = n + n
    for offs in rows:
        prev = -1
        for j in offs:
            r = d[j]
            g = d[j + n]
            b = d[j + n2]
            key = (r << 16) | (g << 8) | b
            s = get(key)
            if s is None:
                s = cell(r, g, b)
                cache[key] = s
            if key == prev:
                ap(s[-1])
            else:
                ap(s)
                prev = key
        ap("\x1b[0m\n")
    out[-1] = "\x1b[0m"
    return "".join(out)


def main():
    ap = argparse.ArgumentParser(description="player")
    ap.add_argument("--loop", action="store_true", help="repeat")
    ap.add_argument("--no-audio", action="store_true", help="mute")
    ap.add_argument("--no-fit", action="store_true",
                    help="unscaled")
    ap.add_argument("--mode", choices=["symbols", "filled"], help="style")
    ap.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    meta, audio, frames = load()
    w, h, fps = meta["w"], meta["h"], meta["fps"]
    mode = args.mode or meta["mode"]
    if sys.stdout.isatty() and not args.no_fit and make_room(w, h, args):
        return
    n = w * h
    size = 3 * n
    lo = int.from_bytes(b"\x7f" * size, "little")
    hi = int.from_bytes(b"\x80" * size, "little")
    cell = make_exact(shade_table()) if mode in ("filled", "exact") else cell_classic
    rows = layout(w, h, not args.no_fit)
    total = meta["frames"]
    sound = None
    if audio is not None and not args.no_audio:
        sound = Audio(audio, meta.get("audio", "wav"))

    enable_vt()
    out = sys.stdout.buffer
    out.write(b"\x1b[?1049h\x1b[?25l\x1b[2J")
    try:
        while True:
            if sound:
                sound.start()
            cache = {}
            prev = 0
            t0 = time.perf_counter()
            i = 0
            chunk, at = b"", 0
            ci = 0
            while i < total:
                if at >= len(chunk):  # unpack
                    chunk, at = lzma.decompress(base64.b64decode(frames[ci])), 0
                    ci += 1
                delta = int.from_bytes(chunk[at:at + size], "little")
                at += size
                prev = ((prev & lo) + (delta & lo)) ^ ((prev ^ delta) & hi)  # add
                pos = sound.position() if sound else None
                if pos:  # sync
                    now = time.perf_counter()
                    if abs((now - t0) - pos) > 0.04:
                        t0 = now - pos
                due = t0 + (i + 1) / fps
                now = time.perf_counter()
                if now > due and i + 1 < total:
                    i += 1  # skip
                    continue
                d = prev.to_bytes(size, "little")
                if len(cache) > 300000:
                    cache.clear()
                out.write(render(d, rows, n, cache, cell).encode())
                out.flush()
                wait = t0 + (i + 1) / fps - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                i += 1
            if sound:  # tail
                while sound.position() and sound.cmd("status %s mode" % sound.alias) == 0 \
                        and sound.buf.value == "playing":
                    time.sleep(0.05)
                sound.stop()
            if not args.loop:
                if total == 1:  # hold
                    while True:
                        time.sleep(1)
                break
    except KeyboardInterrupt:
        pass
    finally:
        if sound:
            sound.close()
        out.write(b"\x1b[0m\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
'''


MEDIA = ("*.mp4 *.webm *.gif *.mkv *.mov *.avi *.wmv *.flv *.m4v *.mpg *.mpeg *.ts *.3gp "
         "*.ogv *.apng *.webp *.png *.jpg *.jpeg *.bmp *.tif *.tiff")


HIDE = {"stdin": subprocess.DEVNULL,
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def fix_wav(w):
    i = w.find(b"data", 12)  # header
    if w[:4] != b"RIFF" or i < 0:
        return w
    w = bytearray(w)
    w[4:8] = (len(w) - 8).to_bytes(4, "little")
    w[i + 4:i + 8] = (len(w) - i - 8).to_bytes(4, "little")
    return bytes(w)


def has_ffmpeg():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _rate(s):
    try:
        a, b = s.split("/")
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, AttributeError):
        return 0.0


def probe(path):
    """probe"""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,r_frame_rate,nb_frames"
         ":stream_side_data=rotation:stream_tags=rotate:format=duration",
         "-of", "json", path], capture_output=True, text=True, **HIDE)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "unreadable")
    info = json.loads(r.stdout)
    if not info.get("streams"):
        raise RuntimeError("novideo")
    s = info["streams"][0]
    w, h = int(s["width"]), int(s["height"])
    rot = 0
    for sd in s.get("side_data_list", []):
        rot = int(float(sd.get("rotation", 0) or 0))
    rot = rot or int(s.get("tags", {}).get("rotate", 0) or 0)
    if abs(rot) % 180 == 90:
        w, h = h, w
    fps = _rate(s.get("avg_frame_rate")) or _rate(s.get("r_frame_rate"))
    if not (0 < fps <= 240):
        fps = 30.0
    dur = float(info.get("format", {}).get("duration", 0) or 0)
    est = int(s.get("nb_frames", 0) or 0) or int(round(dur * fps))
    return w, h, fps, est


def frames_ffmpeg(path, cols, rows, fps):
    """decode"""
    vf = f"fps={fps},scale={cols}:{rows}:flags=area,format=rgb24"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-an", "-sn", "-vf", vf,
                          "-f", "rawvideo", "pipe:1"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **HIDE)
    size = cols * rows * 3
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(rows, cols, 3)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def frames_cv2(cap, cols, rows):
    import cv2
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        small = cv2.resize(frame, (cols, rows), interpolation=cv2.INTER_AREA)
        yield cv2.cvtColor(small, cv2.COLOR_BGR2RGB)


def extract_audio(path):
    """audio"""
    if not shutil.which("ffmpeg"):
        return None, None
    for codec, fmt in ((["-c:a", "libmp3lame", "-b:a", "192k", "-ar", "44100"], "mp3"),
                       (["-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2"], "wav")):
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn"] + codec
                           + ["-f", fmt, "pipe:1"], capture_output=True, **HIDE)
        if r.returncode == 0 and len(r.stdout) > 1000:
            return (fix_wav(r.stdout) if fmt == "wav" else r.stdout), fmt
        if b"Output file does not contain any stream" in r.stderr or \
                b"does not contain any stream" in r.stderr:
            break
    return None, None


def pack(rgb, quality):
    """pack"""
    if quality == "small":
        rgb = np.clip(np.rint(rgb.astype(np.float32) / 4) * 4, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(rgb.transpose(2, 0, 1)).reshape(-1)


def default_output(video):
    stem = re.sub(r"\W", "_", os.path.splitext(os.path.basename(video))[0])
    return os.path.join(os.path.dirname(os.path.abspath(video)), f"ascii_{stem}.py")


def convert(video, width=None, mode="symbols", audio=True, output=None, progress=None,
            quality="exact"):
    """convert"""
    if not os.path.isfile(video):
        raise RuntimeError("missing")
    if has_ffmpeg():
        vw, vh, fps, total = probe(video)
        cap = None
    else:
        import cv2
        cap = cv2.VideoCapture(video)
        if not cap.isOpened():
            raise RuntimeError("unreadable")
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0

    cols = width or shutil.get_terminal_size((160, 45)).columns
    cols = max(8, min(cols, vw))
    rows = max(2, round(cols * vh / vw * CHAR_ASPECT))
    out_path = output or default_output(video)
    sound, kind = extract_audio(video) if audio else (None, None)
    per = max(1, min(60, round(fps)))  # chunk

    src = frames_ffmpeg(video, cols, rows, fps) if cap is None else frames_cv2(cap, cols, rows)
    tmp = out_path + ".part"
    n = 0
    with open(tmp, "w", encoding="ascii", newline="\n") as f:
        f.write(PLAYER.replace("__RAMP__", repr(RAMP)).replace("__CONTRAST__", repr(CONTRAST))
                .replace("__INK__", repr(MAX_INK)))
        f.write("\n#@@ASCII_DATA@@\n")
        if sound:
            f.write("#A" + base64.b64encode(sound).decode() + "\n")
        prev = None
        buf = []

        def flush():
            data = lzma.compress(b"".join(buf), preset=9)
            f.write("#C" + base64.b64encode(data).decode() + "\n")
            buf.clear()

        for rgb in src:
            cur = pack(rgb, quality)
            buf.append((cur if prev is None else cur - prev).tobytes())  # delta
            prev = cur
            n += 1
            if len(buf) == per:
                flush()
            if progress:
                progress(n, max(total, n))
        if buf:
            flush()
        meta = {"w": cols, "h": rows, "fps": fps, "mode": mode, "frames": n,
                "audio": kind, "quality": quality}
        f.write("#M" + json.dumps(meta) + "\n")
    if cap is not None:
        cap.release()
    if n == 0:
        os.remove(tmp)
        raise RuntimeError("noframes")
    os.replace(tmp, out_path)
    return out_path


def play(path):
    """play"""
    py = sys.executable
    if py.lower().endswith("pythonw.exe"):
        py = py[:-len("pythonw.exe")] + "python.exe"
    d = os.path.dirname(path)
    if os.name == "nt":
        if shutil.which("conhost.exe"):  # resizable
            subprocess.Popen(["conhost.exe", py, path], cwd=d)
        else:
            subprocess.Popen([py, path], cwd=d, creationflags=subprocess.CREATE_NEW_CONSOLE)
    elif sys.platform == "darwin":
        subprocess.Popen(["osascript", "-e",
                          f'tell app "Terminal" to do script "{py} \\"{path}\\""'])
    else:
        term = shutil.which("x-terminal-emulator") or shutil.which("gnome-terminal") or "xterm"
        subprocess.Popen([term, "-e", py, path])


def ui():
    import threading
    import tkinter as tk
    from tkinter import filedialog, ttk

    root = tk.Tk()
    root.title("ascii")
    root.resizable(False, False)
    frm = ttk.Frame(root, padding=14)
    frm.grid()

    st = {"file": None, "out": None, "done": 0, "total": 0, "state": "ready", "busy": False,
          "err": ""}
    name = tk.StringVar(value="none")
    saved = tk.StringVar(value="")
    width = tk.IntVar(value=160)
    mode = tk.StringVar(value="symbols")
    quality = tk.StringVar(value="exact")
    sound = tk.BooleanVar(value=True)
    status = tk.StringVar(value="ready")

    def browse():
        p = filedialog.askopenfilename(filetypes=[("media", MEDIA), ("all", "*.*")])
        if p:
            st["file"] = p
            name.set(os.path.basename(p))
            btn_play.state(["disabled"])
            btn_open.state(["disabled"])
            saved.set("")
            status.set("ready")

    def work(opts, out):
        try:
            st["out"] = convert(st["file"], output=out,
                                progress=lambda d, t: st.update(done=d, total=t), **opts)
            st["state"] = "saved"
        except Exception as e:
            st["state"] = "error"
            st["err"] = str(e) or type(e).__name__
        st["busy"] = False

    def start():
        if not st["file"]:
            status.set("nofile")
            return
        if st["busy"]:
            return
        try:
            opts = {"width": int(width.get()), "mode": mode.get(), "audio": sound.get(),
                    "quality": quality.get()}
        except (tk.TclError, ValueError):
            status.set("badwidth")
            return
        guess = default_output(st["file"])
        out = filedialog.asksaveasfilename(
            initialdir=os.path.dirname(guess), initialfile=os.path.basename(guess),
            defaultextension=".py", filetypes=[("python", "*.py")])
        if not out:
            return
        st.update(busy=True, done=0, total=0, state="converting", err="")
        saved.set("")
        btn_go.state(["disabled"])
        btn_play.state(["disabled"])
        btn_open.state(["disabled"])
        threading.Thread(target=work, args=(opts, out), daemon=True).start()
        poll()

    def reveal():
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(st["out"])])
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open",
                              os.path.dirname(st["out"])])

    def poll():
        bar["value"] = 100 * st["done"] / st["total"] if st["total"] else 0
        status.set(st["state"])
        if st["busy"]:
            root.after(100, poll)
        else:
            btn_go.state(["!disabled"])
            if st["state"] == "saved":
                bar["value"] = 100
                saved.set(st["out"])
                btn_play.state(["!disabled"])
                btn_open.state(["!disabled"])
            else:
                saved.set(st["err"])

    ttk.Button(frm, text="browse", command=browse).grid(row=0, column=0, sticky="we")
    ttk.Label(frm, textvariable=name, width=28).grid(row=0, column=1, sticky="w", padx=8)
    ttk.Label(frm, text="width").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Spinbox(frm, from_=20, to=2000, increment=10, textvariable=width, width=8).grid(
        row=1, column=1, sticky="w", padx=8)
    ttk.Label(frm, text="mode").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Combobox(frm, values=["symbols", "filled"], textvariable=mode, state="readonly",
                 width=8).grid(row=2, column=1, sticky="w", padx=8)
    ttk.Label(frm, text="quality").grid(row=3, column=0, sticky="w", pady=4)
    ttk.Combobox(frm, values=["exact", "small"], textvariable=quality, state="readonly",
                 width=8).grid(row=3, column=1, sticky="w", padx=8)
    ttk.Checkbutton(frm, text="audio", variable=sound).grid(row=4, column=1, sticky="w", padx=8)
    bar = ttk.Progressbar(frm, length=260, maximum=100)
    bar.grid(row=5, column=0, columnspan=2, pady=10)
    btn_go = ttk.Button(frm, text="convert", command=start)
    btn_go.grid(row=6, column=0, sticky="we")
    btn_play = ttk.Button(frm, text="play", command=lambda: play(st["out"]))
    btn_play.grid(row=6, column=1, sticky="w", padx=8)
    btn_play.state(["disabled"])
    btn_open = ttk.Button(frm, text="open", command=reveal)
    btn_open.grid(row=6, column=1, sticky="e")
    btn_open.state(["disabled"])
    ttk.Label(frm, textvariable=status).grid(row=7, column=0, columnspan=2, pady=(8, 0))
    ttk.Label(frm, textvariable=saved, wraplength=300, foreground="gray").grid(
        row=8, column=0, columnspan=2)
    root.mainloop()


def main():
    if len(sys.argv) == 1:
        ui()
        return
    ap = argparse.ArgumentParser(description="converter")
    ap.add_argument("video")
    ap.add_argument("--width", type=int, default=None, help="columns")
    ap.add_argument("--mode", choices=["symbols", "filled"], default="symbols")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--quality", choices=["exact", "small"], default="exact")
    ap.add_argument("-o", "--output", help="output")
    args = ap.parse_args()

    def prog(d, t):
        print(f"\r{d}/{t}", end="", flush=True)

    try:
        out = convert(args.video, args.width, args.mode, not args.no_audio, args.output, prog,
                      args.quality)
    except RuntimeError as e:
        sys.exit(f"error: {e}")
    print(f"\ndone\n{out}")


if __name__ == "__main__":
    main()

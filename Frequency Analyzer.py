import tkinter as tk
from tkinter import ttk, messagebox
import pyaudio
import struct
import threading
import math
import winsound
import numpy as np
from collections import deque

# ── Color palette ─────────────────────────────────────────────────────────────
BG      = "#0d1117"   # near-black background
PANEL   = "#161b22"   # slightly lighter panels
CARD    = "#21262d"   # card surfaces
BORDER  = "#30363d"   # subtle borders
CYAN    = "#58a6ff"   # blue accent
GREEN   = "#3fb950"   # in-tune green
YELLOW  = "#d29922"   # sharp/flat yellow
RED     = "#f85149"   # out-of-range red
TEXT    = "#c9d1d9"   # main text
DIM     = "#8b949e"   # secondary text
WHITE   = "#ffffff"

# Bar fill colors (brighter than status indicators)
BAR_GREEN  = "#00ff88"
BAR_YELLOW = "#ffd700"
BAR_RED    = "#ff4444"


NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Full note-name → Hz map (C0 through B8)
NOTE_MAP: dict[str, float] = {}
for _midi in range(128):
    _oct   = (_midi // 12) - 1
    _name  = NOTE_NAMES[_midi % 12]
    _freq  = 440.0 * (2 ** ((_midi - 69) / 12))
    # store both sharp and flat names
    NOTE_MAP[f"{_name}{_oct}".upper()] = _freq
    if "#" in _name:
        _flat = NOTE_NAMES[(_midi % 12) + 1] if (_midi % 12) < 11 else "B"
        flat_names = {
            "C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab", "A#": "Bb",
        }
        if _name in flat_names:
            NOTE_MAP[f"{flat_names[_name]}{_oct}".upper()] = _freq


def freq_to_note(freq: float) -> str:
    if freq <= 0:
        return ""
    try:
        h = round(12 * math.log2(freq / 440.0)) + 69
        octave = (h // 12) - 1
        return f"{NOTE_NAMES[h % 12]}{octave}"
    except Exception:
        return ""


def note_to_freq(note_str: str) -> float | None:
    """Parse a note like 'A4', 'C#3', 'Bb5' → Hz, or None if invalid."""
    key = note_str.strip().upper()
    return NOTE_MAP.get(key)


class FrequencyAnalyzer:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Frequency Analyzer")
        self.root.geometry("820x660")
        self.root.resizable(False, False)
        self.root.configure(bg=BG)

        # State
        self.goal_var      = tk.StringVar(value="130")
        self.note_goal_var = tk.StringVar(value="")
        self.current_var   = tk.DoubleVar(value=0.0)
        self.device_var    = tk.StringVar()
        self.is_muted      = False
        self.is_listening  = False
        self.stream        = None
        self.p             = None
        self.lock          = threading.Lock()
        self.device_index  = None   # None → default microphone
        self.tone_thread   = None
        self.freq_history  = deque(maxlen=12)  # median smoothing buffer
        self.last_displayed_freq = 0.0

        self.p           = pyaudio.PyAudio()
        self.device_list = self._enumerate_devices()

        self.create_ui()
        self.start_audio()

    # ── Device enumeration ────────────────────────────────────────────────────

    def _enumerate_devices(self):
        devices = [("Default Microphone", None)]
        for i in range(self.p.get_device_count()):
            info = self.p.get_device_info_by_index(i)
            if info.get("maxInputChannels", 0) > 0:
                devices.append((info.get("name", f"Device {i}"), i))
        return devices

    # ── UI construction ───────────────────────────────────────────────────────

    def _label(self, parent, text, size=11, bold=False, color=TEXT, **kw):
        font = ("Segoe UI", size, "bold" if bold else "normal")
        return tk.Label(parent, text=text, font=font, fg=color, bg=parent["bg"], **kw)

    def _entry(self, parent, textvariable, width=10):
        e = tk.Entry(
            parent, textvariable=textvariable,
            font=("Segoe UI", 13), width=width,
            justify="center",
            bg=CARD, fg=WHITE, insertbackground=WHITE,
            relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER,
            highlightcolor=CYAN,
        )
        return e

    def create_ui(self):
        # ── Title bar ──────────────────────────────────────────────────────────
        title_frame = tk.Frame(self.root, bg=PANEL, height=56)
        title_frame.pack(fill="x")
        tk.Label(
            title_frame, text="FREQUENCY  ANALYZER",
            font=("Segoe UI", 17, "bold"), fg=CYAN, bg=PANEL,
        ).pack(pady=14)

        # ── Controls row ───────────────────────────────────────────────────────
        ctrl = tk.Frame(self.root, bg=BG)
        ctrl.pack(fill="x", padx=30, pady=(18, 4))

        # Device selector (left)
        dev_card = tk.Frame(ctrl, bg=CARD, padx=14, pady=10,
                            highlightthickness=1, highlightbackground=BORDER)
        dev_card.pack(side="left", fill="y")
        self._label(dev_card, "INPUT DEVICE", size=9, color=DIM).pack(anchor="w")

        device_names = [name for name, _ in self.device_list]
        self.device_var.set(device_names[0])
        self.device_combo = ttk.Combobox(
            dev_card, textvariable=self.device_var,
            values=device_names, state="readonly",
            font=("Segoe UI", 11), width=28,
        )
        self._style_combo()
        self.device_combo.pack(pady=(4, 0))
        self.device_combo.bind("<<ComboboxSelected>>", self.on_device_change)

        # Goal inputs (right)
        goal_card = tk.Frame(ctrl, bg=CARD, padx=14, pady=10,
                             highlightthickness=1, highlightbackground=BORDER)
        goal_card.pack(side="right", fill="y")

        row1 = tk.Frame(goal_card, bg=CARD)
        row1.pack(anchor="w")
        self._label(row1, "FREQUENCY GOAL", size=9, color=DIM).pack(side="left")

        row2 = tk.Frame(goal_card, bg=CARD)
        row2.pack(pady=(4, 0))

        self.goal_entry = self._entry(row2, self.goal_var, width=8)
        self.goal_entry.pack(side="left")
        self._label(row2, "Hz", color=DIM).pack(side="left", padx=(6, 20))

        self._label(row2, "or note", color=DIM).pack(side="left", padx=(0, 6))
        self.note_entry = self._entry(row2, self.note_goal_var, width=5)
        self.note_entry.pack(side="left")
        self._label(row2, "(e.g. A4)", color=DIM, size=9).pack(side="left", padx=(4, 16))

        self.play_btn = tk.Button(
            row2, text="▶  PLAY TONE",
            font=("Segoe UI", 10, "bold"),
            fg=BG, bg=CYAN, activebackground="#3390ff", activeforeground=BG,
            relief="flat", bd=0, padx=12, pady=4,
            cursor="hand2", command=self.play_tone,
        )
        self.play_btn.pack(side="left")

        self.goal_entry.bind("<KeyRelease>", self._on_hz_change)
        self.note_entry.bind("<KeyRelease>", self._on_note_change)
        self.note_entry.bind("<FocusOut>",   self._on_note_change)

        # ── Current frequency display ──────────────────────────────────────────
        disp = tk.Frame(self.root, bg=BG)
        disp.pack(pady=(22, 0))

        self._label(disp, "CURRENT FREQUENCY", size=10, color=DIM).pack()

        self.current_label = tk.Label(
            disp, text="0 Hz",
            font=("Segoe UI", 64, "bold"), fg=DIM, bg=BG,
        )
        self.current_label.pack()

        self.note_display = tk.Label(
            disp, text="",
            font=("Segoe UI", 30, "bold"), fg=CYAN, bg=BG,
        )
        self.note_display.pack(pady=(2, 0))

        # ── Meter bar ─────────────────────────────────────────────────────────
        # 20 segments × 5 Hz = 100 Hz total range (goal ± 50 Hz)
        meter_frame = tk.Frame(self.root, bg=BG)
        meter_frame.pack(pady=(24, 0), padx=30)

        self.canvas = tk.Canvas(
            meter_frame, width=740, height=100,
            bg=PANEL, highlightthickness=1, highlightbackground=BORDER,
        )
        self.canvas.pack()

        # Frequency labels below bar
        lbl_row = tk.Frame(self.root, bg=BG)
        lbl_row.pack(fill="x", padx=30)
        self.lbl_left  = self._label(lbl_row, "80 Hz",  size=9, color=DIM)
        self.lbl_mid   = self._label(lbl_row, "130 Hz", size=9, color=DIM)
        self.lbl_right = self._label(lbl_row, "180 Hz", size=9, color=DIM)
        self.lbl_left.pack(side="left")
        self.lbl_mid.pack(side="left", expand=True)
        self.lbl_right.pack(side="right")

        # ── Bottom controls ────────────────────────────────────────────────────
        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(pady=(20, 0))

        self.mute_btn = tk.Button(
            bottom, text="MUTE MIC",
            font=("Segoe UI", 11, "bold"),
            fg=TEXT, bg=CARD, activebackground=BORDER, activeforeground=WHITE,
            relief="flat", bd=0, padx=20, pady=8,
            highlightthickness=1, highlightbackground=BORDER,
            cursor="hand2", command=self.toggle_mute,
        )
        self.mute_btn.pack()

        self.status_label = self._label(self.root, "Listening to default microphone…", color=GREEN)
        self.status_label.pack(pady=(12, 0))

        self.update_bar()

    def _style_combo(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            fieldbackground=CARD,
            background=CARD,
            foreground=WHITE,
            selectbackground=ACCENT if hasattr(self, "_") else CARD,
            selectforeground=WHITE,
            arrowcolor=CYAN,
            bordercolor=BORDER,
            lightcolor=CARD,
            darkcolor=CARD,
        )
        style.map("TCombobox",
                  fieldbackground=[("readonly", CARD)],
                  foreground=[("readonly", WHITE)],
                  selectbackground=[("readonly", CARD)])

    # ── Event handlers ────────────────────────────────────────────────────────

    def _on_hz_change(self, event=None):
        self.note_goal_var.set("")   # clear note field when Hz typed
        self.update_bar()

    def _on_note_change(self, event=None):
        note_str = self.note_goal_var.get().strip()
        if note_str:
            freq = note_to_freq(note_str)
            if freq is not None:
                self.goal_var.set(str(int(round(freq))))
                self.update_bar()

    def on_device_change(self, event=None):
        name = self.device_var.get()
        for dev_name, dev_idx in self.device_list:
            if dev_name == name:
                self.device_index = dev_idx
                break
        self.cleanup_audio()
        self.start_audio()
        status = f"Listening: {name}…"
        self.status_label.config(text=status, fg=GREEN)

    def toggle_mute(self):
        self.is_muted = not self.is_muted
        if self.is_muted:
            self.mute_btn.config(text="UNMUTE MIC", fg=YELLOW, bg=CARD)
            self.current_label.config(text="MUTED", fg=DIM)
            self.note_display.config(text="")
            self.canvas.delete("all")
            self.status_label.config(text="Microphone muted", fg=YELLOW)
        else:
            self.mute_btn.config(text="MUTE MIC", fg=TEXT, bg=CARD)
            self.status_label.config(
                text=f"Listening: {self.device_var.get()}…", fg=GREEN)
            self.update_bar()

    def play_tone(self):
        try:
            goal_str = self.goal_var.get().strip()
            freq = int(goal_str) if goal_str else 130
            freq = max(37, min(32767, freq))
        except ValueError:
            return

        def _play():
            self.play_btn.config(text="■  STOP", bg=RED, fg=WHITE)
            try:
                winsound.Beep(freq, 3000)   # 3-second tone
            except Exception:
                pass
            self.play_btn.config(text="▶  PLAY TONE", bg=CYAN, fg=BG)

        if self.tone_thread and self.tone_thread.is_alive():
            # winsound.Beep blocks; no clean cancel — just ignore second click
            return
        self.tone_thread = threading.Thread(target=_play, daemon=True)
        self.tone_thread.start()

    # ── Audio ─────────────────────────────────────────────────────────────────

    def start_audio(self):
        self.cleanup_audio()
        kw = dict(
            format=pyaudio.paInt16,
            channels=1,
            rate=44100,
            input=True,
            frames_per_buffer=2048,
            stream_callback=self.audio_callback,
        )
        if self.device_index is not None:
            kw["input_device_index"] = self.device_index
        try:
            self.stream = self.p.open(**kw)
            self.is_listening = True
        except Exception as e:
            messagebox.showerror(
                "Microphone Error",
                f"Could not open microphone:\n{e}\n\n"
                "Check Windows Sound settings.",
            )

    def audio_callback(self, in_data, frame_count, time_info, status):
        if self.is_muted or not self.is_listening:
            return (None, pyaudio.paContinue)
        try:
            arr = np.frombuffer(in_data, dtype=np.int16).astype(np.float32)

            # Silence gate — lower threshold to avoid cutting out during humming
            rms = np.sqrt(np.mean(arr ** 2))
            if rms < 80:
                self.freq_history.clear()
                with self.lock:
                    self.current_var.set(0.0)
                self.last_displayed_freq = 0.0
                self.root.after(0, self.update_bar)
                return (None, pyaudio.paContinue)

            freq = self.detect_pitch(arr, 44100)
            if 30 < freq < 1200:
                self.freq_history.append(freq)
                smoothed = float(np.median(self.freq_history))
                # Only redraw if frequency changed by more than 1 Hz
                if abs(smoothed - self.last_displayed_freq) >= 1.0:
                    self.last_displayed_freq = smoothed
                    with self.lock:
                        self.current_var.set(smoothed)
                    self.root.after(0, self.update_bar)
        except Exception:
            pass
        return (None, pyaudio.paContinue)

    def detect_pitch(self, arr: np.ndarray, sample_rate: int) -> float:
        """Fast FFT-based autocorrelation pitch detection."""
        arr = arr - arr.mean()
        n = len(arr)
        # Zero-pad to next power of 2 for speed
        fft_size = 1 << (2 * n - 1).bit_length()
        fft = np.fft.rfft(arr, n=fft_size)
        autocorr = np.fft.irfft(fft * np.conj(fft))[:n].real

        # Search range: 30 Hz – 1200 Hz
        min_lag = int(sample_rate / 1200)
        max_lag = int(sample_rate / 30)
        max_lag = min(max_lag, n - 1)

        segment = autocorr[min_lag:max_lag]
        if len(segment) == 0:
            return 0.0
        peak_lag = int(np.argmax(segment)) + min_lag

        # Parabolic interpolation for sub-sample accuracy
        if 0 < peak_lag < n - 1:
            alpha = autocorr[peak_lag - 1]
            beta  = autocorr[peak_lag]
            gamma = autocorr[peak_lag + 1]
            denom = (alpha - 2 * beta + gamma)
            if denom != 0:
                peak_lag += 0.5 * (alpha - gamma) / denom

        return round(sample_rate / peak_lag, 1)

    # ── Drawing ───────────────────────────────────────────────────────────────

    def update_bar(self):
        try:
            goal_str = self.goal_var.get().strip()
            goal    = int(goal_str) if goal_str else 130
            current = self.current_var.get()

            # ── Big frequency number ──────────────────────────────────────────
            display = f"{int(current)} Hz" if current > 0 else "0 Hz"
            diff    = abs(current - goal)
            if current <= 0:
                color = DIM
            elif diff <= 5:
                color = GREEN
            elif current < goal:
                color = YELLOW
            else:
                color = RED
            self.current_label.config(text=display, fg=color)
            self.note_display.config(text=freq_to_note(current) if current > 0 else "")

            # ── Meter bar — 20 segments, 5 Hz each, 100 Hz total range ────────
            # Range: [goal-50, goal+50]
            NUM_SEG   = 20
            HZ_PER    = 5          # 5 Hz per segment
            SPAN      = NUM_SEG * HZ_PER   # 100 Hz
            left_f    = goal - SPAN // 2   # goal - 50
            right_f   = goal + SPAN // 2   # goal + 50

            C_W, C_H  = 740, 100
            BAR_W     = 31         # segment width (px)
            GAP       =  5         # gap between segments
            total_px  = NUM_SEG * (BAR_W + GAP) - GAP
            start_x   = (C_W - total_px) // 2

            self.canvas.delete("all")

            # How many segments to fill
            fill_segs = 0
            if current > 0:
                fill_segs = max(0, min(NUM_SEG,
                    int(((current - left_f) / SPAN) * NUM_SEG)))

            if current <= 0:
                fill_color = CARD
            elif diff <= 5:
                fill_color = BAR_GREEN
            elif current < goal:
                fill_color = BAR_YELLOW
            else:
                fill_color = BAR_RED

            for i in range(NUM_SEG):
                x1 = start_x + i * (BAR_W + GAP)
                x2 = x1 + BAR_W
                y1, y2 = 14, 80
                if i < fill_segs:
                    self.canvas.create_rectangle(x1, y1, x2, y2,
                                                 fill=fill_color, outline=BORDER, width=1)
                else:
                    self.canvas.create_rectangle(x1, y1, x2, y2,
                                                 fill=CARD, outline=BORDER, width=1)

            # Goal line — between segment 10 and 11 (center)
            goal_x = start_x + 10 * (BAR_W + GAP) - (GAP // 2)
            self.canvas.create_line(goal_x, 8, goal_x, 88,
                                    fill=GREEN, width=3, dash=(4, 2))
            self.canvas.create_text(goal_x, 96, text=f"{goal} Hz",
                                    fill=GREEN, font=("Segoe UI", 8, "bold"))

            # Frequency tick labels inside the bar (every 4 segments = 20 Hz)
            for i in range(0, NUM_SEG + 1, 4):
                tick_hz = left_f + i * HZ_PER
                tick_x  = start_x + i * (BAR_W + GAP) - (GAP // 2)
                self.canvas.create_text(tick_x, 90,
                                        text=str(tick_hz),
                                        fill=DIM, font=("Segoe UI", 7))

            # Update range labels
            self.lbl_left.config(text=f"{left_f} Hz")
            self.lbl_mid.config(text=f"{goal} Hz")
            self.lbl_right.config(text=f"{right_f} Hz")

        except Exception:
            pass

    # ── Cleanup ───────────────────────────────────────────────────────────────

    def cleanup_audio(self):
        self.is_listening = False
        if self.stream:
            try:
                self.stream.stop_stream()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def cleanup(self):
        self.cleanup_audio()
        if self.p:
            try:
                self.p.terminate()
            except Exception:
                pass
        self.root.destroy()

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self.cleanup)
        self.root.mainloop()


if __name__ == "__main__":
    app = FrequencyAnalyzer()
    app.run()

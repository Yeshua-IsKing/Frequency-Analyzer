# Frequency Analyzer

A real-time microphone frequency analyzer with a modern dark UI. Detects the pitch of your voice or any audio input and displays it live with a visual meter bar.

## Features

- **Real-time pitch detection** — displays the current frequency in Hz as you sing, hum, or play an instrument
- **Musical note display** — shows the closest musical note name (e.g. A4, C#3) alongside the frequency
- **Visual meter bar** — 20-segment bar spanning 100 Hz (goal ± 50 Hz) in 5 Hz increments, color-coded green/yellow/red
- **Frequency goal** — set a target Hz and the meter centers around it with a goal line marker
- **Musical note input** — type a note name (e.g. A4, Bb3, C#5) to auto-fill the frequency goal
- **Play tone** — plays an audio tone at the goal frequency so you can match it by ear
- **Input device selector** — choose from any available microphone or audio input on your system
- **Mute button** — pause microphone input without closing the app

## Requirements

- Windows 10 or 11
- Python 3.12+
- Dependencies:

```
pip install pyaudio numpy
```

## Running from Source

```powershell
python "Frequency Analyzer.py"
```

## Building a Standalone Executable

```powershell
pip install pyinstaller
pyinstaller --onefile --windowed "Frequency Analyzer.py"
```

The `.exe` will be output to the `dist/` folder and can be run on any Windows machine without Python installed.

## How It Works

Audio is captured from the selected input device using PyAudio. Each buffer of samples is analyzed using FFT-based autocorrelation (via NumPy) to detect the fundamental frequency. Parabolic interpolation refines the peak to sub-sample accuracy, and a median smoothing buffer stabilizes the output.

## Color Guide

| Color | Meaning |
|-------|---------|
| Green | Within ±5 Hz of goal |
| Yellow | Below goal by more than 5 Hz |
| Red | Above goal by more than 5 Hz |

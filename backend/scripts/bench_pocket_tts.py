"""Step 0 controlled listening & latency benchmark for Kyutai Pocket TTS (single-call vs generate_audio_stream).

Usage:
    cd d:\\codemon\\backend
    .\\.venv\\Scripts\\python.exe scripts\\bench_pocket_tts.py
    .\\.venv\\Scripts\\python.exe scripts\\bench_pocket_tts.py --voice all
    .\\.venv\\Scripts\\python.exe scripts\\bench_pocket_tts.py --voice cosette --out scripts\\bench_out
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import time
import wave

import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

DEFAULT_VOICES = ("cosette", "javert", "fantine", "marius")

BENCH_SAMPLES: dict[str, str] = {
    "coach_short": (
        "Pause right here on your swap function. Right now it takes two plain integers, "
        "so C copies x and y into local variables. Change the parameters to int pointer a "
        "and int pointer b, then call swap of address of x, address of y."
    ),
    "teach_medium": (
        "Think of a pointer as a sticky note holding a room number rather than the furniture "
        "inside the room. When you declare int pointer p and assign address of x, p stores "
        "where x lives in memory. Dereferencing with dereferenced p walks straight to that "
        "room and reads or changes the actual value. That is why forgetting to check for "
        "null before dereferencing crashes immediately: address zero is reserved by the "
        "operating system, so the hardware triggers a segmentation fault the instant your "
        "code tries to touch it."
    ),
    "teach_long": (
        "Let us trace binary search on a sorted array of seven numbers, from ten up to seventy, "
        "looking for fifty. Start with low at index zero and high at index six. On step one, "
        "mid is three, and arr of three is forty. Since forty is smaller than fifty, everything "
        "from index zero through three can never be our answer, so we move low to mid plus one, "
        "which is four. On step two, low is four and high is six, so mid is five and arr of five "
        "is sixty. Sixty is too big, so we pull high down to mid minus one, which is four. On "
        "step three, low and high both land on four, mid is four, and arr of four equals fifty. "
        "Notice the classic off by one trap: if you write low less than high instead of low less "
        "than or equal to high, the loop stops one step early and misses that exact final slot."
    ),
}


def _to_float32_mono(waveform) -> np.ndarray:
    arr = waveform.detach().cpu().numpy() if hasattr(waveform, "detach") else np.asarray(waveform)
    arr = np.asarray(arr, dtype=np.float32).squeeze()
    return arr.reshape(-1) if arr.ndim > 1 else arr


def _write_wav(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm16 = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())


def bench_single(model, voice_state, text: str, out_path: Path) -> dict[str, float]:
    t0 = time.perf_counter()
    waveform = model.generate_audio(voice_state, text)
    total_s = time.perf_counter() - t0
    audio = _to_float32_mono(waveform)
    sr = int(model.sample_rate)
    dur_s = audio.size / sr if sr else 0.0
    _write_wav(out_path, audio, sr)
    return {
        "ttfc_s": total_s,
        "total_s": total_s,
        "dur_s": dur_s,
        "rtf": (total_s / dur_s) if dur_s > 0 else 0.0,
        "xrt": (dur_s / total_s) if total_s > 0 else 0.0,
        "chunks": 1,
        "max_gap_s": total_s,
    }


def bench_stream(model, voice_state, text: str, out_path: Path) -> dict[str, float]:
    chunks: list[np.ndarray] = []
    t0 = time.perf_counter()
    prev_t = t0
    ttfc_s = 0.0
    max_gap_s = 0.0

    for chunk in model.generate_audio_stream(voice_state, text):
        now = time.perf_counter()
        if not chunks:
            ttfc_s = now - t0
        gap = now - prev_t
        if gap > max_gap_s:
            max_gap_s = gap
        prev_t = now
        chunks.append(_to_float32_mono(chunk))

    total_s = time.perf_counter() - t0
    audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    sr = int(model.sample_rate)
    dur_s = audio.size / sr if sr else 0.0
    _write_wav(out_path, audio, sr)
    return {
        "ttfc_s": ttfc_s,
        "total_s": total_s,
        "dur_s": dur_s,
        "rtf": (total_s / dur_s) if dur_s > 0 else 0.0,
        "xrt": (dur_s / total_s) if total_s > 0 else 0.0,
        "chunks": len(chunks),
        "max_gap_s": max_gap_s,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Controlled listening & latency benchmark for Pocket TTS (single vs stream)."
    )
    parser.add_argument(
        "--voice",
        default="cosette",
        help="Preset voice name (cosette, javert, fantine, marius) or 'all'.",
    )
    parser.add_argument(
        "--sample",
        default="all",
        choices=("all", *BENCH_SAMPLES.keys()),
        help="Which benchmark sample to run (default: all).",
    )
    parser.add_argument(
        "--text",
        default=None,
        help="Optional custom text to benchmark instead of built-in samples.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "bench_out",
        help="Directory to write comparison WAV files.",
    )
    args = parser.parse_args()

    from pocket_tts import TTSModel

    voices = list(DEFAULT_VOICES) if args.voice == "all" else [args.voice]
    samples = (
        {"custom": args.text.strip()}
        if args.text
        else (BENCH_SAMPLES if args.sample == "all" else {args.sample: BENCH_SAMPLES[args.sample]})
    )

    t_load = time.perf_counter()
    print("Loading Pocket TTSModel...", flush=True)
    model = TTSModel.load_model()
    print(f"Model loaded in {time.perf_counter() - t_load:.2f}s (sample_rate={model.sample_rate} Hz)\n", flush=True)

    voice_states = {}
    for v in voices:
        tv = time.perf_counter()
        voice_states[v] = model.get_state_for_audio_prompt(v)
        print(f"Encoded voice '{v}' in {time.perf_counter() - tv:.2f}s", flush=True)

    # Warm-up one short utterance so JIT/allocator overhead doesn't skew row #1
    _ = model.generate_audio(voice_states[voices[0]], "Warmup check.")
    print("Warm-up complete.\n", flush=True)

    header = (
        f"{'voice':<10} {'sample':<13} {'mode':<7} {'TTFC(s)':>8} {'total(s)':>9} "
        f"{'audio(s)':>9} {'RTF':>6} {'xRT':>6} {'chunks':>7} {'maxGap(s)':>10}"
    )
    print(header)
    print("-" * len(header))

    saved_files: list[Path] = []
    for v in voices:
        vs = voice_states[v]
        for s_name, text in samples.items():
            single_wav = args.out / f"{v}_{s_name}_single.wav"
            stream_wav = args.out / f"{v}_{s_name}_stream.wav"

            r_single = bench_single(model, vs, text, single_wav)
            saved_files.append(single_wav)
            print(
                f"{v:<10} {s_name:<13} {'single':<7} {r_single['ttfc_s']:>8.2f} {r_single['total_s']:>9.2f} "
                f"{r_single['dur_s']:>9.2f} {r_single['rtf']:>6.2f} {r_single['xrt']:>6.2f} "
                f"{int(r_single['chunks']):>7} {r_single['max_gap_s']:>10.2f}",
                flush=True,
            )

            r_stream = bench_stream(model, vs, text, stream_wav)
            saved_files.append(stream_wav)
            print(
                f"{v:<10} {s_name:<13} {'stream':<7} {r_stream['ttfc_s']:>8.2f} {r_stream['total_s']:>9.2f} "
                f"{r_stream['dur_s']:>9.2f} {r_stream['rtf']:>6.2f} {r_stream['xrt']:>6.2f} "
                f"{int(r_stream['chunks']):>7} {r_stream['max_gap_s']:>10.2f}",
                flush=True,
            )

    print(f"\nSaved {len(saved_files)} WAV files for side-by-side listening in: {args.out}")


if __name__ == "__main__":
    main()

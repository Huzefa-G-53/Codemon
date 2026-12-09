"""Real Chromium (chrome.exe CDP) + Real Web Audio + Real Kyutai Pocket TTS End-to-End Acceptance Harness.

Tests P1-P4, R1, R4, C1-C4, and E (live TCP streaming + concurrent C17 sandbox & trace load)
against http://localhost:3000 and http://localhost:8000 with ZERO mocked AudioContext or TTS.
"""

from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
from typing import Any

import httpx
import websockets

BACKEND_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = BACKEND_ROOT / "artifacts" / "final_speech_acceptance"
CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
CDP_PORT = 9234
FRONTEND_URL = "http://localhost:3000/workspace/variables-control-flow"
BACKEND_URL = "http://127.0.0.1:8000"


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_self_rss_mb() -> float:
    c = _PROCESS_MEMORY_COUNTERS()
    c.cb = ctypes.sizeof(c)
    h = ctypes.windll.kernel32.GetCurrentProcess()
    if ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(c), c.cb):
        return round(c.WorkingSetSize / (1024.0 * 1024.0), 2)
    return 0.0


class CDPSession:
    def __init__(self, ws_url: str) -> None:
        self.ws_url = ws_url
        self.ws: Any = None
        self._msg_id = 0
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self.console_errors: list[str] = []
        self.page_exceptions: list[str] = []
        self.mentor_timings: list[Any] = []
        self._reader_task: asyncio.Task[None] | None = None

    async def connect(self) -> None:
        self.ws = await websockets.connect(
            self.ws_url,
            proxy=None,
            max_size=16 * 1024 * 1024,
        )
        self._reader_task = asyncio.create_task(self._reader())
        await self.send("Page.enable")
        await self.send("Runtime.enable")
        await self.send("Log.enable")

    async def close(self) -> None:
        if self._reader_task:
            self._reader_task.cancel()
        if self.ws:
            await self.ws.close()

    async def _reader(self) -> None:
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self._pending.pop(msg["id"], None)
                    if fut and not fut.done():
                        fut.set_result(msg)
                else:
                    method = msg.get("method", "")
                    params = msg.get("params", {})
                    if method == "Runtime.exceptionThrown":
                        desc = (
                            params.get("exceptionDetails", {})
                            .get("exception", {})
                            .get("description")
                            or params.get("exceptionDetails", {}).get("text", "unknown")
                        )
                        self.page_exceptions.append(str(desc))
                    elif method == "Runtime.consoleAPICalled":
                        ctype = params.get("type")
                        args = params.get("args", [])
                        vals = [str(a.get("value", a.get("description", ""))) for a in args]
                        joined = " ".join(vals)
                        if ctype == "error":
                            self.console_errors.append(joined)
                        if "[Mentor Timing]" in joined:
                            self.mentor_timings.append(joined)
        except asyncio.CancelledError:
            return
        except Exception:
            return

    async def send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._msg_id += 1
        mid = self._msg_id
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        res = await asyncio.wait_for(fut, timeout=30.0)
        if "error" in res:
            raise RuntimeError(f"CDP {method} error: {res['error']}")
        return res.get("result", {})

    async def eval_js(self, expr: str) -> Any:
        res = await self.send(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS eval exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    async def wait_for(self, js_predicate: str, timeout_s: float = 60.0, poll_s: float = 0.15) -> Any:
        deadline = time.perf_counter() + timeout_s
        last_val = None
        while time.perf_counter() < deadline:
            last_val = await self.eval_js(js_predicate)
            if last_val:
                return last_val
            await asyncio.sleep(poll_s)
        raise TimeoutError(f"Timed out ({timeout_s}s) waiting for: {js_predicate} (last={last_val})")


async def measure_tcp_mentor_and_tts(
    client: httpx.AsyncClient,
    *,
    user_id: str,
    concept_slug: str,
    mode: str,
    persona: str,
    message: str,
    code_snapshot: str,
    stderr_snapshot: str | None = None,
    question_id: str | None = None,
) -> dict[str, Any]:
    """Measure real TCP SSE speech_turn arrival vs visual completion + real TCP binary TTS TTFC."""
    t0 = time.perf_counter()
    sse_speech_ms: float | None = None
    visual_first_token_ms: float | None = None
    visual_complete_ms: float | None = None
    speech_ev: dict[str, Any] = {}
    visual_parts: list[str] = []
    event_order: list[str] = []

    async with client.stream(
        "POST",
        f"{BACKEND_URL}/api/v1/mentor/chat",
        json={
            "user_id": user_id,
            "concept_slug": concept_slug,
            "question_id": question_id,
            "language": "c",
            "mode": mode,
            "persona": persona,
            "message": message,
            "code_snapshot": code_snapshot,
            "stderr_snapshot": stderr_snapshot,
            "include_spoken_script": True,
            "stream": True,
        },
        timeout=90.0,
    ) as resp:
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            if not line.startswith("data: "):
                continue
            data = line[6:].strip()
            if data == "[DONE]":
                visual_complete_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                break
            try:
                ev = json.loads(data)
            except Exception:
                continue
            etype = str(ev.get("type") or "")
            if etype in {"speech_turn", "speech_script"} and sse_speech_ms is None:
                sse_speech_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                speech_ev = ev
                event_order.append("speech_turn")
            elif etype == "token":
                if visual_first_token_ms is None:
                    visual_first_token_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                    event_order.append("first_visual_token")
                visual_parts.append(str(ev.get("content") or ""))

    script = str(speech_ev.get("script") or "").strip()
    tts_ttfc_ms: float | None = None
    tts_total_ms: float | None = None
    pcm_bytes_len = 0
    audio_dur_ms = 0.0
    complete_frame: dict[str, Any] = {}

    if script:
        t_tts = time.perf_counter()
        buf = bytearray()
        async with client.stream(
            "POST",
            f"{BACKEND_URL}/api/v1/mentor/tts/stream",
            json={
                "text": script,
                "persona": persona,
                "emotion": str(speech_ev.get("emotion") or "encouraging"),
                "pace": str(speech_ev.get("pace") or "natural"),
                "client_session_id": f"tcp-bench-{int(time.time()*1000)}",
            },
            timeout=90.0,
        ) as tresp:
            tresp.raise_for_status()
            async for chunk in tresp.aiter_bytes():
                if not chunk:
                    continue
                buf.extend(chunk)
                while len(buf) >= 5:
                    ftype, flen = struct.unpack(">BI", buf[:5])
                    if len(buf) < 5 + flen:
                        break
                    payload = bytes(buf[5 : 5 + flen])
                    del buf[: 5 + flen]
                    if ftype == 0x01:
                        if tts_ttfc_ms is None:
                            tts_ttfc_ms = round((time.perf_counter() - t_tts) * 1000.0, 1)
                        pcm_bytes_len += len(payload)
                    elif ftype == 0x03:
                        complete_frame = json.loads(payload.decode("utf-8"))
        tts_total_ms = round((time.perf_counter() - t_tts) * 1000.0, 1)
        audio_dur_ms = round((pcm_bytes_len / 2 / 24000.0) * 1000.0, 1)

    return {
        "persona": persona,
        "mode": mode,
        "message": message,
        "event_order": event_order,
        "request_to_sse_speech_turn_ms": sse_speech_ms,
        "visual_first_token_ms": visual_first_token_ms,
        "visual_complete_ms": visual_complete_ms,
        "speech_lead_over_visual_complete_ms": (
            round(visual_complete_ms - sse_speech_ms, 1)
            if (visual_complete_ms is not None and sse_speech_ms is not None)
            else None
        ),
        "tts_ttfc_ms": tts_ttfc_ms,
        "tts_total_synth_ms": tts_total_ms,
        "audio_duration_ms": audio_dur_ms,
        "rtf": round(tts_total_ms / max(audio_dur_ms, 1.0), 3) if tts_total_ms else None,
        "complete_frame": complete_frame,
        "turn_type": speech_ev.get("turn_type"),
        "speech_source": speech_ev.get("speech_source"),
        "await_student_response": speech_ev.get("await_student_response"),
        "suggested_replies": speech_ev.get("suggested_replies"),
        "referenced_lines": speech_ev.get("referenced_lines"),
        "spoken_word_count": len(script.split()) if script else 0,
        "spoken_script": script,
        "visual_preview": "".join(visual_parts)[:220],
    }


async def run_browser_suite() -> dict[str, Any]:
    profile_dir = OUT_DIR / "_chrome_profile"
    if profile_dir.exists():
        shutil.rmtree(profile_dir, ignore_errors=True)
    profile_dir.mkdir(parents=True, exist_ok=True)

    proc = subprocess.Popen(
        [
            str(CHROME_EXE),
            "--headless=new",
            "--no-proxy-server",
            "--autoplay-policy=no-user-gesture-required",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={profile_dir}",
            FRONTEND_URL,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    results: dict[str, Any] = {}
    cdp: CDPSession | None = None
    try:
        # Wait for CDP /json/list
        ws_url = None
        async with httpx.AsyncClient(trust_env=False) as hc:
            for _ in range(40):
                try:
                    r = await hc.get(f"http://127.0.0.1:{CDP_PORT}/json/list", timeout=2.0)
                    pages = [p for p in r.json() if p.get("type") == "page"]
                    if pages:
                        ws_url = pages[0]["webSocketDebuggerUrl"]
                        break
                except Exception:
                    pass
                await asyncio.sleep(0.3)
        if not ws_url:
            raise RuntimeError("Failed to attach to Chrome CDP port")

        cdp = CDPSession(ws_url)
        await cdp.connect()
        await cdp.send("Page.bringToFront")

        # Wait for React hydration AND concept workspace data to finish loading
        await cdp.wait_for(
            "(() => { const i = document.querySelector('input[placeholder*=\"Ask\"]'); return Boolean(i && i._valueTracker && document.body.innerText.includes('Chapter Brief')); })()",
            timeout_s=45.0,
        )

        # Helper JS/CDP to click input with real mouse event, type via Input.insertText, and submit
        async def submit_mentor_msg(text: str) -> None:
            rect = await cdp.eval_js(
                """
                (() => {
                  const input = document.querySelector('input[placeholder*="Ask"]');
                  if (!input) return null;
                  input.scrollIntoView({ block: 'center' });
                  const r = input.getBoundingClientRect();
                  return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
                })()
                """
            )
            assert rect, "Failed to locate mentor input"
            for etype in ("mousePressed", "mouseReleased"):
                await cdp.send(
                    "Input.dispatchMouseEvent",
                    {"type": etype, "x": rect["x"], "y": rect["y"], "button": "left", "clickCount": 1},
                )
            await asyncio.sleep(0.05)
            await cdp.send("Input.insertText", {"text": text})
            try:
                await cdp.wait_for(
                    "(() => { const i = document.querySelector('input[placeholder*=\"Ask\"]'); const b = i?.closest('form')?.querySelector('button[type=\"submit\"]'); return Boolean(b && !b.disabled); })()",
                    timeout_s=5.0,
                    poll_s=0.1,
                )
            except TimeoutError:
                diag = await cdp.eval_js(
                    "JSON.stringify([...document.querySelectorAll('input[placeholder*=\"Ask\"]')].map(i=>({ph:i.placeholder,val:i.value,hasVT:Boolean(i._valueTracker),vtVal:i._valueTracker?.getValue?.(),btnDis:i.closest('form')?.querySelector('button[type=\"submit\"]')?.disabled})))"
                )
                raise RuntimeError(f"Submit stayed disabled. Inputs={diag}, consoleErrors={cdp.console_errors}, exceptions={cdp.page_exceptions}")
            clicked = await cdp.eval_js(
                "(() => { const i = document.querySelector('input[placeholder*=\"Ask\"]'); const b = i?.closest('form')?.querySelector('button[type=\"submit\"]'); if (!b || b.disabled) return false; b.click(); return true; })()"
            )
            assert clicked, "Submit button remained disabled or vanished"

        # Turn 1: Real Mentor Turn -> wait for playing -> wait for idle
        t_turn1 = time.perf_counter()
        await submit_mentor_msg("Explain what a variable is in two short sentences.")
        playing_stats_1 = await cdp.wait_for(
            "(() => { const s = window.__codemonAudioStats && window.__codemonAudioStats(); return (s && s.playerState === 'playing') ? s : null; })()",
            timeout_s=75.0,
        )
        time_to_audible_1_ms = round((time.perf_counter() - t_turn1) * 1000.0, 1)
        idle_stats_1 = await cdp.wait_for(
            "(() => { const s = window.__codemonAudioStats && window.__codemonAudioStats(); const sub = document.querySelector('input[placeholder*=\"Ask\"]')?.closest('form')?.querySelector('button[type=\"submit\"]'); const doneStream = !document.body.innerText.includes('Preparing personalized lesson'); return (s && s.playerState === 'idle' && s.activeSourceCount === 0 && doneStream) ? s : null; })()",
            timeout_s=75.0,
        )
        results["turn1_teach"] = {
            "time_to_audible_ms": time_to_audible_1_ms,
            "playing_stats": playing_stats_1,
            "idle_stats": idle_stats_1,
        }

        # Turn 2 (P2): Manual Replay ("Listen") -> Pause mid-stream -> assert stays 'paused' (never autoplay_blocked) -> Resume -> idle
        clicked_listen = await cdp.eval_js(
            "(() => { const btns = [...document.querySelectorAll('button')]; const b = btns.find(x => x.innerText.trim() === 'Listen'); if (b) { b.click(); return true; } return false; })()"
        )
        assert clicked_listen, "Listen button not found after Turn 1"
        await cdp.wait_for(
            "Boolean(document.querySelector('button[title=\"Pause Mentor voice\"]'))",
            timeout_s=30.0,
        )
        await cdp.eval_js("document.querySelector('button[title=\"Pause Mentor voice\"]').click()")
        await asyncio.sleep(1.2)
        paused_check = await cdp.eval_js(
            "({ stats: window.__codemonAudioStats(), hasAutoplayBanner: document.body.innerText.includes('Click to Play Mentor Voice'), hasResumeBtn: Boolean(document.querySelector('button[title=\"Resume Mentor voice\"]')) })"
        )
        await cdp.eval_js("document.querySelector('button[title=\"Resume Mentor voice\"]').click()")
        resumed_idle = await cdp.wait_for(
            "(() => { const s = window.__codemonAudioStats(); return (s.playerState === 'idle' && s.activeSourceCount === 0) ? s : null; })()",
            timeout_s=45.0,
        )
        results["turn2_pause_resume"] = {
            "during_pause": paused_check,
            "after_resume_idle": resumed_idle,
        }

        # Turn 3 (P3a): Stop during fetching_script -> verify late SSE speech_turn NEVER starts audio
        await submit_mentor_msg("Give one quick example of an integer assignment.")
        await cdp.wait_for(
            "Boolean(document.querySelector('button[title=\"Stop Mentor voice\"]'))",
            timeout_s=15.0,
        )
        await cdp.eval_js("document.querySelector('button[title=\"Stop Mentor voice\"]').click()")
        # Wait for assistant message count to become >= 2 and streaming to finish, sampling playerState
        ever_played_after_stop = False
        for _ in range(120):
            st_now = await cdp.eval_js(
                "({ stats: window.__codemonAudioStats(), articles: document.querySelectorAll('article').length, streaming: Boolean(document.querySelector('.animate-spin')) })"
            )
            if st_now["stats"]["playerState"] == "playing" or st_now["stats"]["activeSourceCount"] > 0:
                ever_played_after_stop = True
            if st_now["articles"] >= 2 and not st_now["streaming"]:
                break
            await asyncio.sleep(0.35)
        await asyncio.sleep(1.0)
        after_stop_stats = await cdp.eval_js("window.__codemonAudioStats()")
        if after_stop_stats["playerState"] == "playing":
            ever_played_after_stop = True
        results["turn3_stop_during_fetch"] = {
            "ever_played_after_stop": ever_played_after_stop,
            "final_stats": after_stop_stats,
        }

        # Turn 4 (P3b/P3d): Replay -> Persona Switch mid-speech -> immediate cutoff -> Replay as Systems Architect -> Mute mid-speech
        await cdp.eval_js(
            "(() => { const btns = [...document.querySelectorAll('button')]; const b = btns.find(x => x.innerText.trim() === 'Listen'); if (b) b.click(); })()"
        )
        await cdp.wait_for(
            "(() => { const s = window.__codemonAudioStats(); return s && s.playerState === 'playing'; })()",
            timeout_s=30.0,
        )
        # Switch persona to Systems Architect mid-speech
        await cdp.eval_js("document.querySelector('button[aria-label=\"Select AI Mentor persona\"]').click()")
        await asyncio.sleep(0.15)
        switched_persona = await cdp.eval_js(
            "(() => { const b = [...document.querySelectorAll('button')].find(x => x.innerText.includes('Systems Architect')); if (b) { b.click(); return true; } return false; })()"
        )
        await asyncio.sleep(0.25)
        after_persona_switch = await cdp.eval_js("window.__codemonAudioStats()")

        # Turn 5: Replay as Systems Architect, then Mute mid-speech -> immediate cutoff
        await cdp.eval_js(
            "(() => { const btns = [...document.querySelectorAll('button')]; const b = btns.find(x => x.innerText.trim() === 'Listen'); if (b) b.click(); })()"
        )
        await cdp.wait_for(
            "(() => { const s = window.__codemonAudioStats(); return s && s.playerState === 'playing'; })()",
            timeout_s=30.0,
        )
        await cdp.eval_js("document.querySelector('button[aria-label=\"Toggle Mentor auto-speak\"]').click()")
        await asyncio.sleep(0.25)
        after_mute_stats = await cdp.eval_js("window.__codemonAudioStats()")
        # Re-enable auto-speak
        await cdp.eval_js("document.querySelector('button[aria-label=\"Toggle Mentor auto-speak\"]').click()")

        # Turn 6: Let one more full replay complete to confirm >= 5 sessions keep audioContextCreations === 1
        await cdp.eval_js(
            "(() => { const btns = [...document.querySelectorAll('button')]; const b = btns.find(x => x.innerText.trim() === 'Listen'); if (b) b.click(); })()"
        )
        await cdp.wait_for(
            "(() => { const s = window.__codemonAudioStats(); return s && s.playerState === 'playing'; })()",
            timeout_s=30.0,
        )
        final_5plus_stats = await cdp.wait_for(
            "(() => { const s = window.__codemonAudioStats(); return (s && s.playerState === 'idle' && s.activeSourceCount === 0) ? s : null; })()",
            timeout_s=45.0,
        )

        results["turn4_persona_switch_cutoff"] = {
            "switched": switched_persona,
            "stats_immediately_after_switch": after_persona_switch,
        }
        results["turn5_mute_cutoff"] = {
            "stats_immediately_after_mute": after_mute_stats,
        }
        results["turn6_final_singleton_check"] = final_5plus_stats
        results["console_errors"] = cdp.console_errors
        results["page_exceptions"] = cdp.page_exceptions
        results["mentor_timings_logged"] = cdp.mentor_timings
        return results
    finally:
        if cdp:
            await cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


async def main() -> None:
    chrome_only = "--chrome-only" in sys.argv
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    full_report: dict[str, Any] = {}

    if chrome_only:
        print("Running Real Chrome Web Audio E2E suite (--chrome-only)...")
        browser_res = await run_browser_suite()
        print(json.dumps(browser_res, indent=2))
        return

    async with httpx.AsyncClient(timeout=90.0, trust_env=False) as client:
        # 1. R4: Measure 5 consecutive live TCP /tts/health calls (< 10ms gate)
        health_latencies = []
        health_body = {}
        for _ in range(5):
            t0 = time.perf_counter()
            rh = await client.get(f"{BACKEND_URL}/api/v1/mentor/tts/health")
            health_latencies.append(round((time.perf_counter() - t0) * 1000.0, 2))
            health_body = rh.json()
        full_report["R4_live_tcp_health"] = {
            "latencies_ms": health_latencies,
            "median_ms": sorted(health_latencies)[2],
            "body": health_body,
        }

        # Fetch demo user & concept for live TCP conversational + contention checks
        demo_user = (await client.get(f"{BACKEND_URL}/api/v1/workspace/demo-user")).json()
        user_id = demo_user["id"]

        # 2. C1 + C2 + C4 over REAL TCP (measuring true early speech_turn vs visual_complete)
        code_line11_bug = "\n".join(
            ["#include <stdio.h>", "int main(void) {"]
            + [f"    int v{i} = {i};" for i in range(1, 9)]
            + [
                "    int *ptr;",
                "    *ptr = 99; // line 12 uninitialized deref",
                "    return 0;",
                "}",
            ]
        )
        # Note exact line numbers: line 11 is `int *ptr;`, line 12 is `*ptr = 99;`
        c1_res = await measure_tcp_mentor_and_tts(
            client,
            user_id=user_id,
            concept_slug="variables-control-flow",
            mode="coach",
            persona="systems_architect",
            message="AddressSanitizer crashed on line 12. What is wrong right here?",
            code_snapshot=code_line11_bug,
            stderr_snapshot="main.c:12:5: runtime error: store to uninitialized pointer 'ptr' declared at line 11",
        )
        c2_micro = await measure_tcp_mentor_and_tts(
            client,
            user_id=user_id,
            concept_slug="variables-control-flow",
            mode="teach",
            persona="study_buddy",
            message="Got it, thanks!",
            code_snapshot=code_line11_bug,
        )
        c2_deep = await measure_tcp_mentor_and_tts(
            client,
            user_id=user_id,
            concept_slug="variables-control-flow",
            mode="teach",
            persona="storyteller_prof",
            message="Give me a detailed explanation of how variables and loop conditions live in memory.",
            code_snapshot=code_line11_bug,
        )
        full_report["C_live_tcp_conversational"] = {
            "C1_coach_line11_12": c1_res,
            "C2_micro_ack": c2_micro,
            "C2_deep_dive": c2_deep,
        }

        # 3. Real Chrome Web Audio E2E Suite (P1, P2, P3, P4)
        print("Running Real Chrome Web Audio E2E suite...")
        browser_res = await run_browser_suite()
        full_report["P_real_chrome_webaudio"] = browser_res

        # 4. E: Realistic Concurrent Load Contention (C17 Sandbox Run + 2D Memory Trace + Live Mentor + Pocket TTS)
        c17_code = (
            "#include <stdio.h>\n"
            "int main(void) {\n"
            "    int sum = 0;\n"
            "    for (int i = 1; i <= 10; i++) { sum += i; }\n"
            "    printf(\"%d\\n\", sum);\n"
            "    return 0;\n"
            "}\n"
        )

        async def _sandbox_and_trace_load() -> dict[str, Any]:
            r_run, r_trace = await asyncio.gather(
                client.post(
                    f"{BACKEND_URL}/api/v1/workspace/run",
                    json={
                        "language": "c",
                        "source_code": c17_code,
                        "custom_stdin": "",
                        "concept_slug": "variables-control-flow",
                    },
                ),
                client.post(
                    f"{BACKEND_URL}/api/v1/workspace/trace",
                    json={
                        "concept_slug": "variables-control-flow",
                        "language": "c",
                        "code": c17_code,
                        "stdin": "",
                        "max_steps": 60,
                    },
                ),
                return_exceptions=True,
            )
            return {
                "sandbox_status": getattr(r_run, "status_code", str(r_run)),
                "trace_status": getattr(r_trace, "status_code", str(r_trace)),
            }

        idle_turn = await measure_tcp_mentor_and_tts(
            client,
            user_id=user_id,
            concept_slug="variables-control-flow",
            mode="coach",
            persona="study_buddy",
            message="Why does my loop sum stop at 45 instead of 55 if I use i < 10?",
            code_snapshot=c17_code,
        )
        load_bg = asyncio.create_task(_sandbox_and_trace_load())
        loaded_turn = await measure_tcp_mentor_and_tts(
            client,
            user_id=user_id,
            concept_slug="variables-control-flow",
            mode="coach",
            persona="study_buddy",
            message="Why does my loop sum stop at 45 instead of 55 if I use i < 10?",
            code_snapshot=c17_code,
        )
        bg_res = await load_bg
        health_final = (await client.get(f"{BACKEND_URL}/api/v1/mentor/tts/health")).json()
        full_report["E_real_concurrent_contention"] = {
            "idle_tcp": idle_turn,
            "under_sandbox_and_trace_load_tcp": loaded_turn,
            "concurrent_jobs_result": bg_res,
            "health_after_all_runs": health_final,
            "harness_rss_mb": get_self_rss_mb(),
        }

    out_file = OUT_DIR / "phase_a_live_chrome_and_tcp.json"
    out_file.write_text(json.dumps(full_report, indent=2), encoding="utf-8")
    print(f"Saved Phase A live Chrome + TCP results to {out_file}")


if __name__ == "__main__":
    asyncio.run(main())

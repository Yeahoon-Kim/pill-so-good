"""Assemble the demo video from the recorded shots (scripts/record_shots.py) and the script's timings.

    uv run python scripts/make_video.py                       # draft: script timings, narration burned in as subtitles
    uv run python scripts/make_video.py --audio narration.m4a # final: shot lengths from the narration's pauses, muxed
    uv run python scripts/make_video.py --voice               # final from submission/video/voice/1..14.m4a (one per shot)
        [--bgm submission/video/bgm.wav]   music under the narration, ducked while someone speaks (make_bgm.py)
        [--cuts 26.1,37.0,...]   12 boundaries (seconds) by hand instead of pause detection
        [--subs]                 burn subtitles into the final too
        [--out path.mp4]

Shot timings and narration are read from submission/영상-대본.md (table "샷 목록", list "내레이션 전문"), so an edited
script changes the draft. The table "화면 이름표" adds small corner badges (bottom right, above the subtitles; `code` in a
monospace font), timed as fractions of their shot, in the draft and the final alike. The shot-number tag (bottom left)
is in the draft only. Each shot is fitted to its slot: long agent waits are cut down first (spans logged by
record_shots.py; the first 1.6 s and last 0.8 s of the progress bubble stay), then the clip is sped up (at most
MAX_SPEED x), then, only if still too long, its beginning is trimmed; a short clip holds its last frame. The end of a
clip (the result) is never cut. Needs ffmpeg/ffprobe on PATH.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "submission" / "영상-대본.md"
VID = ROOT / "submission" / "video"
SHOTS, CARDS, FRAMES, WORK = VID / "shots", VID / "cards", VID / "frames", VID / "_work"
W, H, FPS = 1920, 1080, 30
MAX_SPEED = 2.0
KEEP_HEAD, KEEP_TAIL = 1.6, 0.8          # seconds of an agent wait that stay on screen
LIMIT = 180.0
DEROOM = "highpass=f=80,equalizer=f=300:t=q:w=1.2:g=-3,afftdn=nr=8:nf=-45,agate=threshold=0.025:ratio=2:attack=3:range=0.25:release=120"  # softens the room echo (user chose "약하게")
MAX_TEMPO = 1.12                          # narration may be sped up this much, not more
ORDER = [*range(1, 12), 14, 12, 13]       # playing order

# what each shot shows: recorded clips (webm) or cards (png), with relative weights for cards
PARTS = {
    # animated scenes: scripts/render_scenes.py shots (a file <name>_user.mp4 next to one replaces it, e.g. 01_intro_user)
    1: ["01_intro"],
    2: ["02_title"],
    3: ["03_arch"],
    4: ["04_start_check.webm"],
    5: ["05_prescription.webm"],
    6: ["06_taken_skip.webm"],
    7: ["07_add_supplement.webm"],
    8: ["08a_warfarin.webm", "08b_warfarin_again.webm"],
    9: ["09_photo_hongsam.webm"],
    10: ["10_undo.webm"],
    11: ["11a_iron_info.webm", "11b_refill.webm"],
    # 12b/12c: the user's LangSmith recordings (trace, evaluation experiment), else their placeholder cards
    12: ["12a_numbers!", "12b_langsmith", "12c_langsmith_eval"],     # "!" = keep its own length, others fill the rest
    13: ["13_end"],
    14: ["14a_same_ingredient.webm", "14b_contraindicated.webm"],      # played between shots 11 and 12
}
OPTIONAL = {"12b_langsmith": ("12b_langsmith_placeholder.png", 7), "12c_langsmith_eval": ("12c_langsmith_eval.png", 4)}
CODE_FONT, TEXT_FONT = "Consolas", "Malgun Gothic"


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    if r.returncode != 0:
        sys.exit(f"ffmpeg failed: {' '.join(cmd[:6])} …\n{r.stderr[-1500:]}")
    return r


def duration(path: Path) -> float:
    """Decoded length (Playwright webm often has no duration in its header)."""
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    try:
        d = float(r.stdout.strip())
        if d > 0:
            return d
    except ValueError:
        pass
    r = subprocess.run(["ffmpeg", "-i", str(path), "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    t = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr)
    h, m, s = t[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


# --- the script ---------------------------------------------------------------------------------------------------

def read_badges(text: str) -> list[tuple[int, float, float, str]]:
    """Rows of the table "화면 이름표": (shot, start fraction, end fraction, label)."""
    if "## 화면 이름표" not in text:
        return []
    sec = text.split("## 화면 이름표", 1)[1].split("\n## ", 1)[0]
    out = []
    for m in re.finditer(r"^\|\s*(\d+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([^|]+?)\s*\|", sec, re.M):
        n, a, b, label = int(m.group(1)), float(m.group(2)), float(m.group(3)), m.group(4)
        if not (1 <= n <= 14 and 0 <= a < b <= 1):
            sys.exit(f"화면 이름표: bad row for shot {n} ({a}–{b})")
        out.append((n, a, b, label))
    return out


def read_script() -> tuple[dict[int, tuple[float, float]], dict[int, str]]:
    text = SCRIPT.read_text(encoding="utf-8")
    slots = {}
    for m in re.finditer(r"^\|\s*(\d+)\s*\|\s*(\d+):(\d+)\s*[–-]\s*(\d+):(\d+)\s*\|", text, re.M):
        n, a1, a2, b1, b2 = map(int, m.groups())
        slots[n] = (a1 * 60 + a2, b1 * 60 + b2)
    narr = {}
    sec = text.split("## 내레이션 전문", 1)[1].split("\n## ", 1)[0]
    for m in re.finditer(r"^(\d+)\.\s+(.+)$", sec, re.M):
        narr[int(m.group(1))] = m.group(2).strip()
    if sorted(slots) != list(range(1, 15)) or sorted(narr) != list(range(1, 15)):
        sys.exit(f"could not read 14 shots from {SCRIPT.name}: slots {sorted(slots)}, narration {sorted(narr)}")
    return slots, narr


def cues(text: str) -> list[str]:
    """Subtitle lines: sentences, long ones split at commas (≤ ~34 chars a line)."""
    out = []
    for sent in re.findall(r"[^.?!]+[.?!']*\s*", text):
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) <= 34:
            out.append(sent)
            continue
        cur = ""
        for piece in re.split(r"(?<=,)\s+", sent):
            if cur and len(cur) + len(piece) > 34:
                out.append(cur)
                cur = piece
            else:
                cur = f"{cur} {piece}".strip()
        if cur:
            out.append(cur)
    return out


# --- fitting ------------------------------------------------------------------------------------------------------

def keep_spans(meta: dict, length: float) -> list[tuple[float, float]]:
    """The parts of a raw clip that stay: from 'ready' to the end, agent waits cut to head + tail."""
    start = max(0.0, float(meta.get("ready", 0)) - 0.1)
    spans, t = [], start
    for s, e in sorted(meta.get("waits", [])):
        if e - s <= KEEP_HEAD + KEEP_TAIL + 0.3 or s < t:
            continue
        spans.append((t, s + KEEP_HEAD))
        t = e - KEEP_TAIL
    spans.append((t, length))
    return [(a, b) for a, b in spans if b - a > 0.05]


def clip_source(name: str) -> tuple[Path, dict] | None:
    stem = Path(name).stem
    for ext in (".webm", ".mp4", ".mov"):
        p = SHOTS / f"{stem}_user{ext}"
        if p.exists():
            return p, {}
    for ext in (".webm", ".mp4", ".mov"):
        p = SHOTS / (Path(name).stem + ext)
        if p.exists():
            mp = SHOTS / (Path(name).stem + ".json")
            meta = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
            return p, meta
    return None


def plan_shot(n: int) -> list[dict]:
    """Parts of shot n with their usable length (clips: after cutting waits)."""
    parts = []
    for part in PARTS[n]:
        if isinstance(part, tuple):
            parts.append({"kind": "card", "src": CARDS / part[0], "weight": part[1]})
            continue
        fixed = part.endswith("!")
        part = part.rstrip("!")
        got = clip_source(part)
        if got is None and part in OPTIONAL:
            card, weight = OPTIONAL[part]
            parts.append({"kind": "card", "src": CARDS / card, "weight": weight, "note": "placeholder"})
            continue
        if got is None:
            sys.exit(f"missing shot clip {part} (run scripts/record_shots.py, or render_scenes.py shots)")
        src, meta = got
        raw = duration(src)
        spans = keep_spans(meta, raw)
        parts.append({"kind": "clip", "src": src, "spans": spans, "raw": raw, "fixed": fixed,
                      "len": sum(b - a for a, b in spans)})
    for p in parts:
        if p["kind"] == "card" and not p["src"].exists():
            sys.exit(f"missing card {p['src'].name} (run scripts/record_shots.py --only cards)")
    return parts


def split_slot(parts: list[dict], total: float) -> None:
    """Give each part a target length: clips get their natural length (scaled down together if needed), cards share
    what is left by weight."""
    for p in parts:
        if p.get("fixed"):
            p["target"] = min(p["len"], total - 1.0 * (len(parts) - 1))
    total -= sum(p["target"] for p in parts if p.get("fixed"))
    clips = [p for p in parts if p["kind"] == "clip" and not p.get("fixed")]
    cards = [p for p in parts if p["kind"] == "card"]
    natural = sum(p["len"] for p in clips)
    card_min = 2.5 * len(cards)
    room = total - card_min if cards else total
    if clips:
        k = min(1.0, room / natural) if natural > 0 else 1.0
        if not cards:
            k = room / natural                       # clips alone fill the slot (speed up or hold the last frame)
        for p in clips:
            p["target"] = p["len"] * k
    left = total - sum(p.get("target", 0) for p in clips)
    wsum = sum(p["weight"] for p in cards) or 1
    for p in cards:
        p["target"] = left * p["weight"] / wsum


def render_part(p: dict, out: Path) -> str:
    """One part → mp4 of exactly p['target'] seconds. Returns what was done (for the printout)."""
    tgt = p["target"]
    enc = ["-an", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]
    if p["kind"] == "card":
        run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(p["src"]), "-t", f"{tgt:.3f}",
             "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0xf4f3ee,"
                    f"setsar=1,format=yuv420p", *enc, str(out)])
        return f"card {p['src'].name} {tgt:.1f}s" + (" (자리 표시)" if p.get("note") else "")
    spans, length = list(p["spans"]), p["len"]
    speed, note = 1.0, []
    if length > tgt + 0.05:
        speed = min(MAX_SPEED, length / tgt)
        if length / speed > tgt + 0.05:          # still too long: drop the beginning (never the end)
            drop = length - tgt * speed
            note.append(f"앞 {drop:.1f}s 자름")
            while drop > 0 and spans:
                a, b = spans[0]
                if b - a <= drop:
                    drop -= b - a
                    spans.pop(0)
                else:
                    spans[0] = (a + drop, b)
                    drop = 0
            length = sum(b - a for a, b in spans)
    sel = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in spans)
    vf = (f"fps={FPS},select='{sel}',setpts=N/{FPS}/TB,setpts=PTS/{speed:.4f},fps={FPS},"
          f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
          f"tpad=stop_mode=clone:stop_duration={max(0.0, tgt - length / speed) + 1:.3f}")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(p["src"]), "-vf", vf, "-t", f"{tgt:.3f}", *enc, str(out)])
    if speed > 1.01:
        note.append(f"{speed:.2f}배속")
    hold = tgt - length / speed
    if hold > 0.05:
        note.append(f"마지막 화면 {hold:.1f}s 유지")
    cut = p["raw"] - p["len"]
    return f"clip {p['src'].name} 원본 {p['raw']:.1f}s → 대기 줄여 {p['len']:.1f}s → {tgt:.1f}s" + \
        (f" (대기 {cut:.1f}s 뺌)" if cut > 0.3 else "") + (" · " + ", ".join(note) if note else "")


# --- narration pauses ---------------------------------------------------------------------------------------------

def audio_segments(audio: Path, script_slots: dict[int, tuple[float, float]], cuts: str | None) -> list[float]:
    total = duration(audio)
    if cuts:
        bounds = [float(x) for x in cuts.split(",") if x.strip()]
        if len(bounds) != 12:
            sys.exit("--cuts needs 12 boundaries")
        print(f"경계: --cuts로 받은 12개 사용")
    else:
        r = subprocess.run(["ffmpeg", "-i", str(audio), "-af", "silencedetect=noise=-35dB:d=0.35", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
        ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
        sil = [(s, e) for s, e in zip(starts, ends) if s > 0.3 and e < total - 0.3]     # inside the speech only
        print(f"silencedetect: 말 사이 쉼 {len(sil)}개 (-35 dB, 0.35 s 이상)")
        if len(sil) >= 12:
            longest = sorted(sorted(sil, key=lambda x: x[1] - x[0], reverse=True)[:12])
            bounds = [(s + e) / 2 for s, e in longest]
            print("경계: 가장 긴 쉼 12개의 가운데" + ("" if len(sil) == 12 else f" (쉼 {len(sil)}개 중)"))
        else:
            k = total / script_slots[13][1]
            bounds = [script_slots[n][1] * k for n in range(1, 13)]
            print(f"경계: 쉼이 12개보다 적어 대본 시간 비율로 나눔 (x{k:.3f})")
    edges = [0.0] + bounds + [total]
    segs = [edges[i + 1] - edges[i] for i in range(13)]
    if min(segs) <= 0.3:
        sys.exit(f"segment too short: {segs}")
    return segs


# --- subtitles ----------------------------------------------------------------------------------------------------

def ass_time(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def badge_text(label: str) -> str:
    """`code` → monospace (code names are ASCII, so the monospace font needs no Hangul fallback)."""
    return re.sub(r"`([^`]+)`", lambda m: f"{{\\fn{CODE_FONT}}}{m.group(1)}{{\\fn{TEXT_FONT}}}", label)


def write_ass(path: Path, timeline: list[tuple[int, float, float]], narr: dict[int, str], label: bool,
              badges: list[tuple[int, float, float, str]] = ()) -> None:
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Malgun Gothic,50,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,1,0,0,0,100,100,0,0,3,14,0,2,120,120,46,1
Style: Tag,Malgun Gothic,24,&H00FFFFFF,&H00FFFFFF,&H60000000,&H90000000,1,0,0,0,100,100,0,0,3,6,0,1,14,14,8,1
Style: Badge,Malgun Gothic,34,&H00FFFFFF,&H00FFFFFF,&H00636E2C,&H00000000,1,0,0,0,100,100,0,0,3,12,0,3,40,40,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for n, a, b in timeline:
        cs = cues(narr[n]) if n in narr else []
        total_chars = sum(len(c) for c in cs) or 1
        t = a
        for c in cs:
            d = (b - a) * len(c) / total_chars
            lines.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t + d - 0.05)},Sub,,0,0,0,,{c}")
            t += d
        if label:
            lines.append(f"Dialogue: 1,{ass_time(a)},{ass_time(b - 0.02)},Tag,,0,0,0,,샷 {n} · {mmss(a)}–{mmss(b)}")
    span = {n: (a, b) for n, a, b in timeline}
    for n, f0, f1, text in badges:
        if n not in span:          # shot 14 is left out until its narration exists
            continue
        a, b = span[n]
        lines.append(f"Dialogue: 2,{ass_time(a + (b - a) * f0)},{ass_time(a + (b - a) * f1 - 0.05)},Badge,,0,0,0,,"
                     f"{badge_text(text)}")
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8-sig")


# --- main ---------------------------------------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audio", type=Path, help="narration audio: final.mp4 with shot lengths from its pauses")
    ap.add_argument("--voice", action="store_true", help="narration = submission/video/voice/<shot>.m4a, trimmed")
    ap.add_argument("--bgm", type=Path, help="background music, mixed low and ducked under the narration")
    ap.add_argument("--bgm-db", type=float, default=-21.0, help="music level before ducking (dB)")
    ap.add_argument("--cuts", help="12 comma-separated boundaries in seconds (instead of pause detection)")
    ap.add_argument("--fit", type=float, default=177.0, help="longest allowed narration in seconds (--voice)")
    ap.add_argument("--subs", action="store_true", help="burn subtitles into the final too")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--no-frames", action="store_true", help="skip the one-frame-per-shot review images")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not on PATH")

    slots, narr = read_script()
    badges = read_badges(SCRIPT.read_text(encoding="utf-8"))
    if args.voice:
        sys.path.insert(0, str(ROOT / "scripts"))
        import voice
        have = sorted(voice.files())
        if have != list(range(1, 15)):
            sys.exit(f"녹음 파일 1~14번이 모두 있어야 합니다. 없는 번호: {sorted(set(range(1, 15)) - set(have))}")
        order = ORDER
        spoken = sum(voice.timing(n)["len"] for n in order)
        tempo = max(1.0, spoken / args.fit)      # a little faster when the narration runs past the limit
        if tempo > MAX_TEMPO:
            sys.exit(f"녹음이 {spoken:.0f}초입니다. {args.fit:.0f}초에 맞추려면 {tempo:.2f}배속이라 어색합니다: 조금 빨리 다시 읽어 주세요")
        if tempo > 1.0:
            print(f"녹음 {spoken:.1f}초 → {tempo:.3f}배속으로 {args.fit:.0f}초에 맞춤")
        lengths = {n: voice.timing(n)["len"] / tempo for n in order}
        args.audio = VID / "_voice.wav"          # built after the shots, to their measured lengths
        out = args.out or VID / "final.mp4"
    elif args.audio:
        order = list(range(1, 14))
        lengths = dict(zip(order, audio_segments(args.audio, slots, args.cuts)))
        out = args.out or VID / "final.mp4"
    else:
        order = ORDER
        lengths = {n: slots[n][1] - slots[n][0] for n in order}
        out = args.out or VID / "draft.mp4"

    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    seg_files, timeline, t = [], [], 0.0
    print(f"{'샷':>3} {'대본':>12} {'이번':>6}  만든 방법")
    for n in order:
        parts = plan_shot(n)
        split_slot(parts, lengths[n])
        notes = []
        for i, p in enumerate(parts):
            f = WORK / f"s{n:02d}_{i}.mp4"
            notes.append(render_part(p, f))
            seg_files.append(f)
        a, b = slots.get(n, (0.0, 0.0))
        print(f"{n:>3} {mmss(a):>5}–{mmss(b):<6} {lengths[n]:5.1f}s  " + " | ".join(notes))
        timeline.append((n, t, t + lengths[n]))
        t += lengths[n]

    if args.voice:      # each narration file, cut sample-exactly and padded to its shot's real (frame-rounded) length
        SR = 48000
        real = {}
        for f in seg_files:
            real[int(f.name[1:3])] = real.get(int(f.name[1:3]), 0.0) + duration(f)
        ins, fc = [], ""
        for i, n in enumerate(order):
            t = voice.timing(n)
            ins += ["-i", str(t["path"])]
            pad = max(0.0, -t["start"]) / tempo
            total = round(real[n] * SR)
            fc += (f"[{i}:a]aresample={SR},aformat=sample_fmts=fltp:channel_layouts=mono,{DEROOM},"
                   f"atrim=start={max(0.0, t['start']):.4f}:end={t['end']:.4f},asetpts=N/SR/TB,atempo={tempo:.5f},"
                   f"adelay={pad * 1000:.0f}:all=1,apad=whole_len={total},atrim=end_sample={total}[a{n}];")
        fc += "".join(f"[a{n}]" for n in order) + f"concat=n={len(order)}:v=0:a=1[out]"
        run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", fc, "-map", "[out]", str(args.audio)])
        drift = [round(sum(real[k] for k in order[:i + 1]) - sum(lengths[k] for k in order[:i + 1]), 3)
                 for i in range(len(order))]
        print(f"음성 {len(order)}개를 장면 실제 길이에 맞춰 이어 붙임: {sum(real.values()):.2f}s (장면 경계 오차 {drift})")

    (WORK / "list.txt").write_text("".join(f"file '{f.name}'\n" for f in seg_files), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "joined.mp4"],
        cwd=WORK)
    subs = not args.audio or args.subs
    burn = subs or bool(badges)
    if burn:      # badges show in the final too; narration subtitles only in the draft or with --subs
        write_ass(WORK / "subs.ass", timeline, narr if subs else {}, label=not args.audio, badges=badges)
    vf = ["-vf", "ass=subs.ass"] if burn else []
    enc = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p"] if burn else ["-c:v", "copy"]
    if args.audio:
        if args.bgm:    # mix the sound on its own first (wav), then mux: one simple step each, nothing dropped
            amix = (f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[v][sc];"
                    f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={args.bgm_db}dB[m0];"
                    f"[m0][sc]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=600[m];"
                    f"[v][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,"
                    f"aresample=48000[a]")
            run(["ffmpeg", "-y", "-v", "error", "-i", str(args.audio.resolve()), "-i", str(args.bgm.resolve()),
                 "-filter_complex", amix, "-map", "[a]", "mix.wav"], cwd=WORK)
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", "joined.mp4", "-i", "mix.wav", *vf, *enc,
                   "-c:a", "aac", "-b:a", "192k", "-map", "0:v", "-map", "1:a", "-movflags", "+faststart", "out.mp4"]
        else:
            cmd = ["ffmpeg", "-y", "-v", "error", "-i", "joined.mp4", "-i", str(args.audio.resolve()), *vf, *enc,
                   "-c:a", "aac", "-b:a", "192k", "-map", "0:v", "-map", "1:a", "-shortest", "-movflags", "+faststart",
                   "out.mp4"]
    else:
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", "joined.mp4", *vf, *enc, "-movflags", "+faststart", "out.mp4"]
    run(cmd, cwd=WORK)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(WORK / "out.mp4"), out)
    if args.voice:
        args.audio.unlink(missing_ok=True)

    total = duration(out)
    if args.audio:      # the sound must really last as long as the picture (a gap in the packets plays as a skip)
        run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-vn", "-ac", "1", "-ar", "16000", "check.wav"], cwd=WORK)
        heard = duration(WORK / "check.wav")
        if abs(heard - total) > 0.1:
            sys.exit(f"소리가 {total - heard:.1f}s 빠짐: 영상 {total:.2f}s, 실제로 들리는 소리 {heard:.2f}s")
        print(f"소리 길이 확인: {heard:.2f}s (영상 {total:.2f}s)")
    print(f"\n{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}: {mmss(total)} ({total:.2f}s)")
    if total > LIMIT:
        print(f"경고: 3:00({LIMIT:.0f}s)보다 {total - LIMIT:.1f}s 깁니다")
    if not args.no_frames:
        FRAMES.mkdir(parents=True, exist_ok=True)
        for n, a, b in timeline:           # late in the shot: the result is on screen
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a + (b - a) * 0.8:.2f}", "-i", str(out), "-frames:v", "1",
                 str(FRAMES / f"{n:02d}.png")])
        print(f"frames: {FRAMES.relative_to(ROOT)}/01.png … 13.png")
    shutil.rmtree(WORK, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

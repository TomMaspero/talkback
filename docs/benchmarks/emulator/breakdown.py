"""Per-key latency breakdown for issue #13.

Usage:
  python breakdown.py <out_dir> <label> [<label> ...]          stage table per label
  python breakdown.py --keys <out_dir> <label>                  one line per key
  python breakdown.py --perf <out_dir> <label>                  TalkBack Performance stats

Inputs per run N, as written by bench.sh:
  rN_gestures.txt   "key <i> <F|B> <t_after> [<t_before>]" (device wall clock, s)
  rN_audio_*.txt    dumpsys audio (TTS AudioTrack start, same parser as analyze.py)
  rN_logcat.txt     optional: TBLAT lines from an instrumented build (logcat -v epoch)
  rN_perf.txt       optional: dumpsys of TalkBack's Performance stats

TBLAT lines are "<epoch s> <pid> <tid> I TBLAT : <uptime ms> <tag> k=v ...". The uptime in the
message maps event times (uptime) to the wall clock: wall(et) = epoch - (uptime - et) / 1000.
"""
import re
import statistics
import sys
from pathlib import Path

TZ_OFFSET_S = -3 * 3600  # emulator time zone, as in analyze.py
YEAR = 2026
EV = re.compile(r"^(\d\d-\d\d \d\d:\d\d:\d\d:\d{3}) (?:new player|player|releasing player) piid:(\d+)[ ,](.*)$")


def _ts(s):
    from datetime import datetime, timedelta, timezone
    d = datetime.strptime(f"{YEAR}-{s}", "%Y-%m-%d %H:%M:%S:%f")
    return d.replace(tzinfo=timezone(timedelta(seconds=TZ_OFFSET_S))).timestamp()


def players(files):
    """piid -> dict(kind, starts[], stops[]) from dumpsys audio dumps (overlapping dumps merged)."""
    p = {}
    for f in files:
        for ln in Path(f).read_text(errors="replace").splitlines():
            m = EV.match(ln.strip())
            if not m:
                continue
            t, piid, rest = _ts(m.group(1)), m.group(2), m.group(3)
            e = p.setdefault(piid, dict(kind=None, starts=set(), stops=set()))
            if "package:com.google.android.tts" in rest:
                e["kind"] = "tts"
            elif "type:android.media.SoundPool" in rest:
                e["kind"] = "soundpool"
            elif "event:started" in rest:
                e["starts"].add(t)
            elif "event:stopped" in rest or "event:paused" in rest:
                e["stops"].add(t)
    return p


def tts_starts(files):
    return sorted(s for e in players(files).values() if e["kind"] == "tts" for s in e["starts"])


def tts_utterances(files):
    """(start, duration s) per TTS AudioTrack start, duration up to its next stop."""
    out = []
    for e in players(files).values():
        if e["kind"] != "tts":
            continue
        for s in e["starts"]:
            ends = [x for x in e["stops"] if x > s]
            out.append((s, (min(ends) - s) if ends else None))
    return sorted(out)


def earcon_starts(files):
    # SoundPool players created before the dump have no "new player" line: count unknown ones too
    # (nothing else plays sound during the session).
    return sorted(s for e in players(files).values() if e["kind"] in ("soundpool", None) for s in e["starts"])


LINE = re.compile(r"^\s*(\d+\.\d+)\s+\d+\s+\d+\s+\w\s+TBLAT\s*:\s*(\d+)\s+(\w+)\s*(.*)$")
KV = re.compile(r"(\w+)=(\S*)")
TAB = "61"
TYPE_VIEW_FOCUSED = "0x8"
TYPE_A11Y_FOCUSED = "0x8000"


def read_tblat(path):
    out = []
    if not path.exists():
        return out
    for ln in path.read_text(errors="replace").splitlines():
        m = LINE.match(ln)
        if not m:
            continue
        wall, up, tag, rest = float(m.group(1)), int(m.group(2)), m.group(3), m.group(4)
        text = None
        if " text=" in rest:
            rest, text = rest.split(" text=", 1)
        kv = dict(KV.findall(rest))
        if text is not None:
            kv["text"] = text
        out.append(dict(wall=wall, up=up, tag=tag, kv=kv))
    return out


def et_wall(rec, key="et"):
    return rec["wall"] - (rec["up"] - int(rec["kv"][key])) / 1000.0


def first(lines, start, end, pred):
    for r in lines:
        if start <= r["wall"] < end and pred(r):
            return r
    return None


def keys_of(d, r):
    keys = []
    for ln in (d / f"r{r}_gestures.txt").read_text().splitlines():
        p = ln.split()
        keys.append(dict(i=int(p[1]), dir=p[2], after=float(p[3]),
                         before=float(p[4]) if len(p) > 4 else None))
    return keys


def per_key(d, r):
    """Yields one dict of timestamps (s, device wall clock) per key."""
    starts = tts_starts(sorted(d.glob(f"r{r}_audio_*.txt")))
    utts = tts_utterances(sorted(d.glob(f"r{r}_audio_*.txt")))
    earcons = earcon_starts(sorted(d.glob(f"r{r}_audio_*.txt")))
    lines = read_tblat(d / f"r{r}_logcat.txt")
    keys = keys_of(d, r)
    for n, k in enumerate(keys):
        lo = k["before"] if k["before"] else k["after"] - 1.0
        hi = keys[n + 1]["before"] if n + 1 < len(keys) and keys[n + 1]["before"] else k["after"] + 2.4
        row = dict(run=r, i=k["i"], dir=k["dir"], before=k["before"], after=k["after"])
        hit = [s for s in starts if k["after"] - 0.3 < s < k["after"] + 2.4]
        row["audio"] = hit[0] if hit else None
        row["tts_players"] = len(hit)
        u = [x for x in utts if row["audio"] is not None and x[0] == row["audio"]]
        row["audio_dur"] = u[0][1] if u else None
        e = [x for x in earcons if k["after"] - 0.3 < x < k["after"] + 2.4]
        row["earcon"] = e[0] if e else None
        row["audio_end"] = row["audio"] + row["audio_dur"] if row["audio_dur"] else None
        kin = first(lines, lo, hi, lambda x: x["tag"] == "key_in" and x["kv"].get("code") == TAB
                    and x["kv"].get("act") == "0")
        if kin:
            row["inject"] = et_wall(kin)
            row["key_in"] = kin["wall"]
            kout = first(lines, kin["wall"], hi, lambda x: x["tag"] == "key_out")
            row["key_out"] = kout["wall"] if kout else None
            t = kin["wall"]
        else:
            t = lo
        vf = first(lines, t, hi, lambda x: x["tag"] == "ev_in" and x["kv"].get("type") == TYPE_VIEW_FOCUSED)
        if vf:
            row["vf_emit"] = et_wall(vf)
            row["vf_in"] = vf["wall"]
            t = vf["wall"]
        req = first(lines, t, hi, lambda x: x["tag"] == "a11yfocus_req")
        if req:
            row["focus_req"] = req["wall"]
            done = first(lines, req["wall"], hi, lambda x: x["tag"] == "a11yfocus_done")
            row["focus_done"] = done["wall"] if done else None
        af = first(lines, t, hi, lambda x: x["tag"] == "ev_in" and x["kv"].get("type") == TYPE_A11Y_FOCUSED)
        if af:
            row["af_emit"] = et_wall(af)
            row["af_in"] = af["wall"]
        sps = [x for x in lines if t <= x["wall"] < hi and x["tag"] == "speak_in"]
        row["n_speak"] = len(sps)
        if sps and row["audio"] is not None:
            before_audio = [x for x in sps if x["wall"] <= row["audio"]]
            if before_audio:
                row["last_speak_in"] = before_audio[-1]["wall"]
                row["last_text"] = before_audio[-1]["kv"].get("text", "")
        sp = first(lines, t, hi, lambda x: x["tag"] == "speak_in")
        if sp:
            uid = sp["kv"].get("id")
            row["speak_in"] = sp["wall"]
            row["text"] = sp["kv"].get("text", "")
            row["flush"] = sp["kv"].get("flush")
            so = first(lines, sp["wall"], hi, lambda x: x["tag"] == "speak_out" and x["kv"].get("id") == uid)
            row["speak_out"] = so["wall"] if so else None
            ts = first(lines, sp["wall"], hi + 1, lambda x: x["tag"] == "tts_start" and x["kv"].get("id") == uid)
            row["tts_start"] = ts["wall"] if ts else None
            ta = first(lines, sp["wall"], hi + 1, lambda x: x["tag"] == "tts_audio" and x["kv"].get("id") == uid)
            row["tts_audio"] = ta["wall"] if ta else None
        yield row


def ms(row, a, b):
    if row.get(a) is None or row.get(b) is None:
        return None
    return (row[b] - row[a]) * 1000.0


STAGES = [
    ("nav timestamp: `input` start to return (t_before to t_after)", "before", "after"),
    ("`input` start to key injected (key event time)", "before", "inject"),
    ("key injected to `input` return (#11 key timestamp)", "inject", "after"),
    ("key injected to TalkBack onKeyEvent", "inject", "key_in"),
    ("TalkBack onKeyEvent (key filter)", "key_in", "key_out"),
    ("key injected to app emits TYPE_VIEW_FOCUSED", "inject", "vf_emit"),
    ("TYPE_VIEW_FOCUSED emitted to received by TalkBack", "vf_emit", "vf_in"),
    ("TYPE_VIEW_FOCUSED received to focus action sent", "vf_in", "focus_req"),
    ("ACTION_ACCESSIBILITY_FOCUS round trip", "focus_req", "focus_done"),
    ("TYPE_VIEW_ACCESSIBILITY_FOCUSED emitted to received", "af_emit", "af_in"),
    ("TYPE_VIEW_FOCUSED received to speech queued", "vf_in", "speak_in"),
    ("speech queued to tts.speak() returned", "speak_in", "speak_out"),
    ("first speech queued to last speech queued (re-speak, flush)", "speak_in", "last_speak_in"),
    ("last speech queued to TTS AudioTrack started", "last_speak_in", "audio"),
    ("`input` return to TYPE_VIEW_FOCUSED received", "after", "vf_in"),
    ("`input` return to first speech queued", "after", "speak_in"),
    ("`input` return to last speech queued", "after", "last_speak_in"),
    ("speech queued to TTS onStart callback", "speak_in", "tts_start"),
    ("speech queued to TTS AudioTrack started (dumpsys audio)", "speak_in", "audio"),
    ("A. `input` return to TYPE_VIEW_FOCUSED received (before TalkBack)", "after", "vf_in"),
    ("B. inside TalkBack until speech queued", "vf_in", "speak_in"),
    ("C. speech queued to TTS audio start", "speak_in", "audio"),
    ("A+B+C: `input` return to TTS audio start", "after", "audio"),
    ("#11 metric: `input` return to TTS audio start", "after", "audio"),
    ("`input` return to earcon start (first sound)", "after", "earcon"),
    ("TTS utterance duration, start to stop", "audio", "audio_end"),
]


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    if len(xs) < 10:
        return None if q != 50 else statistics.median(xs)
    return statistics.median(xs) if q == 50 else statistics.quantiles(xs, n=10)[8]


def f(x):
    return "n/a" if x is None else f"{x:.0f}"


def runs_of(d):
    return sorted(int(p.name[1:-13]) for p in d.glob("r*_gestures.txt"))


def table(out, labels):
    rows = {lb: [row for r in runs_of(out / lb) for row in per_key(out / lb, r)] for lb in labels}
    print("| Stage (ms, median / p90 over all keys) | " + " | ".join(labels) + " |")
    print("|---|" + "---|" * len(labels))
    for name, a, b in STAGES:
        cells = []
        for lb in labels:
            xs = [v for v in (ms(row, a, b) for row in rows[lb]) if v is not None]
            cells.append(f"{f(pct(xs, 50))} / {f(pct(xs, 90))} (n={len(xs)})" if xs else "n/a")
        if any(c != "n/a" for c in cells):
            print(f"| {name} | " + " | ".join(cells) + " |")
    print()
    for lb in labels:
        ns = [row.get("n_speak") for row in rows[lb] if row.get("n_speak") is not None and row.get("audio")]
        if ns and any(ns):
            from collections import Counter
            print(f"{lb}: speech requests per spoken key: {dict(sorted(Counter(ns).items()))}")
        tp = [row.get("tts_players") for row in rows[lb] if row.get("audio")]
        from collections import Counter
        print(f"{lb}: TTS AudioTrack starts per spoken key: {dict(sorted(Counter(tp).items()))}")
    print()
    print("| Per run: `input` return to TTS audio start, median (ms) | " + " | ".join(labels) + " |")
    print("|---|" + "---|" * len(labels))
    for r in (1, 2, 3):
        cells = []
        for lb in labels:
            xs = [v for v in (ms(row, "after", "audio") for row in rows[lb] if row["run"] == r) if v is not None]
            cells.append(f(statistics.median(xs)) if xs else "n/a")
        print(f"| run {r} | " + " | ".join(cells) + " |")


def keys(out, label):
    d = out / label
    cols = ["inject", "key_in", "vf_emit", "vf_in", "focus_req", "focus_done", "af_in", "speak_in", "tts_start", "audio"]
    print("run key dir | " + " ".join(cols) + " | audio_dur_ms | text   (ms from `input` return; inject etc. may be negative)")
    for r in runs_of(d):
        for row in per_key(d, r):
            vals = [f(ms(row, "after", c)) for c in cols]
            print(f"{r} {row['i']:2d} {row['dir']} | " + " ".join(vals)
                  + f" | {f(row['audio_dur'] * 1000 if row.get('audio_dur') else None)} | {row.get('text', '')}")


PERF = re.compile(r"^\s*(TYPE_\w+|KeyEvent-\w+)-(STAGE_\w+)\s*$")
STAT = re.compile(r"missing=(\d+), count=(\d+), mean=(\d+)ms.*median=(-?\d+)ms, 90th percentile=(-?\d+)ms")


def perf(out, label):
    d = out / label
    stats = {}
    for p in sorted(d.glob("r*_perf.txt")):
        r = p.name.split("_")[0]
        cur = None
        for ln in p.read_text(errors="replace").splitlines():
            m = PERF.match(ln)
            if m:
                cur = (m.group(1), m.group(2))
                continue
            m = STAT.search(ln)
            if m and cur:
                stats.setdefault(cur, {})[r] = (int(m.group(2)), int(m.group(4)), int(m.group(5)))
                cur = None
    runs = sorted({r for v in stats.values() for r in v})
    print("| Label - stage | " + " | ".join(f"{r}: count, median / p90 (ms)" for r in runs) + " |")
    print("|---|" + "---|" * len(runs))
    for k in sorted(stats):
        if k[0] not in ("TYPE_VIEW_FOCUSED", "TYPE_VIEW_ACCESSIBILITY_FOCUSED") and not k[0].startswith("KeyEvent"):
            continue
        cells = [f"{stats[k][r][0]}, {stats[k][r][1]} / {stats[k][r][2]}" if r in stats[k] else "n/a" for r in runs]
        print(f"| {k[0]} - {k[1]} | " + " | ".join(cells) + " |")


def main():
    a = sys.argv[1:]
    if a[0] == "--keys":
        keys(Path(a[1]), a[2])
    elif a[0] == "--perf":
        perf(Path(a[1]), a[2])
    else:
        table(Path(a[0]), a[1:])


main()

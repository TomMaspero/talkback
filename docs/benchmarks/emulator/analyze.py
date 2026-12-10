"""Parse benchmark output folders into per-run and per-app numbers.

Usage: python analyze.py <out_dir> <label> [<label> ...]
"""
import re
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=-3))
YEAR = 2026
NEW_TTS = re.compile(r"^(\d\d-\d\d \d\d:\d\d:\d\d:\d{3}) new player piid:(\d+) .*package:com\.google\.android\.tts")
STARTED = re.compile(r"^(\d\d-\d\d \d\d:\d\d:\d\d:\d{3}) player piid:(\d+) event:started")


def ts(s):
    d = datetime.strptime(f"{YEAR}-{s}", "%Y-%m-%d %H:%M:%S:%f").replace(tzinfo=TZ)
    return d.timestamp()


def tts_starts(files):
    tts, starts = set(), set()
    for f in files:
        lines = Path(f).read_text(errors="replace").splitlines()
        for ln in lines:
            ln = ln.strip()
            m = NEW_TTS.match(ln)
            if m:
                tts.add(m.group(2))
        for ln in lines:
            ln = ln.strip()
            m = STARTED.match(ln)
            if m and m.group(2) in tts:
                starts.add(ts(m.group(1)))
    return sorted(starts)


def total_pss(line):
    nums = re.findall(r"\d+", line)
    return (int(nums[0]) + int(nums[3])) / 1024 if len(nums) > 3 else None


def run(d, r):
    kv = {}
    for ln in (d / f"r{r}.txt").read_text().splitlines():
        p = ln.split(None, 1)
        if len(p) == 2:
            kv[p[0]] = p[1]
    t0 = float(kv["t0"])
    proc = (d / f"r{r}_proc.txt").read_text().split()
    proc_s = float(proc[0]) - t0 if proc else None
    start = [s for s in tts_starts([d / f"r{r}_start_audio.txt"]) if s > t0]
    speech_s = start[0] - t0 if start else None
    starts = tts_starts(sorted(d.glob(f"r{r}_audio_*.txt")))
    lat, missed = [], 0
    for ln in (d / f"r{r}_gestures.txt").read_text().splitlines():
        g = float(ln.split()[3])
        hit = [s for s in starts if g - 0.3 < s < g + 2.4]
        if hit:
            lat.append((hit[0] - g) * 1000)
        else:
            missed += 1
    cpu = None
    if kv.get("cpu_before") and kv.get("cpu_after"):
        cpu = (int(kv["cpu_after"]) - int(kv["cpu_before"])) / 100
    return dict(proc_s=proc_s, speech_s=speech_s, rest=total_pss(kv.get("rest_pss", "")),
                after=total_pss(kv.get("after_pss", "")), cpu=cpu, lat=lat, missed=missed)


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def f(x, n=1):
    return "n/a" if x is None else f"{x:.{n}f}"


def main():
    out = Path(sys.argv[1])
    print("| App | Run | Enable to process start (s) | Enable to first speech (s) | PSS+swap at rest (MB) | PSS+swap after session (MB) | CPU in session (s) | Gesture to speech, median (ms) | Gestures with no speech |")
    print("|---|---|---|---|---|---|---|---|---|")
    summary = []
    for label in sys.argv[2:]:
        d = out / label
        runs = sorted(int(p.name[1]) for p in d.glob("r?.txt"))
        rs = [run(d, r) for r in runs]
        for r, x in zip(runs, rs):
            print(f"| {label} | {r} | {f(x['proc_s'],2)} | {f(x['speech_s'],2)} | {f(x['rest'])} | {f(x['after'])} | {f(x['cpu'],2)} | {f(med(x['lat']),0)} | {x['missed']}/{len(x['lat'])+x['missed']} |")
        all_lat = [v for x in rs for v in x["lat"]]
        summary.append((label, med([x["proc_s"] for x in rs]), med([x["speech_s"] for x in rs]),
                        med([x["rest"] for x in rs]), med([x["after"] for x in rs]),
                        med([x["cpu"] for x in rs]), med(all_lat),
                        statistics.quantiles(all_lat, n=10)[8] if len(all_lat) >= 10 else None))
    print()
    print("| App | Process start (s) | First speech (s) | PSS+swap at rest (MB) | PSS+swap after session (MB) | CPU in session (s) | Gesture to speech, median (ms) | p90 (ms) |")
    print("|---|---|---|---|---|---|---|---|")
    for s in summary:
        print(f"| {s[0]} | {f(s[1],2)} | {f(s[2],2)} | {f(s[3])} | {f(s[4])} | {f(s[5],2)} | {f(s[6],0)} | {f(s[7],0)} |")


main()

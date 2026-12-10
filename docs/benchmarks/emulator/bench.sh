# host-side: bench.sh <label> <pkg> <component> <runs>
export MSYS_NO_PATHCONV=1
A=${ADB:-adb}
label=$1; pkg=$2; comp=$3; runs=${4:-3}
OUT=${OUT_DIR:-out}/$label; mkdir -p $OUT
$A push "$(dirname "$0")/nav.sh" /data/local/tmp/nav.sh >/dev/null
off() { $A shell "settings put secure enabled_accessibility_services ''; settings put secure accessibility_enabled 0"; $A shell am force-stop $pkg; }
cpu() { p=$($A shell pidof $pkg | tr -d "\r"); [ -n "$p" ] && $A shell cat /proc/$p/stat | awk "{print \$14+\$15}"; }
pss() { $A shell dumpsys meminfo $pkg | grep -E "TOTAL PSS|^ +TOTAL " | head -1; }
for r in $(seq 1 $runs); do
  off; $A shell input keyevent HOME; sleep 25
  $A logcat -c
  t0=$($A shell "date +%s.%N; settings put secure enabled_accessibility_services $comp; settings put secure accessibility_enabled 1" | head -1 | tr -d '\r')
  sleep 45
  $A shell dumpsys audio > $OUT/r${r}_start_audio.txt
  $A logcat -d -v epoch | grep -E "Start proc [0-9]+:$pkg" > $OUT/r${r}_proc.txt
  $A shell input keyevent HOME; sleep 15
  echo "t0 $t0" > $OUT/r${r}.txt
  echo "rest_pss $(pss)" >> $OUT/r${r}.txt
  c1=$(cpu); echo "cpu_before $c1" >> $OUT/r${r}.txt
  $A shell rm -f /data/local/tmp/audio_*.txt
  $A shell sh /data/local/tmp/nav.sh /data/local/tmp/gestures.txt
  sleep 5
  c2=$(cpu); echo "cpu_after $c2" >> $OUT/r${r}.txt
  echo "after_pss $(pss)" >> $OUT/r${r}.txt
  $A shell dumpsys meminfo $pkg > $OUT/r${r}_meminfo.txt
  $A shell cat /data/local/tmp/gestures.txt > $OUT/r${r}_gestures.txt
  for i in 5 10 15 20 25; do $A shell cat /data/local/tmp/audio_$i.txt > $OUT/r${r}_audio_$i.txt; done
  $A shell pidof $pkg >> $OUT/r${r}.txt
  echo "run $r done: $(tr '\n' ' ' < $OUT/r${r}.txt)"
done
off

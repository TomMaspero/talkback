# device-side navigation session: $1 = output file
out=$1; : > $out
am start -S -W -a android.settings.SETTINGS > /dev/null 2>&1
sleep 6
i=0
for dir in F F F F F F F F F F F F F F F F F F F F B B B B B; do
  i=$((i+1))
  t1=$(date +%s.%N)
  if [ $dir = F ]; then input keyevent KEYCODE_TAB; else input keycombination KEYCODE_SHIFT_LEFT KEYCODE_TAB; fi
  # field 4: time after `input` returns (the #11 metric); field 5 (#13): time before it starts
  echo "key $i $dir $(date +%s.%N) $t1" >> $out
  sleep 2.5
  if [ $((i % 5)) -eq 0 ]; then dumpsys audio > /data/local/tmp/audio_$i.txt; fi
done

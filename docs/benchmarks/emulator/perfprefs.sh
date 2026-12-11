# host-side: perfprefs.sh <pkg> -- debug builds only (run-as). Stops the service, then sets
# pref_performance_stats=true and has_training_exit=true (skips the first-run tutorial).
export MSYS_NO_PATHCONV=1
A=${ADB:-adb}
pkg=${1:-com.android.talkback}
f=/data/user_de/0/$pkg/shared_prefs/${pkg}_preferences.xml
$A shell "settings put secure enabled_accessibility_services ''; settings put secure accessibility_enabled 0"
$A shell am force-stop $pkg
for kv in pref_performance_stats has_training_exit; do
  $A shell "run-as $pkg sed -i '/name=\"$kv\"/d' $f"
  $A shell "run-as $pkg sed -i 's|</map>|    <boolean name=\"$kv\" value=\"true\" />\n</map>|' $f"
done
$A shell "run-as $pkg grep -E 'pref_performance_stats|has_training_exit|first_time_user' $f"

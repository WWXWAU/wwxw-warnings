#!/bin/bash
set +e
dump() { adb shell uiautomator dump /sdcard/u.xml >/dev/null 2>&1; adb shell cat /sdcard/u.xml > /tmp/u.xml; }
tapt() { B=$(tr '>' '\n' < /tmp/u.xml | grep -i "$1" | grep -o 'bounds="[^"]*"' | ${2:-head -1} | grep -o '[0-9]*' | tr '\n' ' '); echo "TAP $1 -> $B"; set -- $B; if [ -n "$1" ]; then adb shell input tap $(( ($1+$3)/2 )) $(( ($2+$4)/2 )); fi; }
shot() { adb exec-out screencap -p > shots/$1.png; }
texts() { tr '>' '\n' < /tmp/u.xml | grep -o 'text="[^"]*"' | grep -v 'text=""' | head -${1:-15}; }
mkdir -p shots
adb install -r wwxw.apk
adb emu geo fix 115.8605 -31.9505; adb shell settings put secure location_mode 3
adb logcat -c
adb shell am start -n com.westweatherwatchers.app/.MainActivity
sleep 30; shot 1start
adb shell input tap 160 583; sleep 4; shot 2ok
adb shell input tap 15 610; sleep 20; shot 3home; dump; texts 20
sleep 10; dump; tapt 'text="Use my location"'; sleep 4; shot 4loc; dump; texts 10
tapt 'While using the app'; for k in 1 2 3 4 5 6; do adb emu geo fix 115.8605 -31.9505; sleep 5; shot 5after$k; adb shell pidof com.westweatherwatchers.app || echo "GONE at $k"; done
echo "=== app running? ==="; adb shell pidof com.westweatherwatchers.app || echo "NOT RUNNING"
adb logcat -d > shots/logcat.txt
P=$(grep -o 'Start proc [0-9]*:com.westweatherwatchers.app' shots/logcat.txt | head -1)
echo "proc: $P"
grep -iE "AndroidRuntime|FATAL|renderer|RenderProcess|crash|westweatherwatchers|Capacitor|geoloc|chromium.*(error|crash)" shots/logcat.txt | grep -v "PackageWatchdog\|RescueParty" | tail -80

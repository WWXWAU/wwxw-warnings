#!/bin/bash
set +e
tapt() { B=$(adb shell cat /sdcard/u.xml | tr '>' '\n' | grep -i "$1" | grep -o 'bounds="[^"]*"' | head -1 | grep -o '[0-9]*' | tr '\n' ' '); echo "$1 -> $B"; set -- $B; if [ -n "$1" ]; then adb shell input tap $(( ($1+$3)/2 )) $(( ($2+$4)/2 )); fi; }
dump() { adb shell uiautomator dump /sdcard/u.xml >/dev/null 2>&1; }
shot() { adb exec-out screencap -p > shots/$1.png; }
mkdir -p shots
adb install -r wwxw.apk
adb logcat -c
adb shell am start -n com.westweatherwatchers.app/.MainActivity
sleep 30; shot 1start; dump
adb shell cat /sdcard/u.xml | tr '>' '\n' | grep -o 'text="[^"]*"' | grep -v 'text=""' | head -30
tapt 'OK, got it'; sleep 3; shot 2ok
adb shell input tap 135 2280; sleep 12; shot 3home; dump
adb shell cat /sdcard/u.xml | tr '>' '\n' | grep -o 'text="[^"]*"' | grep -v 'text=""' | head -30
tapt 'Use my location'; sleep 5; shot 4afterloc; dump
adb shell cat /sdcard/u.xml | tr '>' '\n' | grep -o 'text="[^"]*"' | grep -v 'text=""' | head -20
tapt 'While using the app'; sleep 20; shot 5after
echo "=== app running? ==="; adb shell pidof com.westweatherwatchers.app || echo "NOT RUNNING"
echo "=== logcat ==="; adb logcat -d > shots/logcat.txt; grep -iE "AndroidRuntime|FATAL|Capacitor|renderer|geoloc|Process.*died|westweather.*(died|crash|kill)|exception|Permission" shots/logcat.txt | tail -120

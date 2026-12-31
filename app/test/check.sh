#!/bin/sh
set -e
cd "$(dirname "$0")/../.."
JAR=${ANDROID_HOME:-~/Library/Android/sdk}/platforms/android-36/android.jar
D=$(mktemp -d)
javac -nowarn -source 17 -target 17 -cp "$JAR" -d "$D" app/src/lab/rumble/L.java app/src/lab/rumble/Firmware.java app/src/lab/rumble/Flasher.java app/test/FirmwareCheck.java app/test/FlasherCheck.java
java -cp "$D:$JAR" lab.rumble.FirmwareCheck
java -cp "$D:$JAR" lab.rumble.FlasherCheck
rm -rf "$D"

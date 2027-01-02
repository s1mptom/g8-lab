#!/bin/sh
# Builds g8lab.apk without Gradle: javac -> d8 -> aapt2 (manifest + assets) -> zipalign -> apksigner (debug key).
set -e
cd "$(dirname "$0")"
SDK=${ANDROID_HOME:-~/Library/Android/sdk}
BT=$SDK/build-tools/37.0.0
JAR=$SDK/platforms/android-36/android.jar
rm -rf build && mkdir -p build/classes build/dex build/assets
cp -R assets/. build/assets/  # "/.": GNU cp would nest the folder
cp ../patches/edits_9516.txt build/assets/  # our patch; the GameSir image itself is downloaded on the phone
javac -nowarn -source 17 -target 17 -classpath "$JAR" -d build/classes src/lab/rumble/*.java
"$BT/d8" --min-api 31 --lib "$JAR" --output build/dex build/classes/lab/rumble/*.class
"$BT/aapt2" link -o build/base.apk -I "$JAR" --manifest AndroidManifest.xml -A build/assets
(cd build/dex && zip -q ../base.apk classes.dex)
"$BT/zipalign" -f 4 build/base.apk build/aligned.apk
[ -f debug.keystore ] || keytool -genkeypair -keystore debug.keystore -storepass android -keypass android \
  -alias debug -keyalg RSA -keysize 2048 -validity 10000 -dname CN=RumbleLab >/dev/null 2>&1
"$BT/apksigner" sign --ks debug.keystore --ks-pass pass:android --out g8lab.apk build/aligned.apk
echo built "$(pwd)/g8lab.apk"

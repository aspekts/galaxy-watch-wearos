#!/bin/sh
# Builds screentest.apk with the Android SDK tools alone (Git Bash on Windows, or Linux).
#   ANDROID_HOME, JAVA_HOME (JDK 17+)   build.sh <new out dir, absolute>
# Signed with this PC's own debug key.
set -e
export MSYS_NO_PATHCONV=1
O=${1:?out dir}; [ ! -e "$O" ] || { echo "$O exists already"; exit 1; }
cd "$(dirname "$0")"; mkdir -p "$O/tmp"; T=$O/tmp
BT=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1); JAR=$(ls -d "$ANDROID_HOME"/platforms/android-*/android.jar | sort -V | tail -1)
# assets/gains, if there: a measured map (measure.py). It is one watch's, so not in git.
A=; [ -f assets/gains ] && A="-A assets"
E=; [ -f "$BT/aapt2.exe" ] && E=.exe
PY=python3; python3 -c '' 2>/dev/null || PY=python
"$BT/aapt2$E" link -o "$T/a.apk" -I "$JAR" --manifest AndroidManifest.xml $A
"$JAVA_HOME/bin/javac" -nowarn --release 11 -cp "$JAR" -d "$T/classes" src/r800/screentest/*.java
"$JAVA_HOME/bin/java" -cp "$BT/lib/d8.jar" com.android.tools.r8.D8 --min-api 30 --lib "$JAR" --output "$T" "$T"/classes/r800/screentest/*.class
$PY -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1],'a').write(sys.argv[2],'classes.dex')" "$T/a.apk" "$T/classes.dex"
"$BT/zipalign$E" -f 4 "$T/a.apk" "$T/b.apk"
"$JAVA_HOME/bin/java" -jar "$BT/lib/apksigner.jar" sign --ks "$HOME/.android/debug.keystore" --ks-pass pass:android --out "$O/screentest.apk" "$T/b.apk"
ls -l "$O/screentest.apk"

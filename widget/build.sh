#!/bin/sh
# Builds the widget: ./build.sh <android.jar> <r8.jar> <what to call the result>
# The result has no signature yet. The server signs it, with a key of its own.
set -eu
android=$1 r8=$2 result=$3
work=$(mktemp -d)

aapt2 compile --dir res -o "$work/res.zip"
aapt2 link -I "$android" --manifest AndroidManifest.xml --java "$work/gen" -o "$work/app.apk" "$work/res.zip"
find src "$work/gen" -name '*.java' > "$work/sources"
javac --release 8 -Xlint:-options -encoding UTF-8 -cp "$android" -d "$work/classes" "@$work/sources"
java -cp "$r8" com.android.tools.r8.D8 --release --min-api 31 --lib "$android" --output "$work" $(find "$work/classes" -name '*.class')
zip -qj "$work/app.apk" "$work/classes.dex"
zipalign -f 4 "$work/app.apk" "$result"

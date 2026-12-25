#!/bin/bash
# Rebrand an existing local ad-hoc signed native bundle; no source rebuild.
set -euo pipefail
if [[ $# != 2 ]]; then
    echo "Usage: bash scripts/rename-native-app.sh existing.app new.app" >&2
    exit 2
fi
source_app=$1
output_app=$2
[[ -d "$source_app/Contents" && ! -e "$output_app" ]] || exit 2
codesign --verify --deep --strict "$source_app"
signature=$(codesign -dv "$source_app" 2>&1)
if ! grep -q '^Signature=adhoc$' <<< "$signature"; then
    echo 'Only ad-hoc signed bundles are supported.' >&2
    exit 2
fi
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
app="$stage/Mailbox Converter.app"
ditto "$source_app" "$app"
plist="$app/Contents/Info.plist"
old=$(/usr/libexec/PlistBuddy -c 'Print CFBundleExecutable' "$plist")
if [[ "$old" != MailboxConverter ]]; then
    mv "$app/Contents/MacOS/$old" "$app/Contents/MacOS/MailboxConverter"
fi
/usr/libexec/PlistBuddy -c 'Set CFBundleExecutable MailboxConverter' "$plist"
/usr/libexec/PlistBuddy -c 'Set CFBundleName Mailbox Converter' "$plist"
/usr/libexec/PlistBuddy -c 'Set CFBundleDisplayName Mailbox Converter' "$plist"
if ! /usr/libexec/PlistBuddy -c 'Print CFBundleDevelopmentRegion' "$plist" >/dev/null 2>&1; then
    /usr/libexec/PlistBuddy -c 'Add CFBundleDevelopmentRegion string en' "$plist"
fi
# SwiftUI may use localized keys for the old hardcoded title.
mkdir -p "$app/Contents/Resources/en.lproj"
strings="$app/Contents/Resources/en.lproj/Localizable.strings"
if [[ ! -e "$strings" ]]; then
    printf '"Mail Archive Converter" = "Mailbox Converter";\n' > "$strings"
fi
plutil -lint "$plist" "$strings"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
ditto "$app" "$output_app"
codesign --verify --deep --strict "$output_app"

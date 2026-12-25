#!/bin/bash
# Build the recovered Swift application using the existing local bundle for
# its icon, bundled readpst and libraries. Never overwrite the input or output.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# != 2 ]]; then
    echo "Usage: bash scripts/build-native.sh template.app destination.app" >&2
    exit 2
fi
template=$1
destination=$2
[[ -d "$template/Contents" && ! -e "$destination" ]] || exit 2
codesign --verify --deep --strict "$template"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
app="$stage/Mailbox Converter.app"
ditto "$template" "$app"
plist="$app/Contents/Info.plist"
old=$(/usr/libexec/PlistBuddy -c 'Print CFBundleExecutable' "$plist")
/usr/libexec/PlistBuddy -c 'Set CFBundleExecutable MailboxConverter' "$plist"
/usr/libexec/PlistBuddy -c 'Set CFBundleName Mailbox Converter' "$plist"
/usr/libexec/PlistBuddy -c 'Set CFBundleDisplayName Mailbox Converter' "$plist"
rm -rf "$app/Contents/Resources/ZipToPST" "$app/Contents/Resources/Mailbox Converter Backend"
ditto "$root/Mailbox Converter Backend" "$app/Contents/Resources/Mailbox Converter Backend"
find "$app/Contents/Resources/Mailbox Converter Backend" -name __pycache__ -type d -prune -exec rm -rf {} +
python3 -B "$root/native/generate_assets.py" "$stage/generated"
mkdir -p "$stage/cache"
xcrun swiftc -module-cache-path "$stage/cache" -parse-as-library -target arm64-apple-macos13.0 \
    "$root/native/Export.swift" "$root/native/ZipExport.swift" "$root/native/ArchiveExport.swift" \
    "$stage/generated/EmbeddedZipBackend.swift" "$stage/generated/EmbeddedArchiveAssets.swift" \
    "$root/native/MailboxView.swift" "$root/native/DockIcon.swift" "$root/native/main.swift" \
    -o "$app/Contents/MacOS/MailboxConverter"
if [[ "$old" != MailboxConverter ]]; then rm "$app/Contents/MacOS/$old"; fi
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
ditto "$app" "$destination"
codesign --verify --deep --strict "$destination"

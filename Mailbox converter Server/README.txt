Mailbox Converter for macOS

Double-click “Open Mailbox Converter.command”. Your browser will open the converter. Keep the terminal window open while using it; press Control-C in that window to stop the app and remove its temporary files.

Requires Python 3 and the libpst readpst utility. If readpst is missing and you use Homebrew, install it with: brew install libpst

Your file is processed locally. The app creates a folder named after the PST in Downloads/export eml and saves individual EML files there. If the folder already exists, a numbered folder is created instead. Conversion depends on libpst's support for the source PST; encrypted or damaged files may fail. Only email messages are exported, not contacts or calendar entries. The app stores temporary files on your computer while it is running, so allow enough free disk space for the source and output.

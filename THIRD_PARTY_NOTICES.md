# Third-party notices

Mailbox Converter Backend/writer includes MIT-licensed code. Retain both [the writer license](Mailbox%20Converter%20Backend/writer/LICENSE) and [PstBuilder notice](Mailbox%20Converter%20Backend/writer/LICENSE-PstBuilder.txt) with redistributed copies.

The exporter invokes an independently installed readpst from libpst. Python and Node.js are external runtimes. This repository does not distribute the native app or its bundled binaries. Inventory their licenses and source obligations separately before any binary release.

Native archive adapters use the MIT-licensed OLM and OST adapter source in native/vendor-source. The local runtime also uses aspose-email-foss 26.3 (MIT) and libpff-python 20261030 (LGPL-3.0-or-later). See [native notices](native/ThirdPartyNotices/) and [build instructions](docs/NATIVE_BUILD.md) for dependency provenance. The generated payload containing the compiled libpff extension is kept out of GitHub. Verify all corresponding source and redistribution obligations before publishing binaries.

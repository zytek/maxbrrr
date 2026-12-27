# GoAWK source snapshot

[GoAWK](https://github.com/benhoyt/goawk/tree/efb26c60c592ed6c645fd5121b674200d4101a34)
v1.34.0, commit `efb26c60c592ed6c645fd5121b674200d4101a34`, MIT, Ben Hoyt.
[Source archive](https://codeload.github.com/benhoyt/goawk/tar.gz/efb26c60c592ed6c645fd5121b674200d4101a34)
SHA-256 `f9a8c6fe4e6c747270ac1e4ea37557d7cdeb2919b14e12e20553ebcd1c0cd639`.

This standalone snapshot includes the command, all production packages, the
module definition, Markdown documentation and a self-contained subset of the
upstream tests. The retained tests cover the lexer, parser, interpreter
examples, CSV reader, streams, AST, compiler, resolver and file reader.
The original corpus, scripts, artwork and CI files are omitted. Two trailing
spaces were removed from the CSV guide. The external stringer generation
directive was removed. Its generated source is included.

GoAWK has no external module requirements. Build with the installed Go
toolchain and `go build -mod=vendor -o /tmp/goawk .`. Keep downloads disabled.
Run the included tests with `go test -mod=vendor ./...`.

Keep LICENSE.txt with the distribution. LICENSE-go.txt and LICENSE-getwild.txt
include the upstream notices for code derived from the [Go standard library](https://github.com/golang/go/blob/de4748c47c67392a57f250714509f590f68ad395/LICENSE)
and [getwild](https://github.com/mattn/getwild/blob/c2e221927ad626ea7e548abed928a43067006b1e/LICENSE).

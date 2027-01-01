# Tokenize a job command

Given `{"line":string}`, tokenize the **decoded string**. The result is
`{"words":[{"at":0,"text":"..."}, ...]}` in source order. Each `at` is a
zero-based UTF-8 byte offset into the decoded string, pointing to the first
source byte of the word, including any opening quote or escape.

* Only ASCII space and tab separate words, and only outside quotes. Ignore
  runs of separators. Any other whitespace, including a decoded newline,
  is ordinary data.
* At the start of a new word outside quotes, `#` ends processing. Ignore it
  and all remaining input, even malformed quotes. Inside a word it is literal.
* A single or double quote outside quotes opens a span ending with the same
  quote. Strip the delimiters. The other quote within a span is literal.
  Concatenate adjacent spans and unquoted text without inserting spaces.
  An empty span starts a word even when it contributes no text.
* Outside single quotes, backslash consumes the following character and
  appends that character literally. There are no special escape codes.
  Inside single quotes backslash is literal.

On error discard all words. A final unpaired backslash outside single
quotes returns `{"error":"escape","at":N}` at that backslash, even inside
an unterminated double quote. Otherwise an unterminated span returns
`{"error":"quote","at":N}` at its opening quote.

Examples, one input followed by its output

```json
{"line":"go 'two words'! # done"}
{"words":[{"at":0,"text":"go"},{"at":3,"text":"two words!"}]}
{"line":"é x\"y"}
{"error":"quote","at":4}
{"line":"  # skipped"}
{"words":[]}
```

All inputs contain valid Unicode scalar values. Each JSON input line fits in
64 KiB. Preserve text exactly, with no case folding or normalization.

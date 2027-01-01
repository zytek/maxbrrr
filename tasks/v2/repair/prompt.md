# Repair a resumable upload receiver

The Go function below sometimes acknowledges bytes it never received
or leaves corrupted data after rejecting a chunk. Fix its behavior and
include the JSON input/output glue. You may rewrite any part.

Each request is `{"size":N,"chunks":[{"at":offset,"data":[byte,...]},...]}`.
Start with N missing bytes represented by -1. Process chunks in order.

* A chunk fits if 0 ≤ offset ≤ N and offset + len(data) ≤ N. Empty
  chunks still require a valid offset.
* Accept a fitting chunk if every byte it covers is missing or already
  equals the supplied byte. A match, including zero, is a valid retry.
  On acceptance write the whole chunk. On rejection change nothing.
* After **each** chunk append `{"ok":boolean,"next":integer}` to
  `receipts`. Here `next` is the index of the first missing byte in the
  entire upload, or N if complete.

Return `{"receipts":[...],"bytes":[...]}` with the final N integers,
including -1 at each remaining hole. Empty arrays are `[]`.
N and each data length are 0 to 256, offsets are integers from -512
through 512, and each byte is an integer from 0 to 255. There are up to
500 chunks per request.

Example input and output

```json
{"size":3,"chunks":[{"at":1,"data":[0]},{"at":0,"data":[7,1]},{"at":0,"data":[7]}]}
{"receipts":[{"ok":true,"next":0},{"ok":false,"next":0},{"ok":true,"next":2}],"bytes":[7,0,-1]}
```

Broken implementation (assume the structs use the JSON fields above and
`Data` is `[]int`)

```go
func receive(n int, chunks []Chunk) ([]Receipt, []int) {
    buf := make([]int, n)
    for i := range buf { buf[i] = -1 }
    receipts := []Receipt{}
    next := 0
    for _, c := range chunks {
        end := c.At + len(c.Data)
        ok := c.At >= 0 && end < n
        if ok {
            for j, v := range c.Data {
                p := c.At + j
                if buf[p] > 0 && buf[p] != v {
                    ok = false
                    break
                }
                buf[p] = v
            }
        }
        if ok && c.At <= next { next = end }
        receipts = append(receipts, Receipt{OK: ok, Next: next})
    }
    return receipts, buf
}
```

Implement an offline AES-GCM interoperability adapter for test vectors. Use Go's standard crypto/aes and crypto/cipher with a 12-byte nonce and a 16-byte authentication tag. Each request is independent. The fixed nonces here are for test vectors only.

Every request has strings op, key, aad and data. A seal request also has a nonce string. All byte strings use even-length hexadecimal, case insensitive on input, lowercase on output. Empty strings encode zero bytes. Reject other characters, including whitespace, and reject partial decodes. Keys decode to exactly 16, 24 or 32 bytes. Authenticate the decoded aad as additional data without including it in the envelope.

* seal takes plaintext in data. Return {"data":hexEnvelope}. The envelope is the concatenation of nonce, tag, then ciphertext in that order. Use the supplied nonce.
* open takes the envelope in data. Return {"data":hexPlaintext} only on successful authentication. Empty plaintext is valid.
* Return only {"error":"invalid"} for unknown operations, malformed hex, invalid lengths or an envelope shorter than 28 bytes. For a structurally valid envelope that fails authentication return only {"error":"auth"}. Continue processing subsequent requests.

Example input

    {"op":"seal","key":"00000000000000000000000000000000","nonce":"000000000000000000000000","aad":"","data":"00000000000000000000000000000000"}

Example output

    {"data":"000000000000000000000000ab6e47d42cec13bdf53a67b21257bddf0388dace60b6a392f328c2b971b2fe78"}

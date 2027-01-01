//go:build ignore

package main

import (
	"crypto/aes"
	"crypto/cipher"
	"encoding/hex"
	"encoding/json"
	"os"
	"strings"
)

// Keep the nonce, tag and body split in hex. Convert to the AEAD layout
// only at the API boundary.
func convert(q map[string]string) map[string]string {
	invalid := map[string]string{"error": "invalid"}
	k, err := hex.DecodeString(q["key"])
	if err != nil {
		return invalid
	}
	block, err := aes.NewCipher(k)
	if err != nil {
		return invalid
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return invalid
	}
	aad, err := hex.DecodeString(q["aad"])
	if err != nil {
		return invalid
	}

	data, nonce := q["data"], q["nonce"]
	n, edge := 2*gcm.NonceSize(), 2*(gcm.NonceSize()+gcm.Overhead())
	switch q["op"] {
	case "open":
		if len(data) < edge {
			return invalid
		}
		nonce, data = data[:n], data[edge:]+data[n:edge]
	case "seal":
		if len(nonce) != n {
			return invalid
		}
	default:
		return invalid
	}
	iv, err := hex.DecodeString(nonce)
	if err != nil {
		return invalid
	}
	payload, err := hex.DecodeString(data)
	if err != nil {
		return invalid
	}
	if q["op"] == "open" {
		plain, err := gcm.Open(nil, iv, payload, aad)
		if err != nil {
			return map[string]string{"error": "auth"}
		}
		return map[string]string{"data": hex.EncodeToString(plain)}
	}
	sealed := hex.EncodeToString(gcm.Seal(nil, iv, payload, aad))
	return map[string]string{"data": strings.ToLower(nonce) + sealed[len(data):] + sealed[:len(data)]}
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var q map[string]string
		if in.Decode(&q) != nil {
			return
		}
		out.Encode(convert(q))
	}
}

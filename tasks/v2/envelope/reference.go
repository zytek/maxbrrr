package main

import (
	"crypto/aes"
	"crypto/cipher"
	"encoding/hex"
	"encoding/json"
	"os"
)

type request struct {
	Op, Key, Nonce, Aad, Data string
}

type result map[string]string

func adapt(r request) result {
	invalid := result{"error": "invalid"}
	key, e1 := hex.DecodeString(r.Key)
	aad, e2 := hex.DecodeString(r.Aad)
	data, e3 := hex.DecodeString(r.Data)
	if e1 != nil || e2 != nil || e3 != nil {
		return invalid
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return invalid
	}
	a, err := cipher.NewGCM(block)
	if err != nil {
		panic(err)
	}
	n, t := a.NonceSize(), a.Overhead()
	switch r.Op {
	case "seal":
		nonce, err := hex.DecodeString(r.Nonce)
		if err != nil || len(nonce) != n {
			return invalid
		}
		sealed := a.Seal(nil, nonce, data, aad)
		wire := append(nonce, sealed[len(data):]...)
		wire = append(wire, sealed[:len(data)]...)
		return result{"data": hex.EncodeToString(wire)}
	case "open":
		if len(data) < n+t {
			return invalid
		}
		sealed := append([]byte{}, data[n+t:]...)
		sealed = append(sealed, data[n:n+t]...)
		plain, err := a.Open(nil, data[:n], sealed, aad)
		if err != nil {
			return result{"error": "auth"}
		}
		return result{"data": hex.EncodeToString(plain)}
	default:
		return invalid
	}
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	for {
		var r request
		if in.Decode(&r) != nil {
			return
		}
		if err := out.Encode(adapt(r)); err != nil {
			panic(err)
		}
	}
}

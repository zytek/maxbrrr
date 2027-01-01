//go:build linux && cgo

package main

import (
	"bytes"
	"testing"
)

func TestDrain(t *testing.T) {
	var s stream
	data := make([]byte, maxOutput)
	n, err := s.Write(data)
	if err != nil || n != maxOutput || s.cut {
		t.Fatal("premature truncation")
	}
	if n, err = s.Write(data); err != nil || n != maxOutput || !s.cut || len(s.data) != maxOutput {
		t.Fatal("drain failure")
	}
}
func TestDecode(t *testing.T) {
	valid := []byte(`{"nonce":"0102030405060708090a0b0c0d0e0f10","answer":"a","lane":7,"sql":false,"inputs":"Cg=="}`)
	if *decode(valid).Lane != 7 {
		t.Fatal("valid lane")
	}
	for _, bad := range [][]byte{bytes.ReplaceAll(valid, []byte("7,"), []byte("8,")), append(valid, valid...), bytes.ReplaceAll(valid, []byte("nonce"), []byte("unknown"))} {
		func() {
			defer func() {
				if recover() == nil {
					t.Fatal("invalid job accepted")
				}
			}()
			decode(bad)
		}()
	}
}

package main

import (
	"bufio"
	"encoding/json"
	"os"
	"strings"
)

type word struct {
	At   int    `json:"at"`
	Text string `json:"text"`
}

type failure struct {
	Error string `json:"error"`
	At    int    `json:"at"`
}

func tokenize(s string) any {
	words := []word{}
	var text strings.Builder
	var quote byte
	start, opened := -1, -1
	finish := func() {
		if start >= 0 {
			words = append(words, word{start, text.String()})
			text.Reset()
			start = -1
		}
	}
	for i := 0; i < len(s); i++ {
		b := s[i]
		if quote == 0 && (b == ' ' || b == '\t') {
			finish()
			continue
		}
		if b == '#' && start < 0 {
			break
		}
		if start < 0 {
			start = i
		}
		switch {
		case b == '\\' && quote != '\'':
			if i+1 == len(s) {
				return failure{"escape", i}
			}
			// UTF-8 continuation bytes cannot be syntax characters.
			i++
			text.WriteByte(s[i])
		case quote != 0 && quote == b:
			quote = 0
		case quote == 0 && (b == '\'' || b == '"'):
			quote, opened = b, i
		default:
			text.WriteByte(b)
		}
	}
	if quote != 0 {
		return failure{"quote", opened}
	}
	finish()
	return map[string]any{"words": words}
}

func main() {
	in := json.NewDecoder(bufio.NewReader(os.Stdin))
	out := json.NewEncoder(os.Stdout)
	var req struct{ Line string }
	for in.Decode(&req) == nil {
		if out.Encode(tokenize(req.Line)) != nil {
			return
		}
	}
}

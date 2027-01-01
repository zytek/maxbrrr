//go:build ignore

package main

import (
	"encoding/json"
	"os"
	"strings"
	"unicode/utf8"
)

// Consume one word at a time. The unconsumed suffix determines byte offsets.
func parse(line string) any {
	rest := line
	pop := func() rune {
		r, n := utf8.DecodeRuneInString(rest)
		rest = rest[n:]
		return r
	}
	words := []map[string]any{}
	for {
		rest = strings.TrimLeft(rest, " \t")
		if rest == "" || rest[0] == '#' {
			return map[string]any{"words": words}
		}
		start := len(line) - len(rest)
		var word strings.Builder
		var delimiter rune
		var opening int
		for rest != "" && (delimiter != 0 || rest[0] != ' ' && rest[0] != '\t') {
			at := len(line) - len(rest)
			r := pop()
			switch {
			case delimiter != 0 && r == delimiter:
				delimiter = 0
			case delimiter == 0 && (r == '"' || r == '\''):
				delimiter, opening = r, at
			case r == '\\' && delimiter != '\'':
				if rest == "" {
					return map[string]any{"error": "escape", "at": at}
				}
				word.WriteRune(pop())
			default:
				word.WriteRune(r)
			}
		}
		if delimiter != 0 {
			return map[string]any{"error": "quote", "at": opening}
		}
		words = append(words, map[string]any{"text": word.String(), "at": start})
	}
}

func main() {
	in, out := json.NewDecoder(os.Stdin), json.NewEncoder(os.Stdout)
	var req struct{ Line string }
	for in.Decode(&req) == nil {
		out.Encode(parse(req.Line))
	}
}

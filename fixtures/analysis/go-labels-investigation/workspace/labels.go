package main

import (
	"fmt"
	"strings"
)

// Preview truncates each component before placing it on the sign.
func Preview(raw string, width int) string {
	parts := strings.Split(raw, "/")
	for i, part := range parts {
		s := strings.TrimSpace(part)
		if len(s) > width {
			s = string([]rune(s)[:min(width, len([]rune(s)))]) + "+"
		}
		parts[i] = s
	}
	return strings.Join(parts, " > ")
}

func main() {
	fmt.Println("tram=" + Preview("hub / north", 3))
	fmt.Println("bike=" + Preview("Łódź / A", 4))
	fmt.Println("taxi=" + Preview("東京駅 / exit", 2))
	fmt.Println("metro=" + Preview("  / B", 1))
}

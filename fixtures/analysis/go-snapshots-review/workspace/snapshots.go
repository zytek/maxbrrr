package main

import (
	"fmt"
	"strings"
)

// History retains a rolling pair of station codes after each arrival.
func History(codes []string) string {
	window := make([]string, 0, 2)
	var frames [][]string
	for _, code := range codes {
		if len(window) == cap(window) {
			copy(window, window[1:])
			window = window[:1]
		}
		window = append(window, code)
		frames = append(frames, window)
	}
	output := make([]string, len(frames))
	for i, frame := range frames {
		output[i] = strings.Join(frame, "")
	}
	return strings.Join(output, "/")
}

func main() {
	fmt.Println("local=" + History([]string{"A", "B"}))
	fmt.Println("loop=" + History([]string{"B", "A", "B"}))
	fmt.Println("express=" + History([]string{"P", "Q", "R", "S"}))
	fmt.Println("shuttle=" + History([]string{"N", "N", "N"}))
}

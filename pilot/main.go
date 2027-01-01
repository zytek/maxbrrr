package main

import "os"

func main() {
	switch os.Args[1] {
	case "core", "smoke", "screen":
		hosted(os.Args[1])
	case "audit":
		if !audit(os.Args[2:]) {
			os.Exit(1)
		}
	case "load":
		if !loadTest() {
			os.Exit(1)
		}
	case "validate":
		if !validate(os.Stdout) {
			os.Exit(1)
		}
	default:
		panic("use validate or load")
	}
}

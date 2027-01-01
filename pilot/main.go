package main

import "os"

func main() {
	switch os.Args[1] {
	case "load":
		loadTest()
	case "validate":
		if !validate(os.Stdout) {
			os.Exit(1)
		}
	default:
		panic("use validate or load")
	}
}

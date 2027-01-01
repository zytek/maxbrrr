package main

import (
	"fmt"
	"os"
)

func main() {
	switch os.Args[1] {
	case "core", "smoke", "screen":
		hosted(os.Args[1])
	case "profile":
		arg := ""
		if len(os.Args) > 2 {
			arg = os.Args[2]
		}
		profile(arg)
	case "report":
		path := ""
		if len(os.Args) > 3 {
			path = os.Args[3]
		}
		fmt.Println(string(encode(report(os.Args[2], path))))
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

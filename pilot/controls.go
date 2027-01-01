package main

import "fmt"

// These trusted test inputs also go through the disposable guest. No
// compiler ever sees a source file on the host. This is separate from task
// mutation probes so a worker fault cannot count as a killed mutant.
func controls() bool {
	t := task{Name: "control", Inputs: []byte("0\n"), Cases: []example{{"one", []byte("0"), []byte("1")}}}
	good := true
	for _, c := range []struct{ name, source, want string }{
		{"syntax", "package main\nfunc main(){ var }", "compile"},
		{"unused", "package main\nimport \"fmt\"\nfunc main(){}", "compile"},
		{"non-main", "package helper\nfunc Helper(){}", "compile"},
		{"exit-code", "package main\nimport \"os\"\nfunc main(){os.Exit(125)}", "runtime"},
		{"panic", "package main\nfunc main(){panic(1)}", "runtime"},
		{"oversize", "package main\nimport \"os\"\nfunc main(){os.Stdout.Write(make([]byte,4194305))}", "overflow"},
		{"trailing", "package main\nimport \"fmt\"\nfunc main(){fmt.Println(1);fmt.Println(2)}", "format"},
		{"wrong", "package main\nimport \"fmt\"\nfunc main(){fmt.Println(0)}", "wrong"},
		{"deadline", "package main\nimport \"time\"\nfunc main(){time.Sleep(18*time.Second)}", "timeout"},
		{"after-deadline", "package main\nimport (\"fmt\";\"os\")\nfunc main(){if _,ok:=os.LookupEnv(\"OPENROUTER_API_KEY\");ok{os.Exit(9)};fmt.Println(1)}", "pass"},
	} {
		g := run(t, c.source, 0, "")
		fmt.Println(string(encode([]any{c.name, c.want, g.Status, g.Wall})))
		good = good && g.Status == c.want
	}
	return good
}

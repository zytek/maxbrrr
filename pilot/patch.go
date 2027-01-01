package main

import (
	"go/ast"
	"go/parser"
	"go/token"
	"strings"
)

const patchDriver = `package main
import (
	_driverJSON "encoding/json"
	_driverOS "os"
)
type Request struct { At, Key, Cost int }

func main() {
	dec := _driverJSON.NewDecoder(_driverOS.Stdin)
	enc := _driverJSON.NewEncoder(_driverOS.Stdout)
	for {
		var q struct {
			Limit, Window int
			Requests []Request
		}
		if dec.Decode(&q) != nil { return }
		if enc.Encode(admit(q.Limit, q.Window, q.Requests)) != nil { return }
	}
}
`

func patchType(expr ast.Expr, name string) bool {
	if strings.HasPrefix(name, "[]") {
		s, ok := expr.(*ast.ArrayType)
		if !ok || s.Len != nil {
			return false
		}
		expr, name = s.Elt, name[2:]
	}
	id, ok := expr.(*ast.Ident)
	return ok && id.Name == name
}

// Accept grouped or separate int parameters. A function's exact name,
// parameter names and types, and sole unnamed result are part of the edit.
func patchSignature(f *ast.FuncDecl) bool {
	if f.Name.Name != "admit" || f.Recv != nil || f.Body == nil || f.Type.TypeParams != nil {
		return false
	}
	names := []string{"limit", "window", "requests"}
	types := []string{"int", "int", "[]Request"}
	i := 0
	for _, p := range f.Type.Params.List {
		if len(p.Names) == 0 {
			return false
		}
		for _, id := range p.Names {
			if i >= len(names) || id.Name != names[i] || !patchType(p.Type, types[i]) {
				return false
			}
			i++
		}
	}
	result := f.Type.Results
	return i == len(names) && result != nil && len(result.List) == 1 &&
		len(result.List[0].Names) == 0 && patchType(result.List[0].Type, "[]bool")
}

const invalidPatch = "package main\nfunc main() { @ }\n"

// Parsing is an edit boundary only. Even valid replacements remain untrusted
// and are compiled and executed only by the isolated guest.
func patchProgram(src string) string {
	if len(src)+len(patchDriver) > 256000 {
		return invalidPatch
	}
	file, err := parser.ParseFile(token.NewFileSet(), "replacement.go", "package main\n"+src, parser.ParseComments)
	if err != nil || len(file.Decls) != 1 {
		return invalidPatch
	}
	f, ok := file.Decls[0].(*ast.FuncDecl)
	if !ok || !patchSignature(f) {
		return invalidPatch
	}
	for _, group := range file.Comments {
		for _, c := range group.List {
			if strings.HasPrefix(c.Text, "//go:") || strings.HasPrefix(c.Text, "//line ") || strings.HasPrefix(c.Text, "/*line ") {
				return invalidPatch
			}
		}
	}
	// Local names can shadow built-ins. Only references resolved outside
	// this function can access the host driver or print built-ins.
	for _, id := range file.Unresolved {
		switch id.Name {
		case "_driverOS", "_driverJSON", "main", "print", "println":
			return invalidPatch
		}
	}
	return patchDriver + src
}

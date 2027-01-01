package main

import (
	"go/parser"
	"go/token"
	"strings"
	"testing"
)

// Reserve one hand-derived example per original task for a future revision.
// Test-only data: never sent to the guest or used for either current grade.
var reserved = map[string]struct{ input, want string }{
	"delta":      {`{"mod":13,"samples":[12,0,12,null,12,11,11]}`, `{"total":25,"wraps":2}`},
	"merge":      {`{"rows":[{"key":"Id","rev":-7,"value":null},{"key":"Id","rev":-7,"value":"\u0000"},{"key":"id","rev":0,"value":""}]}`, `{"Id":"\u0000","id":""}`},
	"ledger":     {`"INSERT INTO merchants VALUES (-9),(0); INSERT INTO rates VALUES (0,NULL,1,NULL,-2),(-2,0,0,2,0); INSERT INTO sales VALUES (3,0,1,7,0),(4,0,2,7,0);"`, `[[-9,0,0,0],[0,2,0,16]]`},
	"parser":     {`{"line":"\\🦊''#a\t'' #\\"}`, `{"words":[{"at":0,"text":"🦊#a"},{"at":10,"text":""}]}`},
	"envelope":   {`{"op":"open","key":"00000000000000000000000000000000","aad":"00","data":"00000000000000000000000058e2fccefa7e3061367f1d57a4e7455g"}`, `{"error":"invalid"}`},
	"simulation": {`{"ttl":3,"events":[{"at":4,"op":"push","id":"e\u0301","team":"a"},{"at":4,"op":"take"},{"at":7,"op":"push","id":"é","team":"a"},{"at":7,"op":"take"},{"at":7,"op":"take"}]}`, `[true,{"id":"e\u0301","token":1},true,{"id":"e\u0301","token":2},{"id":"é","token":3}]`},
	"lineage":    {`"INSERT INTO packages VALUES (2,1,0),(20,1,0),(-2,9,1),(0,1,0); INSERT INTO releases VALUES (0),(-2); INSERT INTO dependencies VALUES (0,-2),(-2,20),(0,2),(2,20),(20,0);"`, `[[-2,0,0,0],[0,2,2,2]]`},
	"algorithm":  {`{"ticks":9,"width":3,"spans":[[0,9,-1],[3,6,-1]]}`, `{"score":-3,"first":0,"count":2}`},
	"repair":     {`{"size":2,"chunks":[{"at":1,"data":[0]},{"at":0,"data":[1,2]},{"at":2,"data":[]}]}`, `{"receipts":[{"ok":true,"next":0},{"ok":false,"next":0},{"ok":true,"next":0}],"bytes":[-1,0]}`},
	"packing":    {`{"capacity":17,"sizes":[9,7,8,10,17]}`, `[[0,2],[1,3],[4]]`},
}

func TestPositiveSourcesAndReserves(t *testing.T) {
	if len(positiveTasks) != 10 || len(reserved) != 10 {
		t.Fatal("original panel changed")
	}
	seen := map[string]bool{}
	for _, name := range positiveTasks {
		base := load(name)
		src := alternateSource(base)
		if seen[name] || clean(src) == "" || clean(src) == clean(base.Ref) || len(src) > 256000 {
			t.Fatal(name)
		}
		seen[name] = true
		if !base.SQL {
			f, err := parser.ParseFile(token.NewFileSet(), "alternate.go", src, 0)
			if err != nil || f.Name.Name != "main" {
				t.Fatal(name, err)
			}
		} else if strings.Count(src, ";") != 1 {
			t.Fatal(name)
		}
		c := reserved[name]
		if !valid([]byte(c.input)) || !valid([]byte(c.want)) || name == "packing" && !packingOK([]byte(c.input), []byte(c.want)) {
			t.Fatal(name)
		}
		for _, suite := range []task{base, holdout(base)} {
			for _, used := range suite.Cases {
				if same(used.Input, []byte(c.input)) {
					t.Fatal(name, used.Name)
				}
			}
		}
	}
}

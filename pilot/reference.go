package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"unicode/utf8"
)

// External controls have no trusted provider clocks, seed or backend
// attestation. Do not mix them into inference throughput or width claims.
func controlDir(id string) string {
	if id == "" || strings.HasPrefix(id, ".") || filepath.Base(id) != id {
		panic("invalid reference ID")
	}
	return "../.local/v2/blind/" + id
}
func bundle(id string, trial int) {
	if trial < 1 || trial > 5 {
		panic("invalid replicate")
	}
	root := controlDir(id)
	check(os.MkdirAll(filepath.Dir(root), 0700))
	check(os.Mkdir(root, 0700))
	var text strings.Builder
	for i := range allTasks {
		t := taskPrompt(allTasks[(i+3*(trial-1))%len(allTasks)])
		fmt.Fprintf(&text, "\n## %s.answer\n\n%s\n", t.Name, t.Prompt)
	}
	check(os.WriteFile(root+"/questions.md", []byte(text.String()), 0600))
}
func referenceTasks(id string) []string {
	parent, rev := strings.CutSuffix(id, "-rev")
	if !rev {
		return allTasks
	}
	if strings.HasSuffix(parent, "-rev") {
		panic("one revision only")
	}
	var names []string
	for _, n := range allTasks {
		base := controlDir(parent) + "/evidence/" + n
		var g grade
		check(json.Unmarshal([]byte(read(base+".0.grade")), &g))
		if g.Status == "pass" || g.Status == "infra" {
			continue
		}
		verified := verifySourceGrade(load(n), attempt{Lane: 0, Grade: g}, base+".0", read(base+".answer"))
		if len(verified) > 0 {
			names = append(names, n)
		}
	}
	return names
}

func revisionBundle(parent string) {
	id := parent + "-rev"
	root := controlDir(id)
	var text strings.Builder
	for _, n := range referenceTasks(id) {
		t := load(n)
		fmt.Fprintf(&text, "\n## %s.answer\n\nUser\n%s\n\nAssistant\n%s\n\nUser\n%s\n", n, t.Prompt, read(controlDir(parent)+"/evidence/"+n+".answer"), revisionPrompt)
	}
	if text.Len() == 0 {
		panic("no eligible answers")
	}
	check(os.Mkdir(root, 0700))
	check(os.WriteFile(root+"/questions.md", []byte(text.String()), 0600))
}
func reference(id string) bool {
	root := controlDir(id)
	f, e := os.OpenRoot(root)
	check(e)
	defer f.Close()
	dst := root + "/evidence"
	check(os.Mkdir(dst, 0700))
	good := true
	for _, n := range referenceTasks(id) {
		t := load(n)
		h := holdout(t)
		name := n + ".answer"
		info, e := f.Lstat(name)
		if os.IsNotExist(e) {
			fmt.Println(string(encode([]any{n, t.ID, h.ID, grade{Status: "absent"}, grade{Status: "absent"}})))
			good = false
			continue
		}
		check(e)
		if !info.Mode().IsRegular() || info.Size() > 256000 {
			panic("unsupported submission")
		}
		file, e := f.Open(name)
		check(e)
		data, e := io.ReadAll(io.LimitReader(file, 256001))
		check(e)
		check(file.Close())
		if !utf8.Valid(data) || len(data) > 256000 {
			panic("invalid source")
		}
		path := dst + "/" + n
		check(os.WriteFile(path+".answer", data, 0600))
		grades := [2]grade{}
		for i, q := range []task{t, h} {
			base := fmt.Sprintf("%s.%d", path, i)
			g := run(q, string(data), 0, base)
			atomicRecord(base+".grade", g)
			if g.Status == "infra" {
				panic("reference lane unavailable")
			}
			verifySourceGrade(q, attempt{Lane: 0, Grade: g}, base, string(data))
			grades[i] = g
		}
		fmt.Println(string(encode([]any{n, t.ID, h.ID, grades[0], grades[1]})))
	}
	return good
}

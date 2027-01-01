package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"time"
)

// Offline parser ceiling. No request overhead or actual network pacing.
func replay(root string, times int) {
	if filepath.Base(root) != root || strings.HasPrefix(root, ".") {
		panic("expected run ID")
	}
	entries, e := os.ReadDir("../.local/v2/" + root)
	check(e)
	for _, file := range entries {
		if !strings.HasSuffix(file.Name(), ".json") {
			continue
		}
		p := "../.local/v2/" + root + "/" + file.Name()
		var old attempt
		check(json.Unmarshal([]byte(read(p)), &old))
		if old.Grade.Status == "request_timeout" || old.Grade.Status == "cancelled" || old.Grade.Status == "stage_deadline" {
			// A bare byte replay lacks the original read error and live deadline.
			fmt.Println(string(encode([]any{strings.TrimSuffix(file.Name(), ".json"), 0, nil, nil, old.Grade.Status})))
			continue
		}
		if old.HTTP != 200 {
			continue
		}
		base := strings.TrimSuffix(p, ".json")
		raw, e := os.ReadFile(base + ".stream")
		check(e)
		answer, e := os.ReadFile(base + ".answer")
		if e != nil && !os.IsNotExist(e) {
			panic(e)
		}
		for i := range times {
			var a attempt
			start := time.Now()
			text, reason := stream(bytes.NewReader(raw), &a, start)
			elapsed := time.Since(start).Seconds()
			expected := ""
			if answer == nil {
				expected = old.Grade.Status
			}
			match := reason == expected && text == string(answer) && reflect.DeepEqual(old.Usage, a.Usage) && a.Model == old.Model && a.Provider == old.Provider
			fmt.Println(string(encode([]any{filepath.Base(base), i, elapsed, match, reason})))
		}
	}
}

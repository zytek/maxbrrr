//go:build linux && cgo && sqlgrade_sandbox

package main

import (
	"os"
	"strings"
	"testing"
)

// Run in the disposable Linux grading sandbox, using only synthetic data.
func TestGrade(t *testing.T) {
	const fixture = "CREATE TABLE merchants(id INTEGER PRIMARY KEY); INSERT INTO merchants VALUES (-1),(0);"
	const seq = "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<1025)"
	for _, tc := range []struct{ name, sql, want string }{
		{"types", "SELECT id,NULL,1.0,1e-5 FROM merchants ORDER BY id; /*ok*/ --end", "[[-1, null, 1.0, 1e-05], [0, null, 1.0, 1e-05]]"},
		{"quotes", "SELECT 'é🙂',char(0),char(9),';'", "[[\"\\u00e9\\ud83d\\ude42\", \"\\u0000\", \"\\t\", \";\"]]"},
		{"empty-result", "SELECT 1,2,3,4 WHERE 0", "[]"},
		{"empty-statement", "-- empty", shapeError},
		{"columns", "SELECT 1,2,3", shapeError},
		{"blob", "SELECT 1,2,3,x'01'", shapeError},
		{"infinity", "SELECT 1,2,3,1e999", shapeError},
		{"bad-text", "SELECT 1,2,3,CAST(x'ff' AS TEXT)", queryError},
		{"second-statement", "SELECT 1,2,3,4; /*ok*/ SELECT 5", queryError},
		{"bind", "SELECT 1,2,3,?", queryError},
		{"embedded-null", "SELECT 1,2,3,4\x00", queryError},
		{"cte-count", "WITH c(x) AS (SELECT id FROM merchants) SELECT count(*),2,3,4 FROM c", "[[2, 2, 3, 4]]"},
		{"metadata-count", "SELECT count(*),2,3,4 FROM sqlite_master", queryError},
		{"metadata", "SELECT 1,2,3,name FROM sqlite_master", queryError},
		{"write", "DELETE FROM merchants RETURNING 1,2,3,4", queryError},
		{"pragma", "PRAGMA database_list", queryError},
		{"size", "SELECT 1,2,3,zeroblob(65537)", queryError},
		{"row-limit", seq + " SELECT i,2,3,4 FROM n", shapeError},
		{"steps", seq + " SELECT sum(a.i+b.i),2,3,4 FROM n a CROSS JOIN n b", stepsError},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got, err := grade(fixture, tc.sql)
			if err != nil || string(got) != tc.want {
				t.Fatalf("got %q (%v), want %q", got, err, tc.want)
			}
		})
	}
}

func TestFixtureErrors(t *testing.T) {
	for _, script := range []string{"broken fixture", "PRAGMA foreign_keys=OFF", "CREATE TABLE x(id INTEGER PRIMARY KEY); INSERT INTO x VALUES (1),(1);"} {
		if _, err := grade(script, "SELECT 1,2,3,4"); err == nil {
			t.Fatal("fixture accepted")
		}
	}
}

func TestMalformedInput(t *testing.T) {
	t.Chdir(t.TempDir())
	for path, data := range map[string]string{"answer.sql": "SELECT 1,2,3,4", "inputs": "null\n"} {
		if err := os.WriteFile(path, []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if run() == nil {
		t.Fatal("malformed fixture should fail setup")
	}
}

func TestRowsAtLimit(t *testing.T) {
	result, err := grade("", "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<1024) SELECT 1,2,3,4 FROM n")
	if err != nil || strings.Count(string(result), "[1, 2, 3, 4]") != 1024 {
		t.Fatalf("limit rejected: %v %.80s", err, result)
	}
}

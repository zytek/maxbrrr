//go:build linux && cgo

// Command sqlgrade runs only inside the grading sandbox. It receives the
// answer and trusted setup scripts, never the expected rows.
package main

/*
#cgo LDFLAGS: -lsqlite3
#include <sqlite3.h>
#include <stdlib.h>
#include <string.h>

static int forbidden(const char *name) {
	return !name || !sqlite3_stricmp(name, "load_extension") ||
		!sqlite3_stricmp(name, "readfile") || !sqlite3_stricmp(name, "writefile");
}

static int authorize(void *ctx, int op, const char *table, const char *fn,
                     const char *db, const char *origin) {
	if (op == SQLITE_SELECT || op == SQLITE_RECURSIVE) return SQLITE_OK;
	if (op == SQLITE_FUNCTION && !forbidden(fn)) return SQLITE_OK;
	// Constant projections and COUNT(*) on a derived table may have
 // no DB or column. Exclude SQLite's reserved catalog namespace
 // explicitly even on a zero-column read. Each fresh DB contains only
 // the approved fixture tables, and no attached databases or views.
 if (op == SQLITE_READ && !db && fn && !*fn && table &&
     sqlite3_strnicmp(table, "sqlite_", 7) && sqlite3_strnicmp(table, "pragma_", 7))
     return SQLITE_OK;
 if (op == SQLITE_READ && table && (
		!strcmp(table,"merchants") || !strcmp(table,"rates") ||
		!strcmp(table,"sales") || !strcmp(table,"releases") ||
		!strcmp(table,"packages") || !strcmp(table,"dependencies")
	)) return SQLITE_OK;
	return SQLITE_DENY;
}

// The trusted fixtures need only DDL, inserts and foreign key checks.
// Do not permit a fixture to change the database or temporary-file policy.
static int fixture(void *ctx, int op, const char *table, const char *fn,
                   const char *db, const char *origin) {
	switch (op) {
	case SQLITE_ATTACH: case SQLITE_DETACH: case SQLITE_PRAGMA:
	case SQLITE_CREATE_VTABLE: case SQLITE_FUNCTION:
		return SQLITE_DENY;
	default:
		return SQLITE_OK;
	}
}

static int tick(void *ctx) { return --*(int *)ctx <= 0; }

static int setup(sqlite3 *db, const char *script, int *remaining) {
	if (sqlite3_exec(db, "PRAGMA temp_store=MEMORY; PRAGMA foreign_keys=ON;",
		NULL,NULL,NULL) != SQLITE_OK ||
		sqlite3_set_authorizer(db, fixture, NULL) != SQLITE_OK ||
		sqlite3_exec(db, script, NULL,NULL,NULL) != SQLITE_OK ||
		sqlite3_set_authorizer(db, NULL, NULL) != SQLITE_OK) return 0;
	sqlite3_limit(db, SQLITE_LIMIT_LENGTH, 65536);
	sqlite3_limit(db, SQLITE_LIMIT_COLUMN, 64);
	if (sqlite3_exec(db, "PRAGMA query_only=ON", NULL,NULL,NULL) != SQLITE_OK ||
		sqlite3_set_authorizer(db, authorize, NULL) != SQLITE_OK) return 0;
	*remaining = 2000;
	sqlite3_progress_handler(db, 1000, tick, remaining);
	return 1;
}
*/
import "C"

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"math"
	"os"
	"strconv"
	"strings"
	"unicode/utf16"
	"unicode/utf8"
	"unsafe"
)

const (
	queryError  = `{"error": "query"}`
	shapeError  = `{"error": "shape"}`
	stepsError  = `{"error": "steps"}`
	outputLimit = 4 << 20 // sandbox truncation threshold
)

func main() {
	if C.sqlite3_libversion_number() != 3046001 {
		os.Exit(125)
	}
	if err := run(); err != nil {
		os.Exit(125)
	}
}

func readFile(path string, limit int64) ([]byte, error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil || int64(len(data)) > limit || !utf8.Valid(data) {
		return nil, errors.New("invalid job file")
	}
	return data, nil
}

func run() error {
	answer, err := readFile("answer.sql", 256_000)
	if err != nil {
		return err
	}
	inputs, err := readFile("inputs", 10_000_000)
	if err != nil {
		return err
	}
	// Match Path.read_text universal newlines, including inside literals.
	sql := strings.ReplaceAll(strings.ReplaceAll(string(answer), "\r\n", "\n"), "\r", "\n")
	written := 0
	for len(inputs) > 0 {
		var line []byte
		line, inputs, _ = bytes.Cut(inputs, []byte{'\n'})
		var script *string
		if json.Unmarshal(line, &script) != nil || script == nil || strings.IndexByte(*script, 0) >= 0 {
			return errors.New("invalid fixture")
		}
		result, err := grade(*script, sql)
		if err != nil {
			return err
		}
		// Write at most one byte past the cap so the sandbox can still
		// distinguish an oversized answer from a malformed one.
		line = append(result, '\n')
		n, err := os.Stdout.Write(line[:min(len(line), outputLimit+1-written)])
		if err != nil {
			return err
		}
		written += n
		if written > outputLimit {
			break
		}
	}
	return nil
}

func grade(script, sql string) ([]byte, error) {
	name := C.CString(":memory:")
	defer C.free(unsafe.Pointer(name))
	remaining := (*C.int)(C.malloc(C.sizeof_int))
	defer C.free(unsafe.Pointer(remaining))
	var db *C.sqlite3
	rc := C.sqlite3_open_v2(name, &db, C.SQLITE_OPEN_READWRITE|C.SQLITE_OPEN_CREATE|C.SQLITE_OPEN_MEMORY|C.SQLITE_OPEN_PRIVATECACHE, nil)
	if db != nil {
		defer C.sqlite3_close(db)
	}
	setup := C.CString(script)
	defer C.free(unsafe.Pointer(setup))
	if rc != C.SQLITE_OK || C.setup(db, setup, remaining) == 0 {
		return nil, errors.New("database setup failed")
	}
	result := query(db, sql)
	if result == nil {
		return nil, errors.New("sqlite worker failure")
	}
	return result, nil
}

// sqlite3_prepare_v2 returns a tail after the first statement. Python's
// execute allows trailing whitespace and SQL comments but no second statement.
func trivia(s string) bool {
	for {
		s = strings.TrimLeft(s, " \t\n\r\f")
		switch {
		case strings.HasPrefix(s, "--"):
			_, s, _ = strings.Cut(s, "\n")
		case strings.HasPrefix(s, "/*"):
			_, s, _ = strings.Cut(s[2:], "*/")
		default:
			return s == ""
		}
	}
}

func sqliteError(rc C.int) []byte {
	switch rc {
	case C.SQLITE_INTERRUPT:
		return []byte(stepsError)
	case C.SQLITE_ERROR, C.SQLITE_AUTH, C.SQLITE_RANGE, C.SQLITE_TOOBIG, C.SQLITE_MISMATCH:
		return []byte(queryError)
	default:
		return nil
	}
}

func query(db *C.sqlite3, sql string) []byte {
	if strings.IndexByte(sql, 0) >= 0 {
		return []byte(queryError)
	}
	src := C.CString(sql)
	defer C.free(unsafe.Pointer(src))
	var stmt *C.sqlite3_stmt
	var tail *C.char
	rc := C.sqlite3_prepare_v2(db, src, -1, &stmt, &tail)
	if rc != C.SQLITE_OK {
		return sqliteError(rc)
	}
	if stmt == nil {
		return []byte(shapeError)
	}
	defer C.sqlite3_finalize(stmt)
	if !trivia(C.GoString(tail)) || C.sqlite3_bind_parameter_count(stmt) != 0 {
		return []byte(queryError)
	}
	rc = C.sqlite3_step(stmt)
	if rc != C.SQLITE_ROW && rc != C.SQLITE_DONE {
		return sqliteError(rc)
	}
	if C.sqlite3_column_count(stmt) != 4 {
		return []byte(shapeError)
	}
	out := []byte{'['}
	badShape := false
	for row := 0; rc == C.SQLITE_ROW; row++ {
		if row == 1024 {
			return []byte(shapeError)
		}
		if row > 0 {
			out = append(out, ',', ' ')
		}
		out = append(out, '[')
		for col := C.int(0); col < 4; col++ {
			if col > 0 {
				out = append(out, ',', ' ')
			}
			if len(out) > outputLimit {
				continue
			}
			switch C.sqlite3_column_type(stmt, col) {
			case C.SQLITE_INTEGER:
				out = strconv.AppendInt(out, int64(C.sqlite3_column_int64(stmt, col)), 10)
			case C.SQLITE_FLOAT:
				x := float64(C.sqlite3_column_double(stmt, col))
				if math.IsNaN(x) || math.IsInf(x, 0) {
					badShape = true
					continue
				}
				out = appendReal(out, x)
			case C.SQLITE_TEXT:
				p := C.sqlite3_column_text(stmt, col)
				if p == nil {
					return nil
				}
				s := C.GoStringN((*C.char)(unsafe.Pointer(p)), C.sqlite3_column_bytes(stmt, col))
				if !utf8.ValidString(s) {
					return []byte(queryError)
				}
				out = appendText(out, s)
			case C.SQLITE_NULL:
				out = append(out, "null"...)
			default: // sqlite BLOB is not JSON serializable
				badShape = true
			}
		}
		out = append(out, ']')
		rc = C.sqlite3_step(stmt)
	}
	if rc != C.SQLITE_DONE {
		return sqliteError(rc)
	}
	if badShape {
		return []byte(shapeError)
	}
	return append(out, ']')
}

// Preserve Python's integer/real distinction for the host's strict grader.
func appendReal(dst []byte, x float64) []byte {
	if a := math.Abs(x); a >= 1e16 || (a != 0 && a < 1e-4) {
		return strconv.AppendFloat(dst, x, 'e', -1, 64)
	}
	dst = strconv.AppendFloat(dst, x, 'f', -1, 64)
	if math.Trunc(x) == x {
		dst = append(dst, '.', '0')
	}
	return dst
}

// json.dumps uses ASCII escapes, including surrogate pairs. Keep byte counts
// stable for the output cap as well as preserving the decoded text.
func appendText(dst []byte, s string) []byte {
	const digits = "0123456789abcdef"
	unit := func(r rune) {
		dst = append(dst, '\\', 'u', digits[r>>12], digits[r>>8&15], digits[r>>4&15], digits[r&15])
	}
	dst = append(dst, '"')
	for _, r := range s {
		switch r {
		case '\\', '"':
			dst = append(dst, '\\', byte(r))
		case '\b':
			dst = append(dst, '\\', 'b')
		case '\t':
			dst = append(dst, '\\', 't')
		case '\n':
			dst = append(dst, '\\', 'n')
		case '\f':
			dst = append(dst, '\\', 'f')
		case '\r':
			dst = append(dst, '\\', 'r')
		default:
			switch {
			case r >= 32 && r < 127:
				dst = append(dst, byte(r))
			case r < 65536:
				unit(r)
			default:
				hi, lo := utf16.EncodeRune(r)
				unit(hi)
				unit(lo)
			}
		}
	}
	return append(dst, '"')
}

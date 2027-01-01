package routecheck

import (
	"io"
	"net/http"
	"strings"
	"testing"
)

type roundTrip func(*http.Request) (*http.Response, error)

func (f roundTrip) RoundTrip(req *http.Request) (*http.Response, error) { return f(req) }

const (
	row       = `{"id":"qwen/qwen4-35b-a3b","canonical_slug":"qwen/qwen4-35b-a3b-20261203","reasoning":{"supported_efforts":["low","high","xhigh"],"mandatory":true},"supported_parameters":["different"]}`
	ep        = `{"model_id":"qwen/qwen4-35b-a3b","provider_name":"Featherless","tag":"featherless/bf16","quantization":"bf16","context_length":1048576}`
	params    = `,"supported_parameters":["max_tokens","temperature","top_p","top_k","seed","reasoning"]`
	models    = `{"data":[{"id":"other"},` + row + `]}`
	endpoints = `{"data":{"id":"qwen/qwen4-35b-a3b","endpoints":[{"model_id":"other","context_length":"unknown"},` + ep + `]}}`
)

func TestCatalog(t *testing.T) {
	withParams := strings.Replace(endpoints, ep, strings.TrimSuffix(ep, "}")+params+"}", 1)
	for _, tc := range []struct {
		name, models, endpoints string
		want                    error
	}{
		{"complete", models, withParams, nil},
		{"legacy", models, endpoints, nil},
		{"no model", `{"data":[]}`, endpoints, errModel},
		{"duplicate model", strings.Replace(models, row, row+","+row, 1), endpoints, errModel},
		{"new revision", strings.Replace(models, "20261203", "20261204", 1), endpoints, errModel},
		{"missing low", strings.Replace(models, "low", "medium", 1), endpoints, errModel},
		{"missing high", strings.Replace(models, "high", "medium", 1), endpoints, errModel},
		{"no efforts", strings.Replace(models, "supported_efforts", "efforts", 1), endpoints, errModel},
		{"endpoint parent", models, strings.Replace(endpoints, "qwen/", "other/", 1), errRoute},
		{"endpoint model", models, strings.Replace(endpoints, ep, strings.Replace(ep, "qwen/", "other/", 1), 1), errRoute},
		{"duplicate endpoint", models, strings.Replace(endpoints, ep, ep+","+ep, 1), errRoute},
		{"tag", models, strings.Replace(endpoints, "featherless/bf16", "featherless", 1), errRoute},
		{"quantization", models, strings.Replace(endpoints, `"bf16"`, `"fp8"`, 1), errRoute},
		{"provider", models, strings.Replace(endpoints, "Featherless", "other", 1), errRoute},
		{"context type", models, strings.Replace(endpoints, "1048576", `"1048576"`, 1), errRoute},
		{"context low", models, strings.Replace(endpoints, "1048576", "511", 1), errRoute},
		{"context boundary", models, strings.Replace(endpoints, "1048576", "512", 1), nil},
		{"unsupported seed", models, strings.Replace(withParams, "seed", "other", 1), errParams},
		{"unsupported reasoning", models, strings.Replace(withParams, "reasoning", "other", 1), errParams},
		{"malformed parameters", models, strings.Replace(withParams, params, `,"supported_parameters":null`, 1), errParams},
		{"invalid JSON", models + " {}", endpoints, errCatalog},
		{"invalid endpoint JSON", models, "nonpublic error detail", errCatalog},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			err := check(t.Context(), roundTrip(func(req *http.Request) (*http.Response, error) {
				if req.Method != "GET" || req.Header.Get("Authorization") != "" || req.Header.Get("Cookie") != "" || req.Body != nil {
					t.Fatal("catalog request must be a public GET")
				}
				if _, ok := req.Context().Deadline(); !ok {
					t.Fatal("catalog timeout missing")
				}
				want, body := "https://openrouter.ai/api/v1/models", tc.models
				if calls == 1 {
					want += "/qwen/qwen4-35b-a3b/endpoints"
					body = tc.endpoints
				}
				if calls >= 2 || req.URL.String() != want {
					t.Fatal("unexpected catalog request")
				}
				calls++
				return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(body))}, nil
			}))
			if err != tc.want || (err == nil && calls != 2) || (err == errModel && calls != 1) {
				t.Fatalf("got %v in %d calls, want %v", err, calls, tc.want)
			}
		})
	}
}

func TestRejectRedirectAndHTTPFailure(t *testing.T) {
	for _, code := range []int{302, 403, 429, 500} {
		calls := 0
		err := check(t.Context(), roundTrip(func(req *http.Request) (*http.Response, error) {
			calls++
			return &http.Response{StatusCode: code, Header: http.Header{"Location": {"https://example.invalid/"}}, Body: io.NopCloser(strings.NewReader(models))}, nil
		}))
		if err != errCatalog || calls != 1 {
			t.Fatalf("status %d yielded %v after %d requests", code, err, calls)
		}
	}
}

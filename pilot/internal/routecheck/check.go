// Package routecheck validates the public catalog for the hosted pilot.
// A precision label is a provider claim, not verification of deployed weights.
package routecheck

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"slices"
	"time"
)

const (
	API          = "https://openrouter.ai/api/v1"
	Model        = "qwen/qwen4-35b-a3b"
	Canonical    = Model + "-20261203"
	Tag          = "featherless/bf16"
	Provider     = "Featherless"
	Quantization = "bf16"
)

var (
	errContext = errors.New("OpenRouter request exceeds available context or lacks a valid budget")
	errCatalog = errors.New("OpenRouter public catalog unavailable or invalid")
	errModel   = errors.New("OpenRouter pinned model or reasoning efforts unavailable")
	errRoute   = errors.New("OpenRouter pinned endpoint unavailable or ambiguous")
	errParams  = errors.New("OpenRouter endpoint does not advertise the required request parameters")
)

// Window is the pinned endpoint's advertised context in tokens.
type Window int

const framing = 1024 // reserve for server-side chat templates and control tokens

// Validate charges one token per byte of the entire serialized request, including
// escaped content, previous answers, revision instructions and tool schemas.
// Subtract from the window so a very large token allowance cannot wrap the sum.
func (w Window) Validate(body []byte) error {
	var request struct {
		Limit    int               `json:"max_tokens"`
		Messages []json.RawMessage `json:"messages"`
	}
	if json.Unmarshal(body, &request) != nil || len(request.Messages) == 0 ||
		request.Limit <= 0 || w <= framing || request.Limit > int(w)-framing ||
		len(body) > int(w)-framing-request.Limit {
		return errContext
	}
	return nil
}

// Check is the catalog-only inspection. Admission must also validate each body.
func Check(ctx context.Context) error {
	transport := &http.Transport{}
	defer transport.CloseIdleConnections()
	return check(ctx, transport)
}

func check(ctx context.Context, transport http.RoundTripper) error {
	window, err := lookup(ctx, transport)
	if err != nil {
		return err
	}
	// The catalog-only command has no request body. Require at least
	// the standard panel's completion allowance plus room for input.
	if window <= 24576+framing {
		return errRoute
	}
	return nil
}

// Lookup uses no credentials, redirects or proxy configuration. Recheck before
// each campaign and still require parameters and disable fallbacks on each POST.
func Lookup(ctx context.Context) (Window, error) {
	transport := &http.Transport{}
	defer transport.CloseIdleConnections()
	return lookup(ctx, transport)
}

func lookup(ctx context.Context, transport http.RoundTripper) (Window, error) {
	return Qwen.lookup(ctx, transport)
}
func (p Profile) Lookup(ctx context.Context) (Window, error) {
	transport := &http.Transport{}
	defer transport.CloseIdleConnections()
	return p.lookup(ctx, transport)
}
func (p Profile) lookup(ctx context.Context, transport http.RoundTripper) (Window, error) {
	if !p.IsNano() && p != Qwen && p != CoreWeave {
		return 0, errModel
	}
	client := &http.Client{
		Transport:     transport,
		Timeout:       15 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	var models struct {
		Data []struct {
			ID        string          `json:"id"`
			Canonical string          `json:"canonical_slug"`
			Reasoning json.RawMessage `json:"reasoning"`
		} `json:"data"`
	}
	if err := get(ctx, client, "/models", &models); err != nil {
		return 0, err
	}
	found := false
	for _, m := range models.Data {
		if m.ID != p.Model {
			continue
		}
		var r struct {
			Mandatory bool     `json:"mandatory"`
			Default   string   `json:"default_effort"`
			Efforts   []string `json:"supported_efforts"`
		}
		if found || m.Canonical != p.Canonical || json.Unmarshal(m.Reasoning, &r) != nil ||
			!slices.Contains(r.Efforts, "low") || !slices.Contains(r.Efforts, "high") {
			return 0, errModel
		}
		if p.IsNano() && (!r.Mandatory || r.Default != "high") {
			return 0, errModel
		}
		found = true
	}
	if !found {
		return 0, errModel
	}

	var routes struct {
		Data struct {
			ID        string `json:"id"`
			Endpoints []struct {
				ID            string          `json:"model_id"`
				Provider      string          `json:"provider_name"`
				Tag           string          `json:"tag"`
				Quantization  string          `json:"quantization"`
				Context       json.RawMessage `json:"context_length"`
				MaxCompletion json.RawMessage `json:"max_completion_tokens"`
				Parameters    json.RawMessage `json:"supported_parameters"`
			} `json:"endpoints"`
		} `json:"data"`
	}
	if err := get(ctx, client, "/models/"+p.Model+"/endpoints", &routes); err != nil {
		return 0, err
	}
	if routes.Data.ID != p.Model {
		return 0, errRoute
	}
	var window Window
	for _, ep := range routes.Data.Endpoints {
		if ep.ID != p.Model || ep.Provider != p.Provider || ep.Tag != p.Tag || ep.Quantization != p.Quantization {
			continue
		}
		if window != 0 || json.Unmarshal(ep.Context, &window) != nil || window <= framing {
			return 0, errRoute
		}
		// Model-level parameters are a union across providers. Only the
		// pinned endpoint's own listing can constrain its request controls.
		// Legacy responses omit the list. Require parameters on the wire.
		required := []string{"max_tokens", "temperature", "top_p", "top_k", "seed", "reasoning"}
		if p.IsNano() || p == CoreWeave {
			var limit int
			if ep.Parameters == nil || json.Unmarshal(ep.MaxCompletion, &limit) != nil || limit < 24576 {
				return 0, errParams
			}
			if p.IsNano() {
				required = []string{"max_tokens", "top_p", "seed", "reasoning"}
			}
			required = append(required, "tools", "tool_choice")
		}
		if ep.Parameters != nil {
			var params []string
			if json.Unmarshal(ep.Parameters, &params) != nil {
				return 0, errParams
			}
			for _, key := range required {
				if !slices.Contains(params, key) {
					return 0, errParams
				}
			}
		}
	}
	if window == 0 {
		return 0, errRoute
	}
	return window, nil
}

// Limit decompressed bytes and avoid including remote strings in errors.
func get(ctx context.Context, client *http.Client, path string, dst any) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, API+path, nil)
	if err != nil {
		return errCatalog
	}
	res, err := client.Do(req)
	if err != nil {
		return errCatalog
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return errCatalog
	}
	const limit = 16 << 20
	data, err := io.ReadAll(io.LimitReader(res.Body, limit+1))
	if err != nil || len(data) > limit || json.Unmarshal(data, dst) != nil {
		return errCatalog
	}
	return nil
}

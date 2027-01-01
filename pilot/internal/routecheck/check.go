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
	errCatalog = errors.New("OpenRouter public catalog unavailable or invalid")
	errModel   = errors.New("OpenRouter pinned model or reasoning efforts unavailable")
	errRoute   = errors.New("OpenRouter pinned BF16 endpoint unavailable or ambiguous")
	errParams  = errors.New("OpenRouter endpoint does not advertise the required request parameters")
)

// Check uses no credentials, redirects or proxy configuration. Recheck before
// each campaign and still require parameters and disable fallbacks on each POST.
func Check(ctx context.Context) error {
	transport := &http.Transport{}
	defer transport.CloseIdleConnections()
	return check(ctx, transport)
}

func check(ctx context.Context, transport http.RoundTripper) error {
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
		return err
	}
	found := false
	for _, m := range models.Data {
		if m.ID != Model {
			continue
		}
		var r struct {
			Efforts []string `json:"supported_efforts"`
		}
		if found || m.Canonical != Canonical || json.Unmarshal(m.Reasoning, &r) != nil ||
			!slices.Contains(r.Efforts, "low") || !slices.Contains(r.Efforts, "high") {
			return errModel
		}
		found = true
	}
	if !found {
		return errModel
	}

	var routes struct {
		Data struct {
			ID        string `json:"id"`
			Endpoints []struct {
				ID           string          `json:"model_id"`
				Provider     string          `json:"provider_name"`
				Tag          string          `json:"tag"`
				Quantization string          `json:"quantization"`
				Context      json.RawMessage `json:"context_length"`
				Parameters   json.RawMessage `json:"supported_parameters"`
			} `json:"endpoints"`
		} `json:"data"`
	}
	if err := get(ctx, client, "/models/"+Model+"/endpoints", &routes); err != nil {
		return err
	}
	if routes.Data.ID != Model {
		return errRoute
	}
	found = false
	for _, ep := range routes.Data.Endpoints {
		if ep.ID != Model || ep.Provider != Provider || ep.Tag != Tag || ep.Quantization != Quantization {
			continue
		}
		var size int
		if found || json.Unmarshal(ep.Context, &size) != nil || size < 512 {
			return errRoute
		}
		// Model-level parameters are a union across providers. Only the
		// pinned endpoint's own listing can constrain its request controls.
		// Legacy responses omit the list. Require parameters on the wire.
		if ep.Parameters != nil {
			var params []string
			if json.Unmarshal(ep.Parameters, &params) != nil {
				return errParams
			}
			for _, key := range []string{"max_tokens", "temperature", "top_p", "top_k", "seed", "reasoning"} {
				if !slices.Contains(params, key) {
					return errParams
				}
			}
		}
		found = true
	}
	if !found {
		return errRoute
	}
	return nil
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

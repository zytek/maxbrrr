package main

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"maxbrrr/pilot/internal/probes"
	"maxbrrr/pilot/internal/routecheck"
)

func TestNanoCampaignProfile(t *testing.T) {
	old := active
	t.Cleanup(func() { active = old })
	q := load("ledger")
	qwen := payload(q, 301, "low", 24576)
	if !strings.Contains(string(qwen), `"data_collection":"deny"`) {
		t.Fatal("Qwen privacy changed")
	}
	selectProfile([]string{"nano-default"})
	id := stageID() + "-campaign"
	if !strings.HasSuffix(id, "-nano-campaign") {
		t.Fatal(id)
	}
	checkBody := func(b []byte, seed int) {
		var obj map[string]any
		check(json.Unmarshal(b, &obj))
		for _, n := range []string{"temperature", "top_k", "reasoning", "reasoning_effort"} {
			if _, ok := obj[n]; ok {
				t.Fatalf("unexpected %s", n)
			}
		}
		provider := obj["provider"].(map[string]any)
		if obj["model"] != routecheck.Nano.Model || obj["seed"] != float64(seed) || obj["top_p"] != nil || provider["allow_fallbacks"] != false || provider["require_parameters"] != true || provider["data_collection"] != "allow" || string(encode(provider["only"])) != `["mistral/contributor"]` || provider["quantizations"] != nil {
			t.Fatal("wrong Nano routing")
		}
	}
	checkBody(payload(q, 301, "high", 24576), 301)
	q.Prior = "previous"
	checkBody(payload(q, 1301, "high", 24576), 1301)
	for _, p := range probes.Plans() {
		checkBody(p.BodyFor(active), p.Seed)
	}
	raw := "data: " + string(encode(map[string]any{"model": active.Canonical, "provider": active.Provider, "choices": []any{map[string]any{"index": 0, "delta": map[string]string{"content": "ok"}, "finish_reason": "stop"}}})) + "\n\ndata: [DONE]\n\n"
	if src, why := stream(strings.NewReader(raw), &attempt{}, time.Now()); src != "ok" || why != "" {
		t.Fatal(why)
	}
	if _, why := stream(strings.NewReader(strings.Replace(raw, "Mistral", "Featherless", 1)), &attempt{}, time.Now()); why != "identity" {
		t.Fatal("provider mismatch")
	}
	active = old
	selectProfile([]string{"review-run", id})
	if active != routecheck.Nano {
		t.Fatal("wrong replay")
	}
}

func TestCoreWeaveLowRoute(t *testing.T) {
	old := active
	t.Cleanup(func() { active = old })
	q := load("parser")
	original := string(payload(q, 301, "low", 24576))
	selectProfile([]string{"coreweave-low"})
	if string(payload(q, 301, "low", 24576)) != strings.Replace(original, "featherless/bf16", "coreweave/bf16", 1) {
		t.Fatal("request changed beyond provider")
	}
	for _, p := range probes.Plans() {
		if string(p.BodyFor(active)) != strings.Replace(string(p.Body()), "featherless/bf16", "coreweave/bf16", 1) {
			t.Fatal("probe changed beyond provider")
		}
	}
	id := stageID() + "-campaign"
	active = old
	selectProfile([]string{"review-run", id})
	if active != routecheck.CoreWeave || profileName("standard-low") != "qwen4-coreweave-low-v1" {
		t.Fatal("lost route")
	}
}

func TestNanoZDR(t *testing.T) {
	old := active
	t.Cleanup(func() { active = old })
	selectProfile([]string{"nano-zdr"})
	id := stageID() + "-campaign"
	q := load("ledger")
	body := string(payload(q, 301, "high", 24576))
	active = routecheck.Nano
	if strings.NewReplacer("mistral/contributor", "mistral/zdr", `"data_collection":"allow"`, `"data_collection":"deny"`).Replace(string(payload(q, 301, "high", 24576))) != body {
		t.Fatal("Nano parameters drifted")
	}
	selectProfile([]string{"review-run", id})
	if active != routecheck.NanoZDR || profileName("standard") != "nano-zdr-default-v2" {
		t.Fatal("wrong replay")
	}
}

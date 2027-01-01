package routecheck

// Profiles pin both the catalog revision and the single allowed endpoint.
// A profile is selected once before the runner starts any workers.
type Profile struct {
	Model, Canonical, Tag, Provider, Quantization string
}

var Qwen = Profile{Model, Canonical, Tag, Provider, Quantization}
var CoreWeave = Profile{Model, Canonical, "coreweave/bf16", "CoreWeave", Quantization}
var Nano = Profile{"mistralai/mistral-5-nano", "mistralai/mistral-5-nano-20261217", "mistral/contributor", "Mistral", "unknown"}

var NanoZDR = Profile{Nano.Model, Nano.Canonical, "mistral/zdr", Nano.Provider, Nano.Quantization}

func (p Profile) IsNano() bool { return p == Nano || p == NanoZDR }

// Apply sets only parameters the pinned deployment advertises. Nano has
// mandatory reasoning. Omit effort and top_p. The provider controls top_p via effort.
func (p Profile) Apply(body map[string]any, effort string) {
	opts := map[string]any{"only": []string{p.Tag}, "allow_fallbacks": false, "require_parameters": true}
	body["model"] = p.Model
	body["provider"] = opts
	switch p {
	case Qwen, CoreWeave:
		body["top_p"] = 0.95
		opts["quantizations"] = []string{p.Quantization}
		opts["data_collection"] = "deny"
		body["temperature"] = 1.0
		body["top_k"] = 20
		body["reasoning"] = map[string]string{"effort": effort}
	case NanoZDR:
		opts["data_collection"] = "deny"
	case Nano:
		opts["data_collection"] = "allow"
	default:
		panic("unsupported hosted profile")
	}
}

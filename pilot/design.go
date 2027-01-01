package main

import (
	"strings"
	"time"
)

// A series has the same task set, cap and effort in every block. The
// treatment is the requested number of simultaneous validation workers.
type design struct {
	Effort      string
	Orders      [][]int
	Names       []string
	First       int
	Limit       int
	RequestTime time.Duration
	Budget      time.Duration
}

func isPanel(mode string) bool {
	switch mode {
	case "standard", "standard5", "standard-low", "standard5-low", "challenge", "challenge5", "challenge-low", "challenge5-low":
		return true
	}
	return false
}

func schedule(mode string) design {
	d := design{Effort: "high", Orders: [][]int{{1, 2, 4}, {2, 4, 1}, {4, 1, 2}}, Names: panel, First: 201, Limit: 24576, Budget: 3 * time.Hour, RequestTime: 270 * time.Second}
	switch mode {
	case "core":
	case "challenge", "challenge-low", "challenge5", "challenge5-low", "standard", "standard-low", "standard5", "standard5-low":
		d.Names = []string{"repair", "packing", "envelope", "algorithm", "parser", "simulation", "ledger", "lineage"}
		if strings.HasPrefix(mode, "standard") {
			d.Names = []string{"repair", "packing", "parser", "simulation", "ledger", "lineage"}
		}
		d.First = 301
		if strings.HasSuffix(mode, "-low") {
			d.Effort = "low"
			d.Orders = [][]int{{4, 2, 1}, {1, 4, 2}, {2, 1, 4}}
		}
		if strings.HasSuffix(strings.TrimSuffix(mode, "-low"), "5") {
			if d.Effort == "low" {
				d.Orders = append(d.Orders, []int{1, 2, 4}, []int{2, 4, 1})
			} else {
				d.Orders = append(d.Orders, []int{4, 2, 1}, []int{1, 4, 2})
			}
		}
	case "smoke", "screen", "screen-low":
		if mode == "screen-low" {
			d.Effort = "low"
		}
		d.RequestTime = 90 * time.Second
		d.First = 198
		d.Limit = 12288
		d.Orders = [][]int{{1}, {1}, {1}}
		d.Budget = 20 * time.Minute
		d.Names = panel[:4]
		if mode == "smoke" {
			d.Names = d.Names[:1]
		}
	case "low", "lowrest", "lowall":
		d.Effort = "low"
		d.Orders = [][]int{{4, 2, 1}, {1, 4, 2}, {2, 1, 4}}
		if mode == "low" {
			d.Orders = d.Orders[:1]
		}
		if mode == "lowrest" {
			d.First = 202
			d.Orders = d.Orders[1:]
		}
	default:
		panic("unknown series")
	}
	return d
}
func seriesMode(root string) string {
	for _, mode := range []string{"standard5-low", "standard5", "standard-low", "standard", "challenge5-low", "challenge5", "challenge-low", "challenge", "screen-low", "screen", "smoke", "core", "low", "lowrest", "lowall"} {
		if strings.HasSuffix(root, "-"+mode) {
			return mode
		}
	}
	panic("unsupported run ID")
}

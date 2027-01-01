package main

import (
	"strings"
	"time"
)

// A series has the same task set, cap and effort in every block. The
// treatment is the requested number of simultaneous validation workers.
type design struct {
	Effort string
	Orders [][]int
	Names  []string
	First  int
	Limit  int
	Budget time.Duration
}

func schedule(mode string) design {
	d := design{Effort: "high", Orders: [][]int{{1, 2, 4}, {2, 4, 1}, {4, 1, 2}}, Names: panel, First: 201, Limit: 24576, Budget: 3 * time.Hour}
	switch mode {
	case "core":
	case "challenge", "challenge-low":
		d.Names = []string{"repair", "packing", "envelope", "algorithm", "parser", "simulation", "ledger", "lineage"}
		d.First = 301
		if mode == "challenge-low" {
			d.Effort = "low"
			d.Orders = [][]int{{4, 2, 1}, {1, 4, 2}, {2, 1, 4}}
		}
	case "smoke", "screen":
		d.First = 200
		d.Limit = 12288
		d.Orders = [][]int{{1}}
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
	for _, mode := range []string{"challenge-low", "challenge", "screen", "core", "low", "lowrest", "lowall"} {
		if strings.HasSuffix(root, "-"+mode) {
			return mode
		}
	}
	panic("unsupported run ID")
}

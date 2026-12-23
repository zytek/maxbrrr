package pipeline

import (
	"context"
	"testing"
)

func TestForward(t *testing.T) {
	in, out := make(chan int, 3), make(chan int, 3)
	for _, n := range []int{1, 5, 1} {
		in <- n
	}
	close(in)
	if err := Forward(context.Background(), in, out); err != nil {
		t.Fatal(err)
	}
	for _, want := range []int{1, 5, 1} {
		if got, ok := <-out; !ok || got != want {
			t.Fatalf("got %d, open %v, want %d", got, ok, want)
		}
	}
	if _, ok := <-out; ok {
		t.Fatal("expected closed output")
	}
}

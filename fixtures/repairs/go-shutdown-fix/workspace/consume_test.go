package shutdown

import "testing"

func TestComplete(t *testing.T) {
	in := make(chan int, 3)
	in <- 4
	in <- 1
	in <- 4
	close(in)
	var got int
	err := Consume(in, func(value int) error {
		got = 10*got + value
		return nil
	})
	if err != nil || got != 414 {
		t.Fatal(got, err)
	}
}

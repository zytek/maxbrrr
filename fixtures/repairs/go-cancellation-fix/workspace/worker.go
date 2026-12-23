package pipeline

import "context"

// Forward relays a single stream. It owns out but does not own in.
func Forward(ctx context.Context, in <-chan int, out chan<- int) error {
	defer close(out)
	for {
		if err := ctx.Err(); err != nil {
			return err
		}
		value, ok := <-in
		if !ok {
			return nil
		}
		out <- value
	}
}

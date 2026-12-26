package shutdown

func Consume(in <-chan int, sink func(int) error) error {
	for n := range in {
		if err := sink(n); err != nil {
			return err
		}
	}
	return nil
}

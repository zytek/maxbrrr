Replay a fair print spooler with expiring leases. Each request starts empty and has an integer ttl (1 to 1000) and an array events (0 to 2000). Process events in given order. Each has an integer at (0 to 1000000, nondecreasing) and a string op. Return an array with one result per event, including failed operations. Times are logical ticks. Input tokens range from -10000 to 10000.

Job IDs and team names are case-sensitive strings of 1 to 32 UTF-8 bytes
each after JSON decoding. All strings contain valid Unicode scalar values.
Compare them exactly, without normalization. Each compact input line fits in
1 MiB. One invocation receives at most 32 requests and 10000 events in total,
with at most 5 MiB of input including newlines. Compact results using Go's
standard JSON encoder fit in 512 KiB per line and 3 MiB in total, including
escaping and newlines. The worker caps total stdout at 4 MiB.

Keep a FIFO of ready jobs for each team and one FIFO of teams with ready jobs. To enqueue a job, append it to its team's queue. If the queue had been empty, append the team to the team FIFO. A leased job is no longer ready. A team may hold multiple leases.

Before **every** event, expire all active leases with deadline <= at. Enqueue the expired jobs on their original teams, in increasing order of deadline, breaking ties by increasing lease token. Use the same enqueue rule as for new jobs. Expiry itself emits no result.

* push has nonempty string id and team. On the first push for this job id, enqueue it and return true. Every later push of that id returns false without changing anything, even for a different team or after completion.
* take returns null if no jobs are ready. Otherwise remove the front team, lease its oldest ready job and put the team at the back only if it still has ready jobs. Return {"id":jobID,"token":token}. Successful takes across all teams receive consecutive integer tokens from 1. Each lease expires at at + ttl.
* finish has an integer token. If active, permanently complete its job, remove the lease and return true. Otherwise return false.
* retry also has an integer token. If active, remove the lease, immediately enqueue its job on its original team and return true. Otherwise return false.

Example input

    {"ttl":2,"events":[{"at":0,"op":"push","id":"a","team":"red"},{"at":0,"op":"take"},{"at":2,"op":"finish","token":1},{"at":3,"op":"take"}]}

Example output

    [true,{"id":"a","token":1},false,{"id":"a","token":2}]

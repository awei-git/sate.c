# Moving the queue workers without dropping a job

Moving the queue workers without dropping a job

We moved the queue workers to new hosts over two evenings. Each worker drained its lease, stopped
taking new work, and exited; the new host picked the lease up on its next poll.

TODO: add the drain-time graph here

The only job that ran twice was idempotent, so the second run was a read.

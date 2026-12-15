# Make the job safe to run twice

A scheduled job will eventually run twice: a host restarts mid-run, a timer fires late, someone
retries by hand. The only question is whether the second run does damage.

## The rule we use

Every job writes its result under a key derived from its inputs, opens the file exclusively, and
treats "already exists with the same bytes" as success. A second run becomes a read.

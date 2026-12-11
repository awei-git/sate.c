# Checkpoints
A checkpoint lets a database recover after a crash without replaying the whole log.
Without checkpoints, crash recovery would replay the log from the beginning.

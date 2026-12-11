# Write-ahead logging
A database that uses write-ahead logging records each change in a log before it changes the data files.
After a crash, the database replays the log to recover changes that never reached the data files.

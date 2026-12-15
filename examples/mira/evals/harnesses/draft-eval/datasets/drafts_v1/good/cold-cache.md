# Why the first build of the week is slow

Our build cache is keyed on the toolchain digest. The toolchain image is rebuilt every Sunday
night, so on Monday morning every key is new and the first build of each project starts cold.

## The fix

We pin the toolchain digest in the lockfile and roll it forward in a reviewed change, so the cache
survives the weekly rebuild unless the toolchain actually changed.

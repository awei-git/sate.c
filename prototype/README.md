# satec

The engine of [SATE.C](https://github.com/awei-git/sate.c): it builds a system from one project
package, runs it from its project file, replays recorded model calls offline, and runs the
lifecycle (Create, Act ⇄ Eval, Output, Deliver, Improve, Adopt change) that every agent in a
system shares.

```bash
git clone https://github.com/awei-git/sate.c && cd sate.c
pip install ./prototype
satec --version
satec contrast
```

`build` and `contrast` read the project-file template and the examples from the checkout, so run
them inside it (or set `SATEC_HOME` to its root). The specification, the examples, the
quickstart and the tests are in the repository; see its README.

MIT license.

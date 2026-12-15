"""The engine: the lifecycle and the guarantees, and nothing else.

It reads no package, knows no file layout and has no command line. Everything else in `satec`
calls in; tests/test_engine_boundary.py keeps the engine from calling out.
"""

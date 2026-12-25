id -un; python3 --version; /usr/bin/python3 --version; command -v bwrap && bwrap --version
/usr/bin/python3 -m venv .venv && .venv/bin/pip -q install pyyaml
echo "== engine's own probe"; bwrap --ro-bind / / true; echo "exit $?"
echo "== with a process space"; bwrap --unshare-pid --unshare-ipc --ro-bind / / --dev /dev --proc /proc true; echo "exit $?"
echo "== with no network"; bwrap --unshare-net --ro-bind / / true; echo "exit $?"
echo "== demo"; .venv/bin/python tools/demo.py --keep /tmp/kept; code=$?; echo "DEMO EXIT $code"
[ $code = 0 ] || cat $(find /tmp/kept/state -name '*.jsonl' | head -20) | cut -c1-1500 | tail -40
exit $code

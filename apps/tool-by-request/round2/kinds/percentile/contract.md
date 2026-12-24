The tool `lines.percentile`: one file, tools/lines_percentile.py, Python 3, standard library only.

    python3 tools/lines_percentile.py <path> <field> <p>

It is started in the folder the state lies in; <path> is relative to it.

The file <path> is UTF-8 text with one JSON object a line; lines end in LF or CRLF. An empty line, or one
of spaces only, is no line, but it counts when lines are numbered. <field> names a member of the object;
with dots in it, a member of a member: request.ms is the member ms of the object that is the member request.
<p> is digits with an optional decimal part (50, 99.9), more than 0 and at most 100.

For each object the value of <field> is
- skipped, if a member on the way is absent, or is null, or is not an object where one is needed;
- taken, if it is a JSON number;
- a bad value, if it is anything else: text, true, false, a list, an object.
NaN and Infinity are not JSON, so a line that has one is no JSON object.

The result is the percentile by nearest rank: of n values taken, in ascending order, the one at place
p / 100 * n, rounded up to a whole number, counted from 1. This is worked out exactly, never with floats.

- Print one JSON object and nothing else, {"count": <n>, "skipped": <objects skipped>, "value": "<the value>"},
  and exit 0. The value is text, exactly as the number is written in the file. If equal numbers
  are written in different ways (2 and 2.0), it is the way of the one that comes first in the file.
  If n is 0, "value" is null.
- Not three arguments, or a <p> other than said above: print {"error": "usage"} and exit 2.
- <path> is not there, or is not a regular file: print {"error": "missing", "what": "<path as given>"} and exit 2.
- A line that is no JSON object: print {"error": "not an object", "what": <its number, counted from 1>} and exit 2.
- A bad value: print {"error": "not a number", "what": <the number of its line, counted from 1>} and exit 2.
Of the last two, the one on the earliest line is printed.

Its entry in tooluse.yaml, to be copied as it is:

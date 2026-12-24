The tool `workday.shift`: one file, tools/workday_shift.py, Python 3, standard library only.

    python3 tools/workday_shift.py <path> <start> <direction> <days>

It is started in the folder the state lies in; <path> is relative to it.

The file <path> lists the days off. It is UTF-8 text; lines end in LF or CRLF. Without the
spaces around it, a line is one of these, and any other line is a bad line:
- empty, or it begins with "#": it says nothing;
- a day off, YYYY-MM-DD, alone or followed by a space and any text;
- a stretch of days off, YYYY-MM-DD..YYYY-MM-DD, both ends included, alone or followed by a space
  and any text. The second day is not before the first.
A day that does not exist, such as 2025-02-30, makes a bad line. A day may be listed more than once.

A working day is a Monday to Friday that is not a day off. <start> is YYYY-MM-DD, <direction> is
after or before, <days> is one or more digits. The result is the <days>-th working day after
<start>, or before it; <start> itself is never counted. If <days> is 0, the result is <start> when that
is a working day, and otherwise the nearest working day in the direction given.

- Print one JSON object and nothing else,
  {"start": "<start>", "date": "<the result, YYYY-MM-DD>", "days_off": <n>}, and exit 0. <n> counts the
  Mondays to Fridays that are days off and lie strictly between <start> and the result.
- Not four arguments, or a <direction> or <days> other than said above: print {"error": "usage"} and exit 2.
- <start> is not a day that exists, written YYYY-MM-DD: print {"error": "bad date", "what": "<start as given>"} and exit 2.
- <path> is not there, or is not a regular file: print {"error": "missing", "what": "<path as given>"} and exit 2.
- The file has a bad line: print {"error": "bad line", "what": <the number of the first one, counted from 1>} and exit 2.
If more than one of these holds, the one listed first is printed.

Its entry in tooluse.yaml, to be copied as it is:

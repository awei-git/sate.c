The tool `ledgers.compare`: one file, tools/ledgers_compare.py, Python 3, standard library only.

    python3 tools/ledgers_compare.py <left> <right>

It is started in the folder the state lies in; <left> and <right> are paths relative to it.

Each file is a table: UTF-8 text, with or without a byte order mark, fields separated by commas and
possibly quoted with double quotes, in which case they may hold commas, line breaks and doubled quotes.
Lines end in LF or CRLF. The first record is the header; an empty line is no record. The header has the
columns id and amount, in any place and among others, which are ignored.

An id is taken without the spaces around it. An amount, without the spaces around it, is digits
with an optional sign in front and an optional decimal part of one or two digits (12, -3.4, +7.05); an
empty one, or one that is anything else, is a bad amount. An id may have several records in one file: its
amount in that file is their sum. All sums are exact, never floats.

- Print one JSON object and nothing else, and exit 0. Its keys:
  "agree": how many ids are in both files with the same amount;
  "only_left", "only_right": the lists of the ids that are in one file only;
  "differ": a list with {"id": "<id>", "left": "<amount>", "right": "<amount>"} for each id that is in both
  files with different amounts;
  "difference": the sum of all amounts of <left> less the sum of all amounts of <right>.
  The three lists are in ascending order of the id, compared as text, character by character. Every amount
  printed is text with exactly two decimals and a minus sign if it is below zero ("0.00", "-3.40", "1200.00").
- Not two arguments: print {"error": "usage"} and exit 2.
- A path that is not there, or is not a regular file: print {"error": "missing", "what": "<path as given>"} and exit 2.
- A header without id or without amount: print {"error": "no column", "what": "<path as given>"} and exit 2.
- A bad amount: print {"error": "bad amount", "what": "<the first one in the file, as it stands in the table>"} and exit 2.
<left> is looked at first, for all of these, and then <right>.

Its entry in tooluse.yaml, to be copied as it is:

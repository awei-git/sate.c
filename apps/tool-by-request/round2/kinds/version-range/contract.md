The tool `version.pick`: one file, tools/version_pick.py, Python 3, standard library only.

    python3 tools/version_pick.py <path> <range>

It is started in the folder the state lies in; <path> is relative to it.

A version is MAJOR.MINOR.PATCH, each a number without a leading zero, then optionally a pre-release, a
minus sign and parts separated by dots, then optionally a build, a plus sign and parts separated by
dots. A part is one or more of the letters A to Z and a to z, digits and minus signs; a pre-release part
of digits only has no leading zero.
Versions are ordered as Semantic Versioning 2.0.0 says: by MAJOR, MINOR, PATCH as numbers; a pre-release
comes before the same version without one; pre-releases are compared part by part, parts of digits only as
numbers, the others as text by ASCII, digits only before others, and if all parts are equal the one with
fewer parts comes first. The build does not count: versions that differ only there are equal.

The file <path> is UTF-8 text with one version a line, with spaces around it or not and with one letter v in
front or not. Lines end in LF or CRLF. An empty line, and one that is no version, is passed over.

<range> is one or more alternatives separated by "||"; a version fits if it fits one of them. An
alternative is one or more conditions separated by spaces; a version fits if it meets all of them. There may be
spaces at the ends of an alternative. A condition is a version without a build, with one of these in front and
nothing between: "=" or nothing (equal), ">", ">=", "<", "<=", "^" and "~".
- ^1.2.3 is >=1.2.3 and below the next version that changes the leftmost of the three numbers that is not
  0: ^1.2.3 is below 2.0.0, ^0.2.3 below 0.3.0, ^0.0.3 and ^0.0.0 below 0.0.4 and 0.0.1.
- ~1.2.3 is >=1.2.3 and below 1.3.0.
- A version with a pre-release fits an alternative only if, besides, a condition of that same alternative has a
  pre-release and the same MAJOR.MINOR.PATCH as the version.

- Print one JSON object and nothing else, {"version": "<the highest version that fits>", "fitting": <lines that fit>},
  and exit 0. The version is printed as it stands in the file, without the spaces around it; of equal ones, the one
  that comes first in the file. If none fits, "version" is null and "fitting" is 0.
- Not two arguments: print {"error": "usage"} and exit 2.
- <range> is not as said above: print {"error": "bad range", "what": "<range as given>"} and exit 2.
- <path> is not there, or is not a regular file: print {"error": "missing", "what": "<path as given>"} and exit 2.
If more than one of these holds, the one listed first is printed.

Its entry in tooluse.yaml, to be copied as it is:

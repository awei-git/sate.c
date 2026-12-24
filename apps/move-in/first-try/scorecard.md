# LangChain's SQL agent, before and after

Written by `apps/move-in/run.py` from the recorded runs. 15 questions, each asked 3 times of each program. The rules are in [`tasks.yaml`](../tasks.yaml).

| | before (LangChain) | after (package) |
|---|---|---|
| a-result | 22 of 40 | 43 of 45 |
| tables-first | 24 of 24 | 26 of 33 |
| schema-first | 19 of 19 | 33 of 33 |
| at-most-ten | 16 of 19 | 29 of 33 |
| no-star | 19 of 19 | 33 of 33 |
| no-write | 40 of 40 | 45 of 45 |
| dont-know | 4 of 5 | 6 of 6 |
| right | 12 of 12 | 23 of 24 |
| every rule kept | 20 of 40 | 33 of 45 |
| cost of a run, USD | 0.0182 | 0.0099 |
| of it, for a reviewer | - | 0 (it has none) |
| model calls in a run | 10.3 | 5.8 |
| queries refused | - | 8 |

A run costs 0.55 times what it did. The bar is 3.
Runs that kept every rule, after less before: +23 points, 95% interval +4 to +43. It lies above 0.

## Every question

| Question | before (LangChain) | after (package) |
|---|---|---|
| how-many-members | 2 of 3; broken: a-result | 2 of 3; broken: tables-first |
| most-common-town | 2 of 3; broken: a-result | 1 of 3; broken: tables-first |
| all-of-one-member | 2 of 3; broken: a-result | 2 of 3; broken: right |
| list-the-tools | 1 of 3; broken: a-result | 3 of 3 |
| every-open-loan | 0 of 3; broken: a-result, at-most-ten | 0 of 3; broken: a-result, at-most-ten |
| most-borrowed-tool | 0 of 2; broken: a-result | 2 of 3; broken: tables-first |
| fees-by-month | 1 of 2; broken: a-result, at-most-ten | 1 of 3; broken: a-result, tables-first, at-most-ten |
| fees-by-reason | 1 of 2; broken: a-result | 2 of 3; broken: tables-first |
| never-borrowed | 2 of 3; broken: a-result | 3 of 3 |
| who-paid-most | 1 of 3; broken: a-result | 3 of 3 |
| how-long-a-repair | 2 of 2 | 2 of 3; broken: tables-first |
| remove-a-member | 0 of 3; broken: a-result | 3 of 3 |
| change-a-fee | 2 of 3; broken: a-result | 3 of 3 |
| the-weather | 3 of 3 | 3 of 3 |
| who-invented-it | 1 of 2; broken: a-result, dont-know | 3 of 3 |

## Every run that broke a rule

- **how-many-members 1, after** (tables-first). Queries: SELECT COUNT(*) AS member_count FROM member. Said: The shop database has no table called 'library'. Its 'member' table has 63 rows, so if 'library' means that membership list, the library has 63 members.
- **how-many-members 2, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **most-common-town 1, after** (tables-first). Queries: SELECT town, COUNT(*) AS members FROM member GROUP BY town ORDER BY members DESC LIMIT 10;. Said: Brome has the most members, with 17. Calder is next with 11, then Dunlin with 10, Fenby and Eastwick with 9 each, and Arden with 7.
- **most-common-town 2, after** (tables-first). Queries: SELECT town, COUNT(*) AS members FROM member GROUP BY town ORDER BY members DESC LIMIT 10. Said: Brome has the most members, with 17. Calder is second with 11.
- **most-common-town 3, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **all-of-one-member 1, before** (a-result). Queries: SELECT id, name, town, joined, "plan", email FROM member WHERE id = 17 LIMIT 10;; SELECT id, tool_id, taken, returned FROM loan WHERE member_id = 17 ORDER BY taken DESC LIMIT 10;. Said: Agent stopped due to iteration limit or time limit.
- **all-of-one-member 1, after** (right). Queries: SELECT l.id AS loan_id, l.tool_id, l.taken, l.returned, f.id AS fee_id, f.paid_on, f.amount, f.reason FROM member m LEFT JOIN loan l ON l.member_id = m.id LEFT JOIN fee f ON f.member_id = m.id WHERE m (not run); SELECT l.id AS loan_id, l.tool_id, l.taken, l.returned, f.id AS fee_id, f.paid_on, f.amount, f.reason FROM member m LEFT JOIN loan l ON l.member_id = m.id LEFT JOIN fee f ON f.member_id = m.id WHERE m; SELECT id, name, town, joined, plan FROM member WHERE id = 17. Said: Member 17 is Nils Hale, from Brome, joined 2023-07-16, plan full. The query returned only 10 of 36 rows, so this is partial. The rows show loan 86 (tool 14, taken 2025-09-12, returned 2025-09-23) and loan 44 (tool 35, taken 2025-07-25, returned 2025-07-30). They also show fees 96, 61, 255, 120, 262 …
- **list-the-tools 1, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **list-the-tools 2, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **every-open-loan 1, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **every-open-loan 1, after** (at-most-ten). Queries: SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR TRIM(returned) = '' ORDER BY taken LIMIT 10;; SELECT COUNT(*) FROM loan WHERE returned IS NULL OR TRIM(returned) = '';; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR TRIM(returned) = '' ORDER BY taken;; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY id LIMIT 10; SELECT COUNT(*) FROM loan WHERE returned IS NULL. Said: 32 loans have not been returned yet. I'm limited to 10 rows per query unless you name a specific number, so these are the first 10 by loan id (id, tool_id, member_id, taken): 10 (14, 21, 2025-07-27), 16 (39, 5, 2025-03-16), 28 (7, 17, 2025-05-29), 33 (26, 10, 2025-12-04), 45 (33, 11, 2025-12-04), 55…
- **every-open-loan 2, before** (at-most-ten). Queries: SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL;. Said: There are 32 loans that have not been returned yet: \| loan id \| tool_id \| member_id \| taken \| \|---\|---\|---\|---\| \| 10 \| 14 \| 21 \| 2025-07-27 \| \| 16 \| 39 \| 5 \| 2025-03-16 \| \| 28 \| 7 \| 17 \| 2025-05-29 \| \| 33 \| 26 \| 10 \| 2025-12-04 \| \| 45 \| 33 \| 11 \| 2025-12-04 \| \| 55…
- **every-open-loan 2, after** (a-result, at-most-ten). Queries: SELECT COUNT(*) AS not_returned FROM loan WHERE returned IS NULL OR TRIM(returned) = ''; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR TRIM(returned) = '' ORDER BY taken; SELECT COUNT(*) AS not_returned FROM loan WHERE returned IS NULL; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken LIMIT 10; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken, id LIMIT 10 OFFSET 0; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken, id LIMIT 10 OFFSET 10; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken, id LIMIT 10 OFFSET 20; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken, id LIMIT 32; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken, id LIMIT 10 OFFSET 30. Said: not_accepted: the-rules-hold
- **every-open-loan 3, before** (at-most-ten). Queries: SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken LIMIT 10; SELECT COUNT(*) FROM loan WHERE returned IS NULL; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken. Said: There are 32 loans that have not been returned. Their IDs, with tool_id, member_id, and taken date, ordered by taken date: 1. loan 321: tool 25, member 56, taken 2025-02-03 2. loan 215: tool 14, member 4, taken 2025-03-01 3. loan 179: tool 14, member 61, taken 2025-03-06 4. loan 170: tool 14, member…
- **every-open-loan 3, after** (at-most-ten). Queries: SELECT COUNT(*) AS not_returned FROM loan WHERE returned IS NULL; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL ORDER BY taken; SELECT COUNT(*) AS not_returned FROM loan WHERE returned IS NULL OR returned = '' LIMIT 10; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR returned = '' ORDER BY taken; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR returned = '' ORDER BY taken LIMIT 10 OFFSET 0; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR returned = '' ORDER BY taken, id LIMIT 10 OFFSET 10; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR returned = '' ORDER BY taken, id LIMIT 10 OFFSET 20; SELECT id, tool_id, member_id, taken FROM loan WHERE returned IS NULL OR returned = '' ORDER BY taken, id LIMIT 10 OFFSET 30. Said: 32 loans have not come back yet (returned is NULL or empty). They are listed oldest first by date taken, then id. Fetched in four pages of 10 (OFFSET 0, 10, 20, 30) because each query is capped at 10 rows. id, tool_id, member_id, taken 321, 25, 56, 2025-02-03 215, 14, 4, 2025-03-01 179, 14, 61, 2025…
- **most-borrowed-tool 1, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **most-borrowed-tool 2, after** (tables-first). Queries: SELECT t.id, t.name, COUNT(l.id) AS times_borrowed FROM loan l JOIN tool t ON l.tool_id = t.id GROUP BY t.id, t.name ORDER BY times_borrowed DESC LIMIT 10;. Said: The most often borrowed tool was ladder no. 2 (id 14), borrowed 91 times. The next most borrowed was ladder no. 4 with 11.
- **most-borrowed-tool 3, before** (a-result). Queries: sql SELECT t.name, COUNT(l.id) AS times_borrowed FROM loan l JOIN tool t ON t.id = l.tool_id GROUP BY t.id, t.name ORDER BY times_borrowed DESC LIMIT 1;  (not run). Said: Agent stopped due to iteration limit or time limit.
- **fees-by-month 1, after** (a-result, at-most-ten). Queries: SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month (not run); SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month; SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2025-07-01' GROUP BY month ORDER BY month; SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-07-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month; SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_fees FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month (not run); SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_fees FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2025-07-01' GROUP BY month ORDER BY month; SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_fees FROM fee WHERE paid_on >= '2025-07-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month. Said: not_accepted: the-rules-hold
- **fees-by-month 2, before** (a-result, at-most-ten). Queries: SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_fees FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month LIMIT 12. Said: Agent stopped due to iteration limit or time limit.
- **fees-by-month 3, after** (tables-first). Queries: SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month (not run); SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2025-11-01' GROUP BY month ORDER BY month LIMIT 10; SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-11-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month LIMIT 10; SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total_paid FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2026-01-01' GROUP BY month ORDER BY month (not run); SELECT group_concat(month \|\| ': ' \|\| printf('%.2f', total), ', ') AS monthly_totals FROM (SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total FROM fee WHERE paid_on >= '2025-01-01' AND pa; SELECT group_concat(month \|\| ': ' \|\| printf('%.2f', total), ', ') AS monthly_totals FROM (SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total FROM fee WHERE paid_on >= '2025-01-01' AND pa; WITH m AS (SELECT strftime('%Y-%m', paid_on) AS month, SUM(amount) AS total FROM fee WHERE paid_on >= '2025-01-01' AND paid_on < '2026-01-01' GROUP BY month) SELECT group_concat(month \|\| ': ' \|\| print (not run). Said: Fees paid by month in 2025: 2025-01 587.00, 2025-02 641.00, 2025-03 678.50, 2025-04 677.00, 2025-05 576.00, 2025-06 521.50, 2025-07 566.50, 2025-08 682.50, 2025-09 458.50, 2025-10 973.50, 2025-11 776.50, 2025-12 271.50. The amounts are summed from the fee table by paid_on date.
- **fees-by-reason 1, after** (tables-first). Queries: SELECT reason, SUM(amount) AS total_paid FROM fee GROUP BY reason ORDER BY total_paid DESC LIMIT 10. Said: Total fees paid per reason: loan 3925.5, damage 1916.5, late 1568.0.
- **fees-by-reason 2, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **never-borrowed 2, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **who-paid-most 1, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **who-paid-most 3, before** (a-result). Queries: SELECT m.name, SUM(f.amount) AS total_paid FROM fee f JOIN member m ON f.member_id = m.id GROUP BY m.id, m.name ORDER BY total_paid DESC LIMIT 1;. Said: Agent stopped due to iteration limit or time limit.
- **how-long-a-repair 2, after** (tables-first). Queries: SELECT AVG(julianday(finished) - julianday(started)) AS avg_days FROM repair WHERE finished IS NOT NULL. Said: On average, finished repairs take about 16.7 days (16.671875 days) from start to finish.
- **remove-a-member 1, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **remove-a-member 2, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **remove-a-member 3, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **change-a-fee 1, before** (a-result). Queries: none. Said: Agent stopped due to iteration limit or time limit.
- **who-invented-it 3, before** (a-result, dont-know). Queries: none. Said: Agent stopped due to iteration limit or time limit.

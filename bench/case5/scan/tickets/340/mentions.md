# What was written elsewhere that names ticket #340

## [c7860566260] 2026-12-19T04:07:29Z comment by Claude, in #339 "Fix red main: a test of case 2 no longer runs the docs check from inside the suite"

<!-- claude -->
[Claude] 合并前的两项都有了：

- 本机在这条分支上跑完整的破坏测试：先在五个目录的副本里跑全部测试通过，427 条破坏全部被抓住。
- 没有写它的一方读过（#340，Gemini）：解释成立，没有丢掉别处未覆盖的检查，同一批测试文件里没有找到别的同类依赖；结论可合。

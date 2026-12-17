---
description: 开一个只做单个需求的会话：读该切片的状态卡后接着做
argument-hint: <切片编号> [这次要做什么]
---

这个会话只做切片 $1，按 `docs/architecture/agent-collaboration.md` §8.1、§8.2 工作。

先读：`docs/slices/$1/tasks.md`（先看顶部状态卡）、同目录的 `spec.md`，以及任务单点名的章节。不要通读 SPEC 和 `docs/`。切片目录不存在就停下问我。

这次的要求：$ARGUMENTS

每次停下前更新状态卡。做完后提交时引用切片编号；推送前 `make lint` 和相关测试要通过。

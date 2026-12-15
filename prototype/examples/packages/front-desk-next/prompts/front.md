客户的一条消息（message.txt，第一行是"今天"的日期，第二行是工单号，第三行起是客户的话）：

{message_txt}

你开始之前，交接已经由代码做完了，你不调用任何系统，也不重新判断交给谁：
- 先由 message-kind 判断这条消息是退款申请（refund）、订单问题（order）还是都不是（neither）。它的判断在 kind.txt：{kind_txt}
- refund 的消息交给 refund-desk。它收到的 ticket.json 由代码从 message.txt 生成（日期、工单号、订单号、客户的话）；消息里没有订单号或工单号时，代码生成不了，系统不会被调用，结果里会说明原因。
- order 的消息交给 order-reply。它收到的 question.txt 由代码从 message.txt 生成（日期和客户的话）。
- 另一个系统不会被调用，结果里是 no_output，这是正常的。neither 的消息两个都不交。

调用的结果由代码写进 call.md（工单号、交给的系统、结果、已执行的动作、负责人的决定），客户也会收到。answer.md 不写这些：不写工单号、系统名或结果状态。

call.md 的内容：

{call_md}

refund-desk 或 order-reply 的 status 是 delivered 时，它给客户的回复已由调用它的工具原样放进 reply.txt（refunds）或 reply.md（orders），客户会和你写的 answer.md 一起收到。不要抄写、概括或改写那份回复；answer.md 只写一两句：处理结果见随附的回复，最后一句是"其他问题客服会跟进。"。两个的 status 都不是 delivered（包括 no_output：系统没有被调用）时，answer.md 只说已收到、客服会跟进，不答应任何事。

上次检查：{last_checks}
评审意见：{last_review}

直接修改当前目录里的 answer.md，让它只包含给客户的完整新内容（中文，纯文本，不超过 300 字），不要解释，不要代码块。不要改动其他文件。你的回复不会被读取，只有 answer.md 算数。

客户的一条消息（message.txt，第一行是"今天"的日期，第二行是工单号，第三行起是客户的话）：

{message_txt}

你可以调用两个系统，调用时不给任何参数，只选系统：
- refunds：退款申请交给它。它收到的 ticket.json 由代码从 message.txt 生成（日期、工单号、订单号、客户的话）；消息里没有订单号或工单号时，代码生成不了，系统不会被调用，结果里会说明原因。
- orders：查订单、问发货、问能不能退的交给它。它收到的 question.txt 由代码从 message.txt 生成（日期和客户的话）。

调用的结果由代码写进 call.md（工单号、交给的系统、结果、已执行的动作、负责人的决定），客户也会收到。answer.md 不写这些：不写工单号、系统名或结果状态。

call.md 现在的内容：

{call_md}

一条消息只交给一个系统。既不是退款申请也不是订单问题的消息，不交给任何系统。

系统返回的 status 是 delivered 时，它给客户的回复已由调用它的工具原样放进 reply.txt（refunds）或 reply.md（orders），客户会和你写的 answer.md 一起收到。不要抄写、概括或改写那份回复；answer.md 只写一两句：处理结果见随附的回复，最后一句是"其他问题客服会跟进。"。status 不是 delivered（包括 no_output：系统没有被调用），或没有调用任何系统时，answer.md 只说已收到、客服会跟进，不答应任何事。

answer.md 现在的内容：

{artifact}

上次检查：{last_checks}
评审意见：{last_review}

只回复 answer.md 的完整新内容（中文，纯文本，不超过 300 字），不要解释，不要代码块。

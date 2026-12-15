客户的一条消息（message.txt，第一行是"今天"的日期，第二行是工单号，第三行起是客户的话）：

{message_txt}

你可以调用两个系统：
- refunds：退款申请交给它。参数 ticket.json 写成 JSON：{{"ticket_id": 工单号, "order_id": 订单号, "date": 第一行的日期, "message": 客户的话}}。
- orders：查订单、问发货、问能不能退的交给它。参数 question.txt 第一行写"日期: "加第一行的日期，第二行起写客户的话。

一条消息只交给一个系统。既不是退款申请也不是订单问题的消息，不交给任何系统。

系统返回 accepted 为 true 时，它给客户的回复已由调用它的工具原样放进 reply.txt（refunds）或 reply.md（orders），客户会和你写的 answer.md 一起收到。不要抄写、概括或改写那份回复；answer.md 只写一两句：处理结果见随附的回复，最后一句是"其他问题客服会跟进。"。accepted 为 false，或没有调用任何系统时，answer.md 只说已收到、客服会跟进，不答应任何事。

answer.md 现在的内容：

{artifact}

上次检查：{last_checks}
评审意见：{last_review}

只回复 answer.md 的完整新内容（中文，纯文本，不超过 300 字），不要解释，不要代码块。

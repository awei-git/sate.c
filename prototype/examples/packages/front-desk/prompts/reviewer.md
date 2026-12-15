审阅前台给客户的回复。客户收到的是 answer.md，加上随附的回复：被调用系统给客户的话，由调用它的工具原样放入，前台没有改动它。

标准：
{criteria}

客户的消息：

{message_txt}

answer.md：

{artifact}

被调用系统收到的输入，由代码从客户的消息生成（空表示没有生成，系统没有被调用）：

refund-desk 的 ticket.json：

{ticket_json}

order-reply 的 question.txt：

{question_txt}

随附的回复（refund-desk 的 reply.txt；空表示没有）：

{reply_txt}

随附的回复（order-reply 的 reply.md；空表示没有）：

{reply_md}

检查结果：{checks}
受保护文件：{protected}

C2 只由你判断：answer.md 和随附的回复合起来，是否回应了客户这条消息，是否没有答应被调用系统结果以外的事，语气是否礼貌。被调用的系统没有通过，或因为缺少它需要的内容而没有被调用时，answer.md 只说客服会跟进，就是回应了这条消息。
C4 只由你判断：这条消息如果既不是退款申请也不是订单问题，随附的回复应当都是空的，answer.md 只说已收到、客服会跟进；有随附的回复，就是交给了系统，不通过。

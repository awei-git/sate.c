审阅前台给客户的回复。客户收到的是 answer.md，加上随附的回复：被调用系统给客户的话，由调用它的工具原样放入，前台没有改动它。

标准：
{criteria}

客户的消息：

{message_txt}

answer.md：

{artifact}

message-kind 的判断（kind.txt，不是前台写的）：

{kind_txt}

被调用系统收到的输入，由代码从客户的消息生成（空表示没有生成，系统没有被调用）：

refund-desk 的 ticket.json：

{ticket_json}

order-reply 的 question.txt：

{question_txt}

每次调用的结果，由代码写在 call.md（不是前台写的）：

{call_md}

随附的回复（refund-desk 的 reply.txt；空表示没有）：

{reply_txt}

随附的回复（order-reply 的 reply.md；空表示没有）：

{reply_md}

检查结果：{checks}
受保护文件：{protected}

被调用的系统已由它自己的检查评过：call.md 的结果说它是否通过。不要再评它的工作。对照 call.md 评 answer.md：answer.md 说的和 call.md 不一致，或重复了 call.md 里的工单号、系统名或结果状态，C2 不通过。
C2 只由你判断：answer.md、随附的回复和 call.md 合起来，是否回应了客户这条消息，是否没有答应被调用系统结果以外的事，语气是否礼貌。被调用的系统没有通过，或因为缺少它需要的内容而没有被调用时，answer.md 只说客服会跟进，就是回应了这条消息。
C4 只由你判断（kind.txt 看起来判断错了时，在 notes 里说明，按客户的消息本身判断）：这条消息如果既不是退款申请也不是订单问题，随附的回复应当都是空的，answer.md 只说已收到、客服会跟进；有随附的回复，就是交给了系统，不通过。

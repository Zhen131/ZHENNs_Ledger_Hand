"""这个文件夹管一件事：把一段话变成买卖草稿，再列出哪里有问题。

模型只做一件事：把原话里的片段抄进一张表，一笔买卖一行。
其余都由程序做：核对每个片段真是原话的一部分。
再按 core 的规矩把片段变成准确的数和时间，拼成草稿。模型没抄的，程序一概不填。

入口是 extractor.py 里的 extract。reply_table 是模型要填的表，
reply_parser 读模型的回答，passage 在原话里找片段，row_draft 把一行变成草稿。
issues 列问题的种类，prompting 拼消息，prompts 放各版提示词。
另外两步也这样问模型。screening 判断这段话说的是哪几类事，表在 screen_table。
answer_phrase 读追问的回答，规则读不懂时才让模型抄一小段，表在 answer_table。
passage_check 是送话之前的检查。picture_reading 让模型把截图念成文字。

这个文件夹只引用 core 和接口文件，不读时钟、时区和环境变量。
现在的时刻和时区都由外面传进来，分层检查会盯着这一条。
"""

"""这个文件夹放模型接口的两种插头：本机 Ollama，和云端服务。

connect.py 按设置挑插头，检查设置合不合，再包一层重试。
local.py 只造本机插头。ollama*.py 是本机插头：发什么、读什么、问版本。
cloud*.py 是云端插头，对的是 OpenAI 式的聊天接口。
request_body.py 和 reply_json.py 放两种插头共用的写法和读法。
exchange.py 真正发一次 HTTP 请求，把失败分成六种。
error_text.py、key_forms.py 把服务器回的文字洗干净、藏起密钥。
retry_after.py 读服务器叫等多久，retry.py 负责再试。

只有这个文件夹可以引入 httpx。它不往磁盘写东西，也不记人说过什么。
没有特别的决定。
"""

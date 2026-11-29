# Ledger Hand（账本的手）

[English](README.md) | 中文

像平时说话那样说一笔买卖，得到一条检查过的账本记录。

```text
你     bought 0.004 BTC at 63250 USDT on OKX on 20 November 2026 at 14:20, fee 0.25 USDT
程序   买入 · BTC · 数量 0.004 · 成交价 63250 USDT · 成交金额 253 USDT（程序算的）
       · 手续费 0.25 USDT · 2026-11-20 14:20 · OKX        → 等你确认
```

Ledger Hand 是一个本地优先的生成式 AI 应用：靠说话来记交易账本。语言模型负责读懂你说的话，中文、英文、中英混着都行；程序负责检查每一个数字，缺的东西会追问而不是替你猜，你确认之前什么都不会写入。它是 Local-First Trading Ledger（另一个项目）的自然语言入口，也是 *Introduction to Generative AI* 这门课的课程项目。

## 核心想法：模型只管抄，程序管算

账本里一个数错了，是没人发现的错；而语言模型会算错、会编。所以模型只做它擅长的两件事：判断一段话说的是什么，以及把话里的片段抄出来。它抄的每个片段都必须能在你的原话里找到；凡是要计算、检查、决定、写入的，全是普通的、有测试的代码。

```mermaid
flowchart LR
    A[你说一段话] --> B[先查能不能送]
    B --> C[模型判断<br/>说的是哪类事]
    C --> D[模型抄片段<br/>程序核对并读成数]
    D --> E[程序检查草稿]
    E --> F[缺的就追问]
    F --> G[预览，你确认]
```

这几步里只有三步用到模型，其余都是程序。

## 它能做什么

| | |
| --- | --- |
| **记账（Record）** | 一段话里有一笔或几笔买卖，每笔变成一条记录。缺的格子一次问一个。 |
| **助手（Assistant）** | 一个聊天框：记账、回答关于你账本的问题、提议改一笔或删一笔。模型从八个工具里挑一个来用。它只提议，由你确认。 |
| **截图** | 上传一张订单截图：看图模型把它念成文字，你检查这段文字，之后和打字的一段话走同一条路。 |
| **你自己的账本** | 默认连一本虚构的演示账本；点一下就能把助手连到你自己的账本页面。 |
| **默认在本机** | 模型跑在你自己的电脑上（Ollama），你打的字不会离开这台电脑。换成云端模型只要改一个设置。 |
| **导出** | 存下的买卖可以导出成账本备份格式的 JSON 文件。 |

## 快速开始

需要 Python 3.12 或更新、Git，以及开着的 [Ollama](https://ollama.com) 和两个模型：

```sh
ollama pull qwen2.5:7b      # 读你说的话
ollama pull qwen3-vl:8b     # 读截图
```

然后在 Git 检出的仓库顶层（macOS 或 Linux；Windows 见[说明书](docs/manual.md)）：

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/streamlit run src/ledger_hand/ui/app.py
```

用浏览器打开 <http://127.0.0.1:8501>。打开先看到 **Assistant**（助手）页。顶上三个页面依次是：**Assistant**（助手）、**Record**（记账）、**Settings**（设置）。Record 的网址是 `/record`，Settings 是 `/settings`；`/assistant` 这个网址不再使用。

## 试一试

在助手页，每一句开一个新对话：

1. `Bought 0.004 BTC at 63250 USDT on OKX on 20 November 2026 at 14:20, fee 0.25 USDT.`
2. `二零二六年十一月二十号下午两点二十分在OKX买了零点零零五个BTC，成交价六万三千五百 USDT，手续费零点三 USDT`
3. `2026年11月20号14点20分在OKX买了0.1个BTC，成交价65000 USDT，总共6000 USDT，手续费5 USDT`
4. `Which coins and shares am I holding at the moment?`
5. `Change the platform of the ADA buy on 25 September 2026 to Binance.`

第 2 句是用汉字说的数，程序会先把它写成数字。第 3 句三个数对不上（0.1 × 65000 是 6500，不是 6000）：三个数都会标成「可疑」，改对之前这一笔存不了。全部十六句演示句子、每一句会得到什么，在[说明书](docs/manual.md)的「Sentences for a demo」一节；检查脚本会把它们逐句说给真模型听。

## 模型和设置

每个参数都是一项设置，有默认值和理由，可以在设置页改，也可以用环境变量改。设置页上每一项都是点选（按钮、下拉框、滑块），一动就生效，只管这个浏览器标签页。

| 设置 | 默认 | 为什么 |
| --- | --- | --- |
| 模型 | Ollama 上的 `qwen2.5:7b` | 买卖是个人财务数据：本机、免费、不用密钥 |
| 看图模型 | `qwen3-vl:8b` | 读截图 |
| temperature | 0 | 抄数字的活，同一句话每次结果必须一样 |
| 追问措辞的 temperature | 0.7 | 只有这一步让模型自己写一句话 |
| top-p | 1.0 | 不另外收窄 |
| 最长回复 | 1024 token | 一张买卖表用不了更多 |
| 超时、重试 | 120 秒、2 次 | |

不用本机模型、改用 DeepSeek：

```sh
export LEDGER_HAND_MODEL_PLUG=deepseek
export DEEPSEEK_API_KEY=...        # 它不会被写进任何文件
```

也可以只给一个浏览器标签页用：打开 Settings，点 DeepSeek，把密钥贴进密码框，点「Use this key」。密钥只放在这个标签页的内存里，不显示、不写进任何文件（`docs/manual.md`「DeepSeek」一节）。

两边用的是同一套提示词、同一套检查。八个模型（六个本机的、两个 DeepSeek 的）在同一套考题上比过：[docs/choosing-a-model.md](docs/choosing-a-model.md)。

## 提示词技巧

| 技巧 | 用在哪 | 产品里在用吗 |
| --- | --- | --- |
| Zero-shot（只给指令） | 判断一段话、抄出回答、读截图 | 在用 |
| Few-shot（带例子） | 抽取买卖 | 在用 |
| Persona（派角色） | 以一位细心的记账员的口气措辞追问 | 在用 |
| Chain of thought（一步步推） | 抽取买卖 | 量过，没有更好，没采用 |

每一版提示词是 [src/ledger_hand/extraction/prompts/](src/ledger_hand/extraction/prompts/) 里单独的一个文件，用真模型量过之后就不再改。每一次实验、以及实验前就定好的评判规矩，都记在 [evals/RESULTS.md](evals/RESULTS.md)。

## 出错的时候

界面上从不显示原始报错。空的或太长的输入根本不会送给模型；超时、连不上、没有这个模型、被限流（程序按服务方说的时间等完再试）、服务器出错、回话形状不对，每一种都有一句人话（[src/ledger_hand/ui/failure_words.py](src/ledger_hand/ui/failure_words.py)），并且有测试把每一种都走一遍。

## 代码怎么放的

```text
src/ledger_hand/
    core/          规矩本身：一笔买卖、读数、读时间、检查草稿。不联网、不读时钟
    ports.py       三个接口：模型、存储、账本
    extraction/    模型判断和抄，程序核对。各版提示词
    asking/        追问那句话怎么说
    llm/           模型插头：Ollama，和 OpenAI 式的云端接口
    storage/       小账：一个带版本号的 SQLite 文件
    export/        导出的 JSON 文件
    ledger/        账本插头：演示账本，和你自己的账本页面
    assistant/     八个工具、判每次调用、排表
    flows/         把各步串起来
    settings.py    每一项设置、默认值和理由
    ui/            Streamlit 页面
tests/             约一万八千条测试，大部分不需要模型
evals/             考题、量分工具和每一次的结果
```

谁能引用谁，每次跑检查都会自动查，所以换模型、换数据库、换界面都不用动 `core/`。模型外面没有套包装框架：运行时只依赖 httpx、Streamlit、tzlocal 三个库。

## 检查

```sh
scripts/check.sh          # 格式、静态检查、类型、分层、全部测试；不需要模型（约 3 分钟）
scripts/check.sh live     # 把同样的句子说给本机的真模型
scripts/check.sh ledger   # 对着账本的代码核对
scripts/check.sh cloud    # 对着 DeepSeek；会花一点点钱
```

## 已知的短处

- 随口说的句子（作者平时的口气）读得不如规整的句子稳；读不出来的会追问，或者留空并标记，但仍有少数数字记错了却没有标记。
- 改一笔、删一笔，大约六次里有一次要再说一遍；没有改错过。
- 真的截图还没有量过。
- 说了别的时区的时间不会换算，只会标记。

完整清单和每一条为什么留着，在 [docs/known-gaps.md](docs/known-gaps.md)。

## 文档

| | |
| --- | --- |
| [docs/project-report.md](docs/project-report.md) | 给第一次看这个项目的人：问题、流程、技巧、参数、实验、设计决定，以及课程评分清单逐条对到仓库哪里 |
| [docs/manual.md](docs/manual.md) | 完整说明书：每个页面、脚本、设置和检查 |
| [docs/architecture.md](docs/architecture.md) | 分层，和每次改动都要守的规矩 |
| [docs/known-gaps.md](docs/known-gaps.md) | 已知的短处 |
| [docs/choosing-a-model.md](docs/choosing-a-model.md) | 什么机器用哪个模型 |
| [evals/RESULTS.md](evals/RESULTS.md) | 每一次实验和它的数字 |

源码里的注释是中文加英文术语；上面这些文档是英文的。

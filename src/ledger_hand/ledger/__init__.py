"""这个文件是 ledger 文件夹的说明：这里放账本接口的各种插头。

目前有两种插头。一种是 fake_ledger.FakeLedger：内存里一本虚构的账（invented_book）。
它自带一套简单的成本和盈亏算法（moving_average、fake_sums）。
助手开发和测试都连它，演示时不想依赖真账本也用它。

另一种连真账本。账本自己的文件夹里有个 Node.js 小程序，叫助手连接程序。
link_client.LedgerLink 把它当子进程启动，并和它说话。
link_failures 记它怎么失败、怎么藏令牌。
link_tools 写下本程序要它做的八个工具。
link_ledger.LinkLedger 是真账本的插头。
link_keeper.LinkKeeper 管全程序唯一的那条连接，在助手页面里启动和停止，各浏览器标签页共用。

这个文件夹只引用 core 和 ports 文件。不读时钟、设置和文件，也不上网。
连接程序要的一切都由外面传进来。它只在本机启动连接程序，通过标准输入输出和它说话。
"""

# 不写新品牌规则，参数能核对到哪一步？

[飞利浦耳机规格表第 2 页](https://www.documents.philips.com/assets/20231205/bda29baf7dc2446991b4b0cf00dc2dd0.pdf#page=2) 出现两次毛重。单件包装 0.227 kg，外箱 1.56 kg。第 30 题把单件数字套在整箱上。8B 完整复述了单件那一行，也通过了字面校验，仍然误放。**能在资料里找到这个数，不能证明它对应文案中的对象。**

## 设计

在已有 AKG D5 上调通后，先冻结 [抽取、原文校验](../guard/grounded.py) 和 [推理程序](../guard/ground_bench.py)（c8ca119），再选择 4 个未用于本项目此前实验的品牌。没有新增品牌分支、产品字段词典或人工补录参数。审核前锁定 [文件指纹](../guard/blind_sources.json)、[问题](../guard/blind_queries.tsv) 和 [参考答案](../guard/blind_keys.tsv)（9a6bbd9）。推理脚本不读答案，抽取阶段不读问题。评分使用文件第 2 页的指定原文片段。题目由同一开发者看过原页后构造，未独立盲标。

厂商原始资料均为英文两页规格表。包括 [罗技 C920-C 摄像头](https://www.logitech.com/assets/52363/logitech-webcam-c920c-datasheetweb.pdf)、[希捷 One Touch SSD 2019 版](https://www.seagate.com/content/dam/seagate/migrated-assets/www-content/datasheets/pdfs/one-touch-ssd-ot-DS2020-1-1908-WW-en_US.pdf)、[NETGEAR GS105 2003 版](https://www.downloads.netgear.com/files/GDC/GS105/GS105_datasheet_04Sept03.pdf?cid=gwmng) 和飞利浦 SHL3060BL/00。每份 3 条一致、3 条冲突、2 条缺证。文案为中文，型号由用户指定。结论仅适用于所选版本，未覆盖长篇说明书、扫描件、自动选型或商业模型。

## 实测

本地 Qwen3-4B-Instruct-2507 和 Qwen3-8B，Q4_K_M，Ollama，关闭思考，温度 0，种子 42，上下文 6144。抽取输出上限 1450，全文与入库行判断上限 140，追加选行上限 80。同一模型的前两组共用提示、编号和判定格式，唯一输入差别是全文或通过抽取的原文行。4B 与 8B 训练版本不同，无法仅归因于参数量。参见 [逐题 CSV](blind-results.csv)。

|模型与方法|判对 /32|有依据题判对 /24|误放 /20|误报 /20|转复核 /32|
|---|---:|---:|---:|---:|---:|
|4B 全文|26|19|2|1|10|
|4B 全文加引文校验|15|7|1|0|24|
|4B 仅读入库行|15|8|0|4|20|
|4B 入库行加引文及数值校验|11|3|0|0|29|
|4B 直接选行，追加实验|26|19|3|2|8|
|8B 全文|21|16|8|2|6|
|8B 全文加引文校验|15|7|3|1|21|
|8B 仅读入库行|13|6|1|2|23|
|8B 入库行加引文及数值校验|11|3|1|1|27|
|8B 直接选行，追加实验|24|17|5|1|9|

误放是把冲突或缺证判为一致，误报是把一致或缺证判为冲突。缺证标签与转人工共用 unknown，碰巧转人工也会在缺证题计对。因此优先看有依据题判对数和误放。输入为空直接转人工，不伪造模型调用。每个模型 18 次抽取、32 次全文、32 次追加选行；入库行组 4B 实调 24 次、8B 实调 16 次。校验和未决回查均是同题离线重算，回查采用已做引文校验的全文答案，4B 和 8B 分别判对 17 和 16 题。

|品牌|4B 入库记录|8B 入库记录|4B 覆盖指定行 /6|8B 覆盖指定行 /6|
|---|---:|---:|---:|---:|
|罗技|8|0|4|0|
|希捷|0|0|0|0|
|网件|3|5|1|3|
|飞利浦|29|28|6|6|

记录数按单值计，同一行的多单位可能分别入库。4B、8B 分别拒收 43、56 条候选，含错行、复合值、原文不连续、缺单位等。拒收不等于模型幻觉。罗技的夹具条件在上一行，希捷将英制、公制及多种包装规格放在同一行，严格单行策略丢失大量有效信息。4B、8B 抽取用时约 34、70 秒，含运行时缓存与可能的模型加载。生成模型全文总输入分别为 48188、48316 Token，抽取加只读入库行分别为 16506、15083 Token。覆盖率差异很大，不可当作等质量提效。

## 证据是否可用

抽取输出字段、条件、数值、单位、文档行号。程序校验文件 SHA256、型号、页码、行号、字段与条件字面存在、数值和单位相邻。模型允许省略条件。即使全部通过，仍可能取错列。全文引文检查要求编号存在、片段含数字且能在原行逐字找到。入库行额外要求引文中有同一行已验证的数值单位对。

直接读全文时，两模型各有 6/24 题同时判对并以可定位引文命中指定行。看到 4B 常抄错引文后，另做 [直接选行](../guard/line_select.py) 对照，只让模型选择行号，程序取回原文。两模型分别为 15/24 和 13/24。两个方法的引用要求不同，选行也改了提示，属于探索性比较。整行命中仍可能拿错列，其他页的等价依据也可能漏计。适合作为人工核查入口，不宜自动放行。

## 本地入口

沿用 [手册实验环境](manuals.md)。将 SPECGUARD_OLLAMA 指向本地 Ollama，SPECGUARD_MODEL 设为实际模型名。本机独立服务使用 19588 端口，模型名为 specguard-qwen3-4b:latest 和 specguard-qwen3-8b:latest。8B 来自 [官方 GGUF](https://www.modelscope.cn/models/Qwen/Qwen3-8B-GGUF)，文件 SHA256 为 d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785。

    python -m guard.grounded tmp/manuals/PH.pdf SHL3060BL .runtime/philips.json "耳机阻抗为 24 欧姆"
    python -m guard.source_review tmp/manuals/C920.pdf C920-C "不带夹具时机身高度为 73 毫米"

第一条建立或复用本地索引，输出待复核或有原文的模型建议。第二条直接选择原文行，附带上下两行供人工对照。索引与回放含厂商原文，请保留在本地。替换资料或模型请用新索引路径。默认模型环境请显式设置。

按来源清单将文件命名为 C920.pdf、OT.pdf、GS105.pdf 和 PH.pdf。使用新的结果目录，已有结果会被复用。

    $env:SPECGUARD_OLLAMA='http://127.0.0.1:19588'
    foreach ($size in '4','8') {
      $env:SPECGUARD_MODEL="specguard-qwen3-${size}b:latest"
      python -m guard.ground_bench tmp/manuals ".runtime/blind$size"
      python -m guard.line_select tmp/manuals ".runtime/blind$size"
    }
    python -m guard.blind_report tmp/manuals .runtime/blind4 .runtime/blind8

最后一个目录生成 review.html 和 blind.csv。建议下一次先保留版面坐标、表头与分组标题，验证能否还原跨行条件，再用独立新品牌复测。

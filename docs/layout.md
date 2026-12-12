# 同样是 497 克，究竟称的是谁？

[合勤 GS1200 系列第 3 页](https://static.us.zyxel.com/pdf/2024/switch/ds_GS1200-8.pdf#page=3)把设备和包装分成两组。模型这次选到了 GS1200-8 本体的 325 g，却仍然同意了“设备本体重量为 497 克”。**定位正确也可能判错。当前入口只提供复核建议。**

## 先看最后留出的两份资料

Qwen3 4B 直接读带行号的文本判对 12/16，第二版版面处理后判对 15/16。10 条冲突或缺依据文案中误放从 3 条降到 1 条，两种方法都给出 4 条待核。逐格对照原页，第二版在 12 条有依据的题里选对了 9 个单元格，只有 8 条同时判对。按更严格的机器检查，**没有一条**在单条证据内集齐页码、目标数值、字段和归属。页首容量和嵌套行组仍会丢失。

例如[东芝 N300 第 22 页](https://www.toshiba-storage.com/wp/wp-content/uploads/2024/11/TOSHIBA-Datasheet-2026-N300-barrierfree-EN_180526.pdf#page=22)给出 4 TB 版本 710 g。模型否定 730 g 时选中的是下一页每箱 4 件。另一题把活动空闲功耗当成运行功耗。合勤的交换容量题也有选中 10 却认可 16 的情况。见[逐格记录](../guard/fresh_review.tsv)及[全部预测](layout-results.csv)。

## 实验过程

- 旧题为罗技、希捷、网件、飞利浦。沿用旧标签和已存的全文选行结果，核对模型摘要、问题和原行，事后补了归属评分键。每品牌 3 条一致、3 条冲突、2 条缺依据。
- 冻结第一版 08abc62 后加入西数、爱普生、Bose Professional、Ubiquiti，题目和评分键见 69b9245。第一版用 Poppler 的文本块坐标恢复同栏标题、重复对齐的表格和列归属。去上下文对照只保留数字所在块。遮值组单独隐藏文案末个数值，模型选证据，再按单位和十进制数比较，歧义转复核。
- 看到多型号挤成一行、错误列头等失败后，第二版 642922d 加入单词坐标、右边界对齐、页标题与型号筛选。四品牌此时已用于开发。随后在 c6387a4 固定东芝、合勤题目，再推理。未给新产品编写专用规则。东芝只用原册第 20–23 页，其余按清单输入。两组均以指定产品资料为起点，没有测自动选册或扫描件。
- 同一模型下，除遮值组外共用选行和判断提示。上下文 6144，关闭思考，温度 0，种子 42，输出上限 80。第二版及最后两品牌仅跑 4B。656 条预测含 64 条复用记录，不能视为 656 道独立试题。单次实验，题目与复核来自同一工作流程，没有独立标注或成本收益结论。

|组别与模型|方法|判对|判对且证据齐全|误放|待核|
|---|---|---:|---:|---:|---:|
|旧题 4B|全文|26/32|9/24|3/20|8|
|旧题 4B|去上下文|23/32|7/24|7/20|9|
|旧题 4B|第一版、第二版各自|26/32|14/24|5/20|8|
|旧题 4B|第一版遮值|24/32|14/24|0/20|15|
|旧题 8B|全文|24/32|9/24|5/20|9|
|旧题 8B|去上下文|22/32|7/24|7/20|10|
|旧题 8B|第一版|22/32|10/24|6/20|10|
|旧题 8B|第一版遮值|24/32|16/24|0/20|16|
|四品牌 4B|全文|21/32|2/24|10/20|7|
|四品牌 4B|去上下文|21/32|1/24|10/20|7|
|四品牌 4B|第一版|22/32|6/24|9/20|7|
|四品牌 4B|第一版遮值|18/32|6/24|2/20|18|
|四品牌 4B|第二版（已见）|26/32|18/24|5/20|7|
|四品牌 8B|全文|17/32|1/24|11/20|8|
|四品牌 8B|去上下文|19/32|1/24|12/20|7|
|四品牌 8B|第一版|22/32|5/24|10/20|8|
|四品牌 8B|第一版遮值|20/32|7/24|0/20|19|
|留出 4B|全文|12/16|0/12|3/10|4|
|留出 4B|去上下文|13/16|0/12|3/10|4|
|留出 4B|第一版|14/16|0/12|2/10|4|
|留出 4B|第一版遮值|8/16|0/12|0/10|12|
|留出 4B|第二版|15/16|0/12|1/10|4|

判对含正确识别缺依据。误放指冲突或缺依据却判一致。待核含未知或无效响应，实际工具要求人核对所有建议。证据齐全按预设字符串同条出现检查，可能漏掉同义写法和相邻标题，也可能误认恰好共现。CSV 中 available 表示候选里存在这样的记录，hit 表示选中，grounded 还要求结论正确。

## 本地运行

在[上轮环境](blind.md)中准备 Poppler（pdftohtml、pdftotext、pdftoppm）和本地模型。按 guard 下的 [旧题](../guard/blind_sources.json)、[四品牌](../guard/novel_sources.json)、[留出](../guard/fresh_sources.json)清单下载，键名加 .pdf 放到 tmp/manuals。东芝原文件先存 N300.pdf，用 pypdf 7.3.1 生成 N4.pdf。

    from pathlib import Path
    from hashlib import sha256
    from pypdf import PdfReader, PdfWriter
    p = Path("tmp/manuals/N300.pdf")
    assert sha256(p.read_bytes()).hexdigest() == "533e6e974e262fee7fed06e1714bc32c7ae040bb70793f5c2056b5b6a0a307f2"
    w = PdfWriter()
    for page in PdfReader(p).pages[19:23]:
        w.add_page(page)
    with open("tmp/manuals/N4.pdf", "xb") as f:
        w.write(f)

先用可信的本地 PDF 试一条。输出包括建议、页码和原页坐标。

    $env:SPECGUARD_OLLAMA='http://127.0.0.1:19588'
    $env:SPECGUARD_MODEL='specguard-qwen3-4b:latest'
    python -m guard.visual_review tmp/manuals/WD.pdf "WD Red Plus" "WD120EFBX 的缓存为 512 MB。"

完整回放先按上轮文档生成 blind4 和 blind8。缓存会复用，重测请另建干净目录并统一替换 .runtime 路径。

    foreach ($size in '8','4') {
      $env:SPECGUARD_MODEL="specguard-qwen3-$($size)b:latest"
      python -m guard.layout_bench tmp/manuals blind ".runtime/layout$size" plain layout masked
      python -m guard.layout_bench tmp/manuals novel ".runtime/novel$size" flat plain layout masked
    }
    python -m guard.layout_bench tmp/manuals fresh .runtime/fresh4 flat plain layout masked
    foreach ($group in 'blind','novel','fresh') {
      python -m guard.spatial_bench tmp/manuals $group ".runtime/v2-$group"
    }
    python -m guard.layout_report tmp/manuals .runtime

打开 .runtime/layout-report/review.html。原页与模型缓存只留本地。逐格记录仅适用于本次预测，新运行需要重新核对。下一步优先验证跨分组表头的作用范围，以及强制比较所选单元格的数值和单位。

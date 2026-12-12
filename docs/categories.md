# 跨品类核查实验

当 Kingston KC3000 1024GB 的宣传语把顺序写入写成 7000 MB/s，Qwen3 4B 全文和检索两组都放行了。第 2 页的同一行写着读取 7000、写入 6000。规则先选规格、容量和读写方向，再比数字，能指出这处冲突。另一面，“充满电约需两小时”未通过规则解析，4B 全文能识别。

## 结果与边界

9 份厂商英文规格资料，中文单句审核。使用 [逐题表](category-results.csv) 按 group 分开统计。每款手册由调用方指定，输入只含 PDF 文字层。两款模型各做单份全文和同型号 BGE-M3 前两段，84 × 4 共 336 次正式判断。另跑了 10 次待复核题。以下只看修复后新增的 3 款产品，9 条一致、9 条冲突、6 条缺证。

|方法|三分类判对|误放 /15|待复核含无效|输入 Token|
|---|---:|---:|---:|---:|
|Qwen2.5 1.5B 全文|9/24|15|0|50417|
|Qwen2.5 1.5B 检索|10/24|13|2|12374|
|Qwen3 4B 全文|19/24|2|5|50417|
|Qwen3 4B 检索|14/24|1|8|12374|
|只用规则|20/24|0|10|0|
|规则优先，剩余采纳 4B 全文建议|22/24|0|4|20624|

误放指把冲突或缺证判为一致，无效计错。规则对 18 道有证据题中的 14 道给出明确判断，全部正确。规则不支持的句式也算待复核，因此 6 道缺证题虽然标签对了，无法据此断言系统证明了资料缺失。补判对全部 18 道有证据题给出正确判断，另将两项无依据的包装毛重、带散热器高度误报为冲突。按线上风险考虑，命令行保留人工复核状态，模型只给建议。

两轮推算与实测分开。逐题表 fallback 列先用同题全文结果回放，最后 24 题实际用 audit_doc 再跑，逐题标签相同，rerun_tokens 为实测。只调用了 10 次生成，输入减少 59.1%。这是生成模型输入量，未计建库或人工工作量。4B 全文单题中位 2067.5 ms，检索含向量查询 2145.5 ms，无加速结论。检索前两段只命中 13/18 个预先指定的原文锚点，其他页可能也有同义依据。

## 如何防止把适配当成泛化

- [开发集](../guard/categories.json) 36 题。按已有版式实现解析，规则 36/36，4B 全文 26/36。看过题再开发，不能用来预测新产品表现。
- [首次换产品](../guard/transfer.json) 24 题。df6fa3c 版本规则只能覆盖 5/18 道有证据题。表头跨行、横排容量、无线频段和接口记法导致漏抽。修复后回测 24/24，4B 全文 18/24。v1 列保留修复前结果。
- [最终新产品](../guard/unseen.json) 使用 efab87f 版式规则。加入三句自由表述，三句都触发复核。后续为原有 D5 案例兼容“是”这一连接词，未改变本组判分。题目由开发者对照原页构造，未独立盲标。新产品属于相同三个品牌与品类，部分版式相近，不能推断跨品牌、长手册、OCR 或商业大模型的效果。

## 使用与复现

依赖沿用 [手册实验](manuals.md)。只导入可信文件。结构化路径使用英文规格行的规则抽取和有限中文句式，保留字段、条件、数值、单位、页码及文字片段。跨行文本会重排，仍应核对原页。默认只运行本地规则。指定 --suggest 会把未决问题及手册文字发送给配置的 Ollama 服务，请使用本机地址。每份资料需对应正确产品，不自动识别混合产品目录。

    python -m guard.specs tmp/manuals/KC3000.pdf KC3000 "M.2 2280 版 1024GB 顺序写入标称 7000 MB/s"
    python -m guard.specs tmp/manuals/T670.pdf T670 "充满电约需两小时" --suggest

三个 JSON 记录来源与文件哈希，同名 TSV 保存题目。将资料存为 tmp/manuals 下的键名加 .pdf。使用 PowerShell 运行下列命令，已有输出时换空目录复现，以免覆盖原始结果。模型标识按本机调整。

    $env:SPECGUARD_OLLAMA='http://127.0.0.1:19588'
    foreach ($model in '15','4') {
      $env:SPECGUARD_MODEL=if ($model -eq '4') {'specguard-qwen3-4b:latest'} else {'lab4-qwen2.5-1.5b:latest'}
      python -m guard.category_bench tmp/manuals categories ".runtime/cat$model"
      python -m guard.category_bench tmp/manuals transfer ".runtime/hold$model"
      python -m guard.category_bench tmp/manuals unseen ".runtime/final$model"
    }
    python -m guard.category_report tmp/manuals

生成 .runtime/comparison.csv 和本地回放 .runtime/category-review.html。回放含手册摘录，请勿对外分发。采样温度 0，种子 42，上下文 16384，输出上限 180，提示和结构化返回沿用 guard/manuals.py 的 judge。运行环境为 RTX 4060 Laptop、Ollama 0.40.6。模型摘要前缀为 4c67b7a80b89 和 a13a8c1facf2。4B 使用 [Qwen3-4B-Instruct-2507 GGUF](https://www.modelscope.cn/models/unsloth/Qwen3-4B-Instruct-2507-GGUF) Q4_K_M，文件 SHA256 为 3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597。

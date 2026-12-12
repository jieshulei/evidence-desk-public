# 多型号规格表与直接读表，哪一步真正有用？

**七个新品牌共 70 题，Qwen3 8B 直接读文本答对 48 条，换成结构化输入答对 51 条。** 后者改对 5 条，也改错 2 条。套上严格比较可减少误放，但大量有明确答案的题转为人工。现阶段适合在内容团队发布前标记疑点、展示证据，所有建议仍需人审。

[逐题预测](scope-results.csv) · [分品牌和汇总数据](scope-summary.csv) · [题目](../guard/transfer7_queries.tsv) · [答案](../guard/transfer7_keys.tsv) · [产品与来源摘要](../guard/transfer7_sources.json)

## 首次迁移

每品牌各 4 条一致、4 条冲突、2 条资料不足。判对含正确返回资料不足。误放是 42 条冲突或不足中被建议为一致的条数。待核含正确的资料不足。耗时为模型请求中位数，未计下载、解析、加载之外的人工复核时间。各方案各跑一次。确定性比较复用结构化回答，无新增模型调用。

|同一 8B 模型|判对 /70|误放 /42|待核 /70|有明确答案且判对 /56|输入 tokens 合计|中位耗时|
|---|---:|---:|---:|---:|---:|---:|
|保留间距的全文直读|48|15|6|42|135001|936 ms|
|结构化输入|51|14|8|43|171681|922 ms|
|结构化选行后强制按数值比较|30|4|47|17|171681|922 ms|
|隐藏最后一个数值后选行并比较|32|2|47|19|170160|638 ms|

结构化输入增加 27.2% 输入量。有依据题答对只增加 1 条。遮值组仍有 2/42 误放，47 条待核中 34 条本有明确答案。只看误放率会高估收益。严格比较也可能推翻原本正确的结论，例如第 2 题误选 CPU 的 2.4 GHz 核对 GPU。第 4 题同一行还有未识别的 KB 单位，比较器只看到了 MB。当前不能直接用于放行。

|产品|直读|结构化|强制比较|遮值比较|
|---|---:|---:|---:|---:|
|Raspberry Pi 单板电脑|9|10|4|4|
|明纬电源|5|6|10|10|
|Noctua 散热风扇|7|7|4|4|
|Axis 录像服务器|9|9|3|3|
|佳能激光打印机|6|7|5|7|
|劲量 AA 电池|7|7|2|2|
|Victron 光伏板|5|5|2|2|

每行分母 10。五份资料完整输入，明纬取原册第 2 页，佳能取第 3 页（零售商托管）。两边都读同一页集的文本层，基线保留 pdftotext -layout 间距并加行号。关闭思考，温度 0，种子 42，上下文 6144，主对照共用提示及输出格式。交替先后顺序。遮值组另用选行提示。每题只测指定手册内的审核，未测自动找册、云端旗舰模型或原生 PDF 视觉理解。模型摘要 f7c3cdbd1e77155f24f5c8c6e231ef44b53a524b6d42256246165ba75881ae4f。

按品牌聚集的同表题高度相关。题目和答案由同一工作流程构造，未做独立盲标。页码和目标数值同时出现仅作为排错线索，重复值、图表和等价页都可能影响该指标，不能据此推断字段正确。汇总中的 correct_page_number 还要求标签正确。

## 为什么 20/20 不能当成泛化结果

- 7ff6f6a 冻结初版，fa51c0d 增加遮值，e47d072 锁定新题。旧题东芝和合勤共 16 条，直读、结构化、强制比较、遮值分别判对 13、13、12、14 条。合勤本体 325 g 和包装 497 g 的错配只有遮值组识别出来。
- 看过七品牌结果后修正两种表格。明纬第 16 题选中 88% 但同意了 90%，比较器纠正了结论，旧解析却错继承 OUTPUT。改为渲染页上检测横线的上下边界，恢复 INPUT。Victron 用持续对齐的数据列恢复多层字段、符号、单位，按型号精确筛选后再遮值。f335e04 在这两份开发资料上判对 20/20，直读 10/20。仅此子集输入由 52468 降为 10001 tokens。新版只回归这两份，不能替换主实验分数。
- cdebc23 锁定[追加品牌 Orion Fans](../guard/matrix_hold.json)。首次迁移时括号单位分布在不同高度，所有型号均未绑定，10 题都没有调用模型。直读 5/10，首次迁移 2/10，后续从重复数据行反推列中心再向上找表头，返修 8/10。噪声与风量单位仍待核。Poppler 对该文件报告了交叉引用修复警告，已核对渲染页。
- Orion 第 9 题的 30 cm 线长在 PDF 尺寸图中标作 300 mm ±10，纯文本缺失。保留冻结的文本层缺证标签。若按整份文件支持标称 30 cm 计，三组依次为 4/10、1/10、7/10。该题不能当成文档完全缺证。回放里有原页和提示。

CSV 中 transfer7 为主实验，fresh 为历史回归，repair20 复用了主实验中两个品牌的直读，last 为追加品牌。414 行结果包含复用预测和返修，不可合并为独立试题。共 96 条不同测试文案。报告仅在本机嵌入原页，仓库只保留链接、摘要、测试文案和数值结果。

## 复现和试用

按 [上一轮说明](layout.md) 准备同一环境、fresh 资料与 Poppler。需要 pypdf 7.3.1 和 pypdfium2。使用可信文本 PDF。长文如果超出上下文会停止，需要先确定一致的页集。单次试用包含三次调用。

    $env:SPECGUARD_OLLAMA='http://127.0.0.1:19588'
    $env:SPECGUARD_MODEL='specguard-qwen3-8b:latest'
    python -m guard.scope_review tmp/manuals/Zcopy.pdf "Zyxel GS1200 Series" "GS1200-8 设备本体重量为 497 克。"

按 transfer7_sources.json 和 matrix_hold.json 的链接下载文件，验证原文件 SHA256。按键名存储为 tmp/manuals 下的 PDF，Orion 存 ORI.pdf。明纬和佳能下载为 MW.pdf 和 CAN.pdf，再用下面的 Python 生成页集。

    from pypdf import PdfReader, PdfWriter
    for k,n in [('MW',2),('CAN',3)]:
        w=PdfWriter()
        w.add_page(PdfReader(f'tmp/manuals/{k}.pdf').pages[n-1])
        with open(f'tmp/manuals/{k}{n}.pdf','xb') as f:
            w.write(f)

在干净的输出目录运行，已有缓存会复用。矩阵修复和初次测试务必分别使用下列目录。最后打开 .runtime/scope-report/review.html。

    python -m guard.scope_bench tmp/manuals fresh .runtime/scope-old8
    python -m guard.scope_mask fresh .runtime/scope-old8
    python -m guard.scope_bench tmp/manuals transfer7 .runtime/scope-new8
    python -m guard.scope_mask transfer7 .runtime/scope-new8
    python -m guard.matrix_bench tmp/manuals .runtime/matrix8 MW2 SOL
    python -m guard.matrix_hold tmp/manuals/ORI.pdf .runtime/matrix-hold8
    python -m guard.matrix_hold tmp/manuals/ORI.pdf .runtime/matrix-repair8 --tracks
    python -m guard.scope_report tmp/manuals .runtime

单次试用复现主实验。后续矩阵解析通过 guard.matrix.parse(path, infer_tracks=True) 和 guard.matrix.review(doc, product, claim, infer_tracks=True) 试用。两者均保留 review_required，未改动线上审核流程。

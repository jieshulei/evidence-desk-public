# 一条参数是怎么被放行的？

[从真实手册试判](https://jieshulei.github.io/evidence-desk-public/#study) · [表格审核](https://jieshulei.github.io/evidence-desk-public/) · [相机海报](https://jieshulei.github.io/evidence-desk-public/#camera)

## 三条路径各自负责什么

```mermaid
flowchart TD
  A[规格表与文案四列数据] --> B[浏览器按型号 字段 条件定位]
  B --> C[换算与比较 或待核实]
  C --> D[人工修正并导出 CSV]
  E[本地图片或 PDF] --> F[FastAPI 后台任务]
  F --> G[PDFium 与 RapidOCR 定位原文]
  G --> H[手册检索与字段核查]
  H --> I[React 复核标注与引用]
  I --> J[SQLite 保存与版本检查]
  K[离线实验 多批文案] --> L{能绑定到规格行吗}
  L -->|能| M[复用行并重新比较数值]
  L -->|不能| N[原页图像与文本批审]
  M --> O[逐题与逐批 CSV]
  N --> O
  O --> P[静态试题与累计耗时]
```

三个入口共享审核思路，运行环境各自独立。线上切换批次只读实测数据，不会启动推理。相机审核台没有自动接入实验里的跨品牌路由。

| 想检查的环节 | 代码与验证点 |
|---|---|
| 表格里两个不同条件能混用吗 | [compare.ts](../studio/compare.ts) 按三列精确匹配。冲突值、缺失条件、重复参考行分别处理。[Catalog.tsx](../studio/Catalog.tsx) 支持撤销、下一条待处理及 CSV 导出。 |
| OCR 识别错了怎么办 | [scan.py](../guard/scan.py) 保留位置和置信度。[界面](../studio/src.tsx) 允许纠正，定位到原图复核。 |
| 为什么找到手册仍会误判 | [audit.py](../guard/audit.py) 把检索、字段核查和建议分开。可用 BM25，或用 RRF 融合 BGE-M3 的排名。相机开发集的证据覆盖和最终判定分别计分，见[专项记录](specguard.md)。 |
| 多人开着旧页面会怎样 | [app.py](../guard/app.py) 用资料指纹和版本检查保护保存、导出。旧版本写入返回 409。该服务限定本机使用。 |
| 能复用哪些工作 | [reuse.py](../guard/reuse.py) 对同进程同版本资料缓存完全相同的文案。另遮住待核数字选行，数值变化时用 Decimal 重新比较。选错行可能导致同批及后续批次连续误判。 |
| 页面数字从哪来 | [study_data.py](../studio/study_data.py) 从[逐题记录](reuse-results.csv)和[分批记录](reuse-batches.csv)生成展示数据。[Study.tsx](../studio/Study.tsx) 中两行规格为人工重排的摘录，可点击厂商原表核实。 |

## 哪些结果优先交给人

[分流逻辑](../guard/triage.py) 仅查看文案、当前判断和同一资料之前的判断。批审命令给每条输出附加 review_reason，原始判定不变。[历史回放](review.md) 单独使用参考标签统计误放。相机台的手册核查与五份 PDF 实验使用不同代码和输入，二者均保留人工决定。

## 两个决定路线的反例

第一题看 Orion 型号中的 H。相邻行都含有可信数值，检索命中和引文存在都无法证明数字属于目标型号。第二题看欧姆龙 S8VK-G48048。同一行的额定电流为 10 A，增强电流为 12 A。选对型号还需要选对列。系统回退到视觉模型后仍放行了 10 A，说明回退也可能给出确定的错误答案。

因此新模板要保留原页并核对列标题，不能只看「待核实」队列。固定模板可以先试结构化复核，但要把初次准备、误放和人工检查一起计入。只有取得重复使用的真实物料、独立复核标签和人工工时，才值得重新评估投入。[实验原始口径与局限](reuse.md)

## 复现演示

在仓库根目录使用 Python 3.11、Node.js 24，按顺序执行。数据生成只需标准库。

```sh
python studio/study_data.py
git diff --exit-code -- studio/study.json
npm ci --prefix studio
npm run build --prefix studio -- --mode pages --outDir demo-build
python -m http.server 8918 --bind 127.0.0.1 --directory studio/demo-build
```

打开 http://127.0.0.1:8918/ 。在装有 Chrome 和 Python Playwright 的环境中，另开终端执行 `python studio/pages_smoke.py`。上传与 OCR 的启动方式见[本地审核台](../README.md#local)。

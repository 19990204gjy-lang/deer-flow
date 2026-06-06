---
name: formula-prp
description: 根据 Digiwin DMP ITRC 的 PRD 规格生成 PRP-FORMULA Markdown。先获取 PRD 并输出初筛结果 `output/output.json`，再基于文档内 Prompt 让大模型筛选真实公式字段生成 `output/output2.json`，最后渲染为 PRP Formula Markdown。
---

# Formula PRP

使用此技能可从 Digiwin PRD 规格生成 `PRP-FORMULA` Markdown 文档。

## 工作流程

整个流程拆成四段：
1. `scripts\formula_prp.py`：只负责取 PRD、解析 `def_v`、做初筛，并输出 `output/outputprp.json`
2. 大模型：基于 `output/outputprp.json` 和下面的 Prompt，判断真实公式字段，输出最小结构的 `output/outputprp2.json`
3. `scripts\render_prp.py`：把 `output/outputprp2.json` 转成 `output/prp.md`
4. `scripts\upload_prp.py`：把 `output/prp.md` 作为文件上传到 DMC

### 第一步：生成初筛 JSON

运行初筛脚本：

```powershell
python skills\public\formula-prp\scripts\formula_prp.py `
  --prd-token "<AGENT透传的token>" `
  --prd-file-no SZDOC0001
```

该脚本只做以下逻辑：

1. 从 DMP ITRC API 获取 PRD JSON。
2. 解析 `prd_spec_attr_func_cfg[*].field_attr_cfg_cont`。
3. 保留 `def_v` 中包含 `+ - * / × ÷ =` 任一符号的字段。
4. 排除类似序号的字段，例如带有 `从1开始` 或 `自动+1` 的 `序号` / `seq`。
5. 提取 `发生变化` / `重新计算` 相关提示，供后续大模型判断使用。
6. 输出 `output/output.json`。

### 第二步：基于 Prompt 生成 outputprp2.json

把 `output/outputprp.json` 作为输入交给大模型，并使用下面的 Prompt：

```text
你是 ERP PRD 字段公式分析器。输入是 `output/outputprp.json`。
任务：从 `formula_candidates` 中筛出真实公式字段，只输出严格 JSON。
原则：宁可少报，不误报；只有“当前页面字段经过明确计算/换算/拆税/汇总/重算得到的结果字段”才保留。
直接排除：查询接口返回、来源单据带入、开窗选择、编号名称映射、客户/品号/财务资料带出、`QuerySo.xxx`、常量默认值（如 `默认1/0/100%`）、编号/名称/税率/税种/客户单号/序号等非计算字段。
优先保留：`单价*折扣率`、`折扣后单价*业务数量`、`业务数量*(单价-折扣后单价)`、拆税得到未税金额/税额、汇率换算得到本币金额、金额汇总相加。
若同时存在“查询带值”和“公式计算”，以最终结果语义为准；最终只是取值则排除，最终继续计算则保留；拿不准默认排除。
`trigger_points` 默认含 `setDefault`；若 `recalc_notes` 或 `source_def_v` 有“发生变化/重新计算”，加 `dataSourceChanged`；若明显依赖页面编辑过程，再加 `edit`。
`calc_logic` 用中文简洁描述，只保留最终计算含义，不写接口细节；乘号统一 `×`；若含加减乘除，末尾补“保留2位小数后转数字”；若有重算说明且未体现，要合并进去。
若没有真实公式字段，输出：`{"biz_model_name":"销货单","formulas":[]}`
输出格式：
{"biz_model_name":"销货单","formulas":[{"field_name":"金额","field_path":"sales_doc.item.amount","trigger_points":["setDefault","dataSourceChanged","edit"],"enabled":true,"calc_logic":"折扣后单价×业务数量，保留2位小数后转数字"}]}
```

`output/outputprp2.json` 只保留最小结构：

```json
{
  "biz_model_name": "销货单",
  "formulas": [
    {
      "field_name": "金额",
      "field_path": "sales_doc.item.amount",
      "trigger_points": ["setDefault", "dataSourceChanged", "edit"],
      "enabled": true,
      "calc_logic": "折扣后单价×业务数量，保留2位小数后转数字"
    }
  ]
}
```

### 第三步：渲染 PRP Markdown

运行渲染脚本：

```powershell
python skills\public\formula-prp\scripts\render_prp.py `
  --input output\outputprp2.json`
  --output output\prp.md
```

### 第四步：上传 PRP Markdown 到 DMC

运行上传脚本：

```powershell
python skills\public\formula-prp\scripts\upload_prp.py `
  --input output\prp.md `
  --auth-user "<DMC鉴权用户>" `
  --auth-app "<DMC鉴权应用JWT>" `
  --response-output output\dmc_upload_response.json
```

说明：

1. 默认使用 `{"encrypt":true}` 作为 `storageParams`，并同时写入 query string `storageParams` 和 header `digi-middleware-storage-params`；如需覆盖，可显式传 `--storage-params`。
2. multipart form 固定包含：
   - `file`：`output/prp.md`
   - `fileInfo`：默认空字符串，可通过 `--file-info` 覆盖
3. 若传入 `--response-output`，接口原始响应会额外落盘，便于后续记录 DMC 文件信息。

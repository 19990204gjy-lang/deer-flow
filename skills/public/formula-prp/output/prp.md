# PRP-FORMULA

---

### Goal
基于公式配置`formulas`，反向生成销货单详情页公式/计算规则PRP。
---

### Detail

|中文字段|字段路径|触发点|启用|计算逻辑|
| --- | --- | --- | --- | --- |
|折扣后单价| sales_doc.sales_doc_d.discd_price | setDefault、edit | true |单价×折扣率，保留2位小数后转数字|
|金额| sales_doc.sales_doc_d.amt | setDefault、dataSourceChanged、edit | true |折扣后单价×业务数量，若单价、折扣率、业务数量发生变化则重新计算，保留2位小数后转数字|
|折扣额| sales_doc.sales_doc_d.disc_amt | setDefault、dataSourceChanged、edit | true |业务数量×(单价-折扣后单价)，若单价、折扣率、业务数量发生变化则重新计算，保留2位小数后转数字|
|无税金额（原币）| sales_doc.sales_doc_d.untax_amt_tc | setDefault、edit | true |商品类型为赠品或备品时默认为0，否则通过拆税计算得到未税金额（原币），保留2位小数后转数字|
|税额（原币）| sales_doc.sales_doc_d.tax_tc | setDefault、edit | true |通过拆税计算得到税额（原币），保留2位小数后转数字|
|价税合计（原币）| sales_doc.sales_doc_d.tawt_tc | setDefault、edit | true |税额（原币）+无税金额（原币），保留2位小数后转数字|
|无税金额（本币）| sales_doc.sales_doc_d.untax_amt_fc | setDefault、edit | true |货币为记账本位币时等于无税金额（原币），否则按汇率换算得到无税金额（本币），保留2位小数后转数字|
|税额（本币）| sales_doc.sales_doc_d.tax_fc | setDefault、edit | true |货币为记账本位币时等于税额（原币），否则按汇率换算得到税额（本币），保留2位小数后转数字|
|价税合计（本币）| sales_doc.sales_doc_d.tawt_fc | setDefault、edit | true |税额（本币）+无税金额（本币），保留2位小数后转数字|

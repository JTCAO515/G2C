# 四大供应链产业带买手市场知识库（Build 111-B / `#B03 China Sourcing Pro`）

结构化覆盖中国四大跨境轻买手核心产业带（`g2c-sourcing-markets.1`）：
- `guangzhou.v1.json`（GB/T 2260 `440100`）：十三行、白马、沙河、中大布匹、桂花岗皮具箱包（原创/OEM/ODM）+ 琶洲会展常设交通卡
- `shenzhen.v1.json`（GB/T 2260 `440300`）：华强北赛格电子市场、华强电子世界、水贝珠宝交易中心
- `foshan.v1.json`（GB/T 2260 `440600`）：乐从罗浮宫国际家具博览中心、顺联家具城、乐从/龙江家具材料供应链
- `yiwu.v1.json`（GB/T 2260 `330782`，归属金华 `330700`）：义乌国际商贸城 1–6 区（含 6 区全球数贸中心）

## 合规与核验红线
1. **绝对反仿牌/反侵权红线**：严禁收录、推荐或提及任何仿牌、高仿、复刻、侵权商品市场。CI 通过 `knowledge/sourcing/validate.py` 与 `cj_fact.sourcing` 静态守卫强校验，维护 Stripe / Airwallex 风控合规。
2. **严守 ADR-0010 §5**：所有市场条目仅作买手行前与现场导航参考，G2C 绝不代签约、代付货款、代为验货背书或提供供应商信用担保。
3. **诚实标注核验元信息**：每个文件显式携带 `reviewed_on`、`review_by`、`verification_status` 与 `verification_note`；展会临时交通管制（如第 141 届广交会）显式标注待当届官方通告发布，绝不空白洗白日期。
